from pathlib import Path

# Paths are anchored to the repo root, so scripts work from any working directory.
REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "data"

thesisIDspath = DATA_DIR / "thesisIDs.csv"
conll_files_dir = DATA_DIR / "from_archive" / "conll_files_annotated"
pdf_files_dir = DATA_DIR / "from_archive" / "pdfs_first_three_pages"
text_files_dir = DATA_DIR / "from_archive" / "text_files_full"

ground_truth_dir = DATA_DIR / "ground_truth"
results_dir = REPO_ROOT / "results" / "output"

LANGUAGES = ["English", "Dutch"]
