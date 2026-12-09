import json
from pathlib import Path
import shutil
import tempfile
import unittest

from curriculum_trace import audit


class CurriculumTraceTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.package = Path(scratch.name) / "example"
        shutil.copytree(Path(__file__).resolve().parent / "example", self.package)
        self.manifest = self.package / "manifest.json"

    def edit(self, name, action):
        path = self.package / name
        value = json.loads(path.read_text(encoding="utf-8"))
        action(value)
        path.write_text(json.dumps(value), encoding="utf-8")

    def codes(self):
        return {finding["code"] for finding in audit(self.manifest)["findings"]}

    def test_complete_sample(self):
        result = audit(self.manifest)
        self.assertFalse(result["findings"])
        self.assertTrue(all(result["trace"][0][role] for role in ("student", "teacher", "lms")))

    def test_missing_assessment_and_wrong_standard(self):
        self.edit("manifest.json", lambda doc: doc["items"][0].update(kind="practice"))
        self.edit("manifest.json", lambda doc: doc["objectives"][0].update(standards=["UNKNOWN"]))
        self.assertIn("UNASSESSED_OBJECTIVE", self.codes())
        self.assertIn("UNKNOWN_LINK", self.codes())

    def test_edition_drift(self):
        self.edit("lms-records.json", lambda rows: rows[0].update(answer_text="8 cups"))
        self.edit("student-records.json", lambda rows: rows[0].update(answer_id="A1"))
        (self.package / "teacher.txt").write_text("Unrelated text", encoding="utf-8")
        self.assertTrue({"ANSWER_TEXT_MISMATCH", "STUDENT_KEY_LINK", "ANCHOR_COUNT"} <= self.codes())

    def test_item_missing_from_edition(self):
        self.edit("lms-records.json", lambda rows: rows.clear())
        self.assertIn("MISSING_ITEM", self.codes())

    def test_duplicate_json_fields_are_rejected(self):
        self.manifest.write_text('{"schema_version": 1, "schema_version": 1}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Duplicate JSON key"):
            audit(self.manifest)


if __name__ == "__main__":
    unittest.main()
