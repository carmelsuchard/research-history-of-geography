"""
Purpose: Check the thesisIDs CSV against the archive. Ensure that every text and PDF file listed in the CSV
is present in the archive, and that every file in the archive is listed in the CSV.
This script only reports; it never modifies the CSV (thesisIDs must stay stable).
Exit code is 0 if no problems were found, 1 otherwise.
Creator: Carmel
Date: 2026-08-15
"""

import sys
from pathlib import Path

import pandas as pd

sys.path.append(str(Path(__file__).resolve().parent.parent))
from constants import LANGUAGES, conll_files_dir, pdf_files_dir, text_files_dir, thesisIDspath

# (CSV column, archive directory, label used in messages)
FILE_KINDS = [
    ("text_file", text_files_dir, "Text"),
    ("pdf_file", pdf_files_dir, "PDF"),
]

problems = []


def report(message):
    problems.append(message)
    print(message)


# keep_default_na=False: empty cells become "" (not NaN), so a missing PDF is not read as the file "nan".
thesisids = pd.read_csv(thesisIDspath, dtype=str, keep_default_na=False)

# Check duplicates in each column separately (empty cells are allowed to repeat)
for column in ["thesisID", "text_file", "pdf_file"]:
    values = thesisids[thesisids[column] != ""][column]
    for value in values[values.duplicated()].unique():
        report(f"Duplicate {column} in CSV: {value}")

# Check languages
for _, row in thesisids[~thesisids["Language"].isin(LANGUAGES)].iterrows():
    report(f"Unknown language for thesisID {row['thesisID']}: '{row['Language']}'")

# Check that all files listed in the CSV exist
for _, row in thesisids.iterrows():
    for column, directory, label in FILE_KINDS:
        file_name = row[column]
        if file_name and not (directory / row["Language"] / file_name).exists():
            report(f"{label} file missing for thesisID {row['thesisID']}: {file_name}")

# Check that all files in the archive are listed in the CSV (same language folder)
for column, directory, label in FILE_KINDS:
    for language in LANGUAGES:
        listed = set(thesisids[thesisids["Language"] == language][column])
        for path in sorted((directory / language).iterdir()):
            if path.name not in listed:
                report(f"{label} file not found in CSV ({language}): {path.name}")

# Check annotated files. A CoNLL file is named "<text file name>_<annotator>.conll", and a thesis can
# have several (one per annotator). Group them by thesis name, then compare with the Annotated column.
for language in LANGUAGES:
    conll_dir = conll_files_dir / language
    annotators_per_thesis = {}
    for path in sorted(conll_dir.iterdir()):
        thesis_name = path.stem.rsplit("_", 1)[0]
        annotators_per_thesis.setdefault(thesis_name, []).append(path.name)

    rows = thesisids[thesisids["Language"] == language]
    annotated = {Path(f).stem: tid for f, tid, a in zip(rows["text_file"], rows["thesisID"], rows["Annotated"]) if a == "True"}
    not_annotated = {Path(f).stem: tid for f, tid, a in zip(rows["text_file"], rows["thesisID"], rows["Annotated"]) if a != "True"}

    for thesis_name, tid in annotated.items():
        if thesis_name not in annotators_per_thesis:
            report(f"Marked Annotated but no CoNLL file found ({language}) for thesisID {tid}: {thesis_name}")
    for thesis_name, files in annotators_per_thesis.items():
        if thesis_name in not_annotated:
            report(f"CoNLL file exists but thesisID {not_annotated[thesis_name]} is not marked Annotated ({language}): {thesis_name}")
        elif thesis_name not in annotated:
            report(f"CoNLL file not matching any thesis in CSV ({language}): {', '.join(files)}")

print()
if problems:
    print(f"Found {len(problems)} problem(s).")
    sys.exit(1)
print(f"All good: {len(thesisids)} thesisIDs checked, all files present and listed.")
