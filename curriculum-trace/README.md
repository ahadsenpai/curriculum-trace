# Curriculum Trace

Curriculum Trace follows a learning objective from its declared standard to its questions and answer keys across student, teacher, and LMS editions. Its first implementation is a local validator with a readable report and a CSV crosswalk.

## Run the example

Use Python 3.10 or newer. PDF verification also requires Poppler's `pdftotext` on your PATH.

```sh
python curriculum_trace.py example/manifest.json
python curriculum_trace.py example/manifest.json --csv trace.csv
python curriculum_trace.py example/manifest.json --json
```

The Grade 6 ratio example contains original sample content and a local standard ID. The Physics Chapter 1 companion package contains a second example mapped to eight Texas Physics standards components.

## Use your own chapter

1. Copy the example and replace its standards, objectives, questions, and keys. Give each one a stable ID so links survive edits.
2. Add the student and teacher editions as searchable PDFs, text, or Markdown. In each edition's record file, use a distinctive verbatim excerpt for every mapped item. Use a question excerpt in the student edition and an answer excerpt in the teacher edition when a key exists. For unkeyed practice, the teacher excerpt comes from the question.
3. Add a JSON list of the LMS questions and keys you want to verify, and supply its path in the manifest. The sample JSON is a review format that can be adapted to a platform's import requirements.
4. Run the checker. Repair the listed links or edition differences, then export a CSV to review with the curriculum team.

All evidence file paths are relative to the manifest and stay inside its package. The checker returns 0 for a pass, 1 for review findings, and 2 for an input or output error. CSV export creates a new file.

## What a pass covers

The checker verifies unique IDs, known links, assessment coverage for each mapped objective, keys for assessment items, item presence in each edition, unique excerpts in searchable documents, and consistency of the LMS questions and keys with the declared records. A key declared on a student record is flagged.

The report evaluates the scope listed in the manifest. A reviewer still checks whether the content actually meets the standard, whether the solution is correct, and whether the layout and artwork are readable. PDF verification uses selectable text. Questions that depend on a diagram, table, or earlier item may need that context added when adapting them to a platform.

## License

See LICENSE for the checker and original ratio example. Companion curriculum material carries its own publication terms.
