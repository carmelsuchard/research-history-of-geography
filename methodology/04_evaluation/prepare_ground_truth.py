"""
Purpose: One-off conversion of the old objective-label ground truth (annotations_summary_manually_edited.xlsx
from the old GIMA_thesis repo) into data/ground_truth/objective_labels_ground_truth.csv, keyed by the CURRENT thesisIDs.
The old thesisIDs are not used: each old row is matched to the new thesisIDs.csv through the thesis file name.
Usage: python prepare_ground_truth.py <annotations_summary_manually_edited.xlsx> <old thesis_IDs.xlsx>
"""

import json
import re
import sys
from pathlib import Path

import pandas as pd

sys.path.append(str(Path(__file__).resolve().parent.parent))
from constants import ground_truth_dir, thesisIDspath

OUTPUT_CSV = ground_truth_dir / "objective_labels_ground_truth.csv"


def split_values(value):
    """Split a cell like 'Title, Subtitle' into a list of strings (same parsing as the old pipeline)."""
    if pd.isna(value):
        return []
    text = str(value).strip().strip("[]").replace("\n", " ")
    parts = (part.strip().strip("'\"").strip() for part in re.split(r"\s*[,;|]\s*", text))
    return [part for part in parts if part]


def main(annotations_xlsx, old_thesis_ids_xlsx):
    annotations = pd.read_excel(annotations_xlsx)
    old_ids = pd.read_excel(old_thesis_ids_xlsx)
    new_ids = pd.read_csv(thesisIDspath, dtype=str, keep_default_na=False)
    new_ids["stem"] = new_ids["text_file"].str.replace(r"\.txt$", "", regex=True)

    merged = annotations.merge(old_ids, on="thesisID", how="left")
    merged = merged.merge(new_ids[["thesisID", "stem", "text_file"]].rename(columns={"thesisID": "new_thesisID"}),
                          left_on="file_name", right_on="stem", how="left")

    unmatched = merged[merged["new_thesisID"].isna()]
    if not unmatched.empty:
        print("Could not match these old rows to the current thesisIDs.csv by file name:")
        print(unmatched[["thesisID", "file_name"]].to_string())
        sys.exit(1)

    out = pd.DataFrame({
        "thesisID": merged["new_thesisID"],
        "text_file": merged["text_file"],
        "title": merged["title_cleaned"].apply(lambda v: json.dumps(split_values(v), ensure_ascii=False)),
        "author": merged["author_cleaned"].apply(lambda v: json.dumps(split_values(v), ensure_ascii=False)),
        "issued": merged["issued_cleaned"].apply(lambda v: json.dumps(split_values(v), ensure_ascii=False)),
    })
    if out["thesisID"].duplicated().any():
        print("Duplicate thesisIDs after matching:")
        print(out[out["thesisID"].duplicated(keep=False)])
        sys.exit(1)

    ground_truth_dir.mkdir(parents=True, exist_ok=True)
    out.sort_values("thesisID", key=lambda s: s.astype(int)).to_csv(OUTPUT_CSV, index=False)
    print(f"Matched {len(out)}/{len(annotations)} rows. Wrote {OUTPUT_CSV}")
    print("Please check the title/author columns, especially titles that contain a comma (they are split into two entries).")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
