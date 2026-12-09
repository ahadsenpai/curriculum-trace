"""Trace curriculum objectives, standards, questions and keys across editions."""

import argparse
from collections import Counter, defaultdict
import csv
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re
import subprocess
import sys
import unicodedata

EDITIONS = ("student", "teacher", "lms")


@dataclass(frozen=True)
class Finding:
    code: str
    location: str
    detail: str


def unique_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"Duplicate JSON key {key!r}")
        obj[key] = value
    return obj


def read_json(path):
    with path.open(encoding="utf-8-sig") as source:
        return json.load(source, object_pairs_hook=unique_object)


def match_text(text):
    """Ignore export-dependent spaces, ligatures, dash variants, and punctuation."""
    text = unicodedata.normalize("NFKC", text).casefold()
    return re.sub(r"[^\w]+", "", text, flags=re.UNICODE)


def plain_text(text):
    """Allow wrapping and typographic dash changes in copied answer text."""
    text = unicodedata.normalize("NFKC", text)
    return " ".join(text.translate(str.maketrans("–—’", "--'")).split())


def package_file(root, value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Expected a relative file path")
    path = (root / value).resolve()
    if Path(value).is_absolute() or not path.is_relative_to(root):
        raise ValueError(f"File must be inside the curriculum package: {value}")
    if not path.is_file():
        raise ValueError(f"File does not exist: {value}")
    return path


def document_text(path):
    if path.suffix.lower() in {".txt", ".md"}:
        return path.read_text(encoding="utf-8-sig")
    if path.suffix.lower() != ".pdf":
        raise ValueError("Evidence documents must be PDF, Markdown, or plain text")
    try:
        result = subprocess.run(
            ["pdftotext", "-enc", "UTF-8", str(path), "-"],
            capture_output=True,
            check=True,
            timeout=45,
        )
    except FileNotFoundError as error:
        raise ValueError("Install Poppler pdftotext to check rendered PDFs") from error
    except subprocess.CalledProcessError as error:
        raise ValueError("Could not extract PDF text") from error
    except subprocess.TimeoutExpired as error:
        raise ValueError("PDF text extraction timed out") from error
    return result.stdout.decode("utf-8")


def nonblank(value):
    return isinstance(value, str) and bool(value.strip())


def index_rows(rows, location, report):
    if not isinstance(rows, list):
        report("FORMAT", location, "Expected a list of objects with IDs")
        return {}

    indexed = {}
    for number, row in enumerate(rows, start=1):
        if not isinstance(row, dict) or not nonblank(row.get("id")):
            report("MISSING_ID", f"{location}[{number}]", "Expected a nonempty string ID")
            continue
        row_id = row["id"]
        if row_id in indexed:
            report("DUPLICATE_ID", f"{location}/{row_id}", "ID is already used here")
            continue
        indexed[row_id] = row
    return indexed


def references(value, index, location, label, report):
    if not isinstance(value, list) or not value:
        report("MISSING_LINK", location, f"Provide at least one {label} ID")
        return []

    valid = []
    for ref in value:
        if not nonblank(ref) or ref not in index:
            report("UNKNOWN_LINK", location, f"Unknown {label} ID {ref!r}")
        elif ref in valid:
            report("DUPLICATE_LINK", location, f"Repeated {label} ID {ref!r}")
        else:
            valid.append(ref)
    return valid


def load_editions(config, root, items, answers, report):
    editions = {}
    if not isinstance(config, dict):
        report("FORMAT", "editions", "Expected an object for the three editions")
        return editions

    for name in sorted(config.keys() - set(EDITIONS)):
        report("UNKNOWN_EDITION", name, "Use student, teacher, or lms")

    for name in EDITIONS:
        spec = config.get(name)
        if not isinstance(spec, dict):
            report("MISSING_EDITION", name, "Provide an edition with its records path")
            continue

        try:
            rows = read_json(package_file(root, spec.get("records")))
        except (OSError, ValueError) as error:
            report("EDITION_FILE", name, str(error))
            continue
        indexed = index_rows(rows, name, report)
        editions[name] = indexed
        rendered = None
        if name in {"student", "teacher"}:
            try:
                rendered = match_text(document_text(package_file(root, spec.get("document"))))
                if not rendered:
                    report("EMPTY_DOCUMENT", name, "The rendered document has no searchable text")
            except (OSError, ValueError) as error:
                report("EDITION_DOCUMENT", name, str(error))

        for item_id in sorted(items.keys() - indexed.keys()):
            report("MISSING_ITEM", f"{name}/{item_id}", "Item is absent from this edition")
        for item_id, row in indexed.items():
            location = f"{name}/{item_id}"
            if item_id not in items:
                report("UNDECLARED_ITEM", location, "Item is missing from the canonical manifest")
                continue
            answer_id = items[item_id].get("answer_id")
            if name in {"student", "teacher"}:
                anchor = row.get("anchor")
                anchor_text = match_text(anchor) if nonblank(anchor) else ""
                expected = items[item_id].get("prompt")
                if name == "teacher" and nonblank(answer_id) and answer_id in answers:
                    expected = answers[answer_id].get("text")

                if len(anchor_text) < 12:
                    report("MISSING_ANCHOR", location, "Provide a distinctive text excerpt of at least 12 letters or digits")
                else:
                    if nonblank(expected) and anchor_text not in match_text(expected):
                        report("ANCHOR_MISMATCH", location, "Excerpt is absent from the canonical prompt or key")
                    if rendered is not None and rendered.count(anchor_text) != 1:
                        count = rendered.count(anchor_text)
                        report("ANCHOR_COUNT", location, f"Expected one occurrence in the document, found {count}")
            if name == "lms":
                prompt = row.get("prompt")
                expected_prompt = items[item_id].get("prompt")
                if not nonblank(prompt) or not nonblank(expected_prompt) or plain_text(prompt) != plain_text(expected_prompt):
                    report("PROMPT_MISMATCH", location, "LMS prompt differs from the canonical question")

            if name == "student":
                if "answer_id" in row or "answer_text" in row:
                    report("STUDENT_KEY_LINK", location, "Remove the key from the student record")
                continue
            if row.get("answer_id") != answer_id:
                report("ANSWER_LINK_MISMATCH", location, f"Expected key {answer_id!r}")
                continue
            if name == "lms" and isinstance(answer_id, str) and answer_id in answers:
                canonical = answers[answer_id].get("text")
                actual = row.get("answer_text")
                if not nonblank(actual) or not nonblank(canonical) or plain_text(actual) != plain_text(canonical):
                    report("ANSWER_TEXT_MISMATCH", location, "LMS key differs from the canonical key")
            elif name == "lms" and not answer_id and "answer_text" in row:
                report("UNDECLARED_ANSWER", location, "LMS record contains an unlinked answer")

    return editions


def audit(path):
    manifest = read_json(path)
    if not isinstance(manifest, dict) or manifest.get("schema_version") != 1:
        raise ValueError("Expected a curriculum manifest with schema_version 1")

    findings = []

    def report(code, location, detail):
        findings.append(Finding(code, location, detail))

    standards = index_rows(manifest.get("standards"), "standards", report)
    objectives = index_rows(manifest.get("objectives"), "objectives", report)
    items = index_rows(manifest.get("items"), "items", report)
    answers = index_rows(manifest.get("answers"), "answers", report)
    if not (standards and objectives and items):
        report("EMPTY_TRACE", "manifest", "Add at least one standard, objective, and item")

    for standard_id, standard in standards.items():
        if not nonblank(standard.get("label")):
            report("MISSING_LABEL", standard_id, "Add a short description of the standard")

    objective_standards = {}
    for objective_id, objective in objectives.items():
        for field in ("lesson", "text"):
            if not nonblank(objective.get(field)):
                report("MISSING_FIELD", objective_id, f"Add {field}")
        objective_standards[objective_id] = references(
            objective.get("standards"), standards, objective_id, "standard", report,
        )

    linked = defaultdict(list)
    assessed = Counter()
    referenced_keys = set()
    for item_id, item in items.items():
        if item.get("kind") not in ("practice", "assessment"):
            report("INVALID_KIND", item_id, "Use practice or assessment")
        if not nonblank(item.get("prompt")):
            report("MISSING_PROMPT", item_id, "Add the canonical question text")
        for objective_id in references(item.get("objectives"), objectives, item_id, "objective", report):
            linked[objective_id].append(item_id)
            if item.get("kind") == "assessment":
                assessed[objective_id] += 1
        answer_id = item.get("answer_id")
        if nonblank(answer_id) and answer_id in answers:
            referenced_keys.add(answer_id)
        elif item.get("kind") == "assessment" or answer_id is not None:
            report("MISSING_ANSWER", item_id, "Link the item to an existing answer key")

    for answer_id, answer in answers.items():
        if not nonblank(answer.get("text")):
            report("EMPTY_ANSWER", answer_id, "Provide an answer or scoring guidance")
    for answer_id in sorted(answers.keys() - referenced_keys):
        report("UNUSED_ANSWER", answer_id, "Answer key is not linked to an item")
    for objective_id in objectives:
        if not assessed[objective_id]:
            report("UNASSESSED_OBJECTIVE", objective_id, "Link an assessment item to this objective")

    editions = load_editions(manifest.get("editions"), path.parent, items, answers, report)

    trace = []
    for objective_id, objective in objectives.items():
        for item_id in linked[objective_id] or [""]:
            item = items.get(item_id, {})
            trace.append({
                "lesson": objective.get("lesson", ""),
                "objective": objective_id,
                "objective_text": objective.get("text", ""),
                "standards": " | ".join(objective_standards[objective_id]),
                "item": item_id,
                "kind": item.get("kind", ""),
                "answer": item.get("answer_id", ""),
                **{name: item_id in editions.get(name, {}) for name in EDITIONS},
            })
    return {
        "title": manifest.get("title", path.stem),
        "counts": {"standards": len(standards), "objectives": len(objectives), "items": len(items), "answers": len(answers)},
        "findings": [asdict(finding) for finding in findings],
        "trace": trace,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--json", action="store_true", help="write the full machine-readable report to stdout")
    parser.add_argument("--csv", type=Path, help="save the standards-to-editions trace as a CSV")
    args = parser.parse_args()

    try:
        report = audit(args.manifest.resolve())
        if args.csv and report["trace"]:
            with args.csv.open("x", encoding="utf-8-sig", newline="") as output:
                writer = csv.DictWriter(output, fieldnames=report["trace"][0].keys())
                writer.writeheader()
                writer.writerows(report["trace"])
    except (OSError, ValueError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(report["title"])
        print(", ".join(f"{count} {name}" for name, count in report["counts"].items()))
        for finding in report["findings"]:
            print(f'{finding["code"]} {finding["location"]}: {finding["detail"]}')
        print("PASS" if not report["findings"] else f'{len(report["findings"])} finding(s)')
    return int(bool(report["findings"]))


if __name__ == "__main__":
    sys.exit(main())
