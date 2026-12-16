"""
Purpose: Extract the objective labels (title, author, issued year) of each thesis from its title-page PDF with the Claude API.
Two modes: zero-shot, or few-shot (3 random labeled example PDFs with their correct extraction are given first).
The prompt text lives in prompts/ so it can be reviewed and quoted; use --print-prompt to see the exact request.
Credentials: set ANTHROPIC_API_KEY, or sign in with `ant auth login`. Never put a key in this file.
Output (results/output/objective_labels/): predictions_<mode>.csv and predictions_<mode>.meta.json
Creator: Carmel
"""

import argparse
import base64
import csv
import hashlib
import json
import random
import sys
from datetime import datetime, timezone
from pathlib import Path

import anthropic
import pandas as pd

sys.path.append(str(Path(__file__).resolve().parent.parent))
from constants import ground_truth_dir, pdf_files_dir, results_dir, thesisIDspath

MODEL = "claude-opus-5-5"
EFFORT = "medium"
MAX_TOKENS = 8000  # thinking tokens count towards max_tokens, so leave room
N_FEW_SHOT_EXAMPLES = 3

PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"
GROUND_TRUTH_CSV = ground_truth_dir / "objective_labels_ground_truth.csv"
OUTPUT_DIR = results_dir / "objective_labels"
FIELDS = ["title", "author", "issued"]
CSV_COLUMNS = ["thesisID", "title_predicted", "author_predicted", "issued_predicted", "few_shot_example_ids"]

# The structured-output schema: each field is a list of strings.
OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {field: {"type": "array", "items": {"type": "string"}} for field in FIELDS},
    "required": FIELDS,
    "additionalProperties": False,
}


def load_system_prompt():
    return (PROMPTS_DIR / "system_prompt.txt").read_text(encoding="utf-8").strip()


def load_templates():
    templates = {}
    for line in (PROMPTS_DIR / "few_shot_templates.txt").read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            name, text = line.split("=", 1)
            templates[name.strip()] = text
    for name in ["EXAMPLE_HEADER", "EXAMPLE_ANSWER", "FINAL_INSTRUCTION"]:
        if name not in templates:
            sys.exit(f"Template {name} missing in {PROMPTS_DIR / 'few_shot_templates.txt'}")
    return templates


def load_theses():
    """All theses that have a title-page PDF, with the PDF path."""
    thesisids = pd.read_csv(thesisIDspath, dtype=str, keep_default_na=False)
    thesisids = thesisids[thesisids["pdf_file"] != ""]
    thesisids = thesisids.assign(pdf_path=[pdf_files_dir / lang / pdf for lang, pdf in zip(thesisids["Language"], thesisids["pdf_file"])])
    missing = [str(p) for p in thesisids["pdf_path"] if not p.exists()]
    if missing:
        sys.exit(f"PDF files missing (run 01_data_cleaning/check_file_presence.py): {missing[:5]}")
    return thesisids.set_index("thesisID")


def load_ground_truth():
    """thesisID -> {"title": [...], "author": [...], "issued": [...]}"""
    if not GROUND_TRUTH_CSV.exists():
        return {}
    gt = pd.read_csv(GROUND_TRUTH_CSV, dtype=str)
    return {row["thesisID"]: {field: json.loads(row[field]) for field in FIELDS} for _, row in gt.iterrows()}


def pick_few_shot_examples(thesis_id, ground_truth, seed):
    """3 labeled examples, never the thesis itself. Seeded per thesis so a resumed run picks the same examples."""
    pool = sorted((tid for tid in ground_truth if tid != thesis_id), key=int)
    if len(pool) < N_FEW_SHOT_EXAMPLES:
        sys.exit(f"Few-shot needs at least {N_FEW_SHOT_EXAMPLES} labeled examples, found {len(pool)}.")
    return random.Random(f"{seed}-{thesis_id}").sample(pool, N_FEW_SHOT_EXAMPLES)


def pdf_block(pdf_path, render_only):
    if render_only:
        return {"type": "text", "text": f"<PDF: {Path(pdf_path).name}>"}
    data = base64.standard_b64encode(Path(pdf_path).read_bytes()).decode("ascii")
    return {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": data}}


def build_user_content(pdf_path, templates, examples, theses, ground_truth, render_only=False):
    content = []
    for n, example_id in enumerate(examples, start=1):
        content.append({"type": "text", "text": templates["EXAMPLE_HEADER"].format(n=n)})
        content.append(pdf_block(theses.loc[example_id, "pdf_path"], render_only))
        label_json = json.dumps(ground_truth[example_id], ensure_ascii=False)
        content.append({"type": "text", "text": templates["EXAMPLE_ANSWER"].format(label_json=label_json)})
    content.append({"type": "text", "text": templates["FINAL_INSTRUCTION"]})
    content.append(pdf_block(pdf_path, render_only))
    return content


def extract(client, system_prompt, user_content):
    """One API call. Returns (labels dict, usage). Raises ValueError if the answer is unusable."""
    response = client.messages.create(
        model=MODEL,
        max_tokens=MAX_TOKENS,
        system=system_prompt,
        output_config={"effort": EFFORT, "format": {"type": "json_schema", "schema": OUTPUT_SCHEMA}},
        messages=[{"role": "user", "content": user_content}],
    )
    if response.stop_reason != "end_turn":
        raise ValueError(f"stop_reason={response.stop_reason}")
    text = next((block.text for block in response.content if block.type == "text"), "")
    labels = json.loads(text)
    if not all(isinstance(labels.get(f), list) and all(isinstance(v, str) for v in labels[f]) for f in FIELDS):
        raise ValueError(f"unexpected answer shape: {text[:200]}")
    return labels, response.usage


def check_meta(meta_path, meta, restart):
    """Refuse to mix results from different prompts/models in one file when resuming."""
    if meta_path.exists() and not restart:
        old = json.loads(meta_path.read_text(encoding="utf-8"))
        for key in ["model", "effort", "seed", "system_prompt", "templates"]:
            if old.get(key) != meta[key]:
                sys.exit(f"Existing results were made with a different {key}. Use --restart to start over.")
        return
    meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")


def parse_args():
    parser = argparse.ArgumentParser(description="Extract title/author/issued from title-page PDFs with Claude.")
    parser.add_argument("--mode", choices=["zero-shot", "few-shot"], required=True)
    parser.add_argument("--seed", type=int, default=42, help="Seed for choosing few-shot examples.")
    parser.add_argument("--thesis-ids", nargs="+", help="Only these thesisIDs.")
    parser.add_argument("--labeled-only", action="store_true", help="Only the theses that have ground truth.")
    parser.add_argument("--restart", action="store_true", help="Delete existing results for this mode and start over (default: resume).")
    parser.add_argument("--print-prompt", action="store_true", help="Print the exact prompt for the first selected thesis and stop. No API call.")
    return parser.parse_args()


def main():
    sys.stdout.reconfigure(encoding="utf-8")  # titles contain non-ASCII characters; the Windows console default would fail
    args = parse_args()
    system_prompt = load_system_prompt()
    templates = load_templates()
    theses = load_theses()
    ground_truth = load_ground_truth()
    if args.mode == "few-shot" and not ground_truth:
        sys.exit(f"Few-shot needs the ground truth file: {GROUND_TRUTH_CSV} (see 04_evaluation/prepare_ground_truth.py)")

    selected = list(theses.index)
    if args.labeled_only:
        selected = [tid for tid in selected if tid in ground_truth]
    if args.thesis_ids:
        unknown = [tid for tid in args.thesis_ids if tid not in theses.index]
        if unknown:
            sys.exit(f"Unknown or PDF-less thesisIDs: {unknown}")
        selected = [tid for tid in selected if tid in set(args.thesis_ids)]

    if args.print_prompt:
        thesis_id = selected[0]
        examples = pick_few_shot_examples(thesis_id, ground_truth, args.seed) if args.mode == "few-shot" else []
        print(f"Model: {MODEL}   effort: {EFFORT}   thesisID: {thesis_id}   mode: {args.mode}\n")
        print("=== SYSTEM PROMPT ===")
        print(system_prompt)
        print("\n=== USER MESSAGE ===")
        for block in build_user_content(theses.loc[thesis_id, "pdf_path"], templates, examples, theses, ground_truth, render_only=True):
            print(block["text"])
        print("\n=== STRUCTURED OUTPUT SCHEMA ===")
        print(json.dumps(OUTPUT_SCHEMA, indent=2))
        return

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    csv_path = OUTPUT_DIR / f"predictions_{args.mode}.csv"
    meta_path = OUTPUT_DIR / f"predictions_{args.mode}.meta.json"
    if args.restart:
        csv_path.unlink(missing_ok=True)
    meta = {
        "model": MODEL, "effort": EFFORT, "mode": args.mode, "seed": args.seed,
        "system_prompt": system_prompt, "templates": templates, "output_schema": OUTPUT_SCHEMA,
        "prompt_sha256": hashlib.sha256((system_prompt + json.dumps(templates, sort_keys=True)).encode("utf-8")).hexdigest(),
        "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    check_meta(meta_path, meta, args.restart)

    done = set(pd.read_csv(csv_path, dtype=str)["thesisID"]) if csv_path.exists() else set()
    todo = [tid for tid in selected if tid not in done]
    print(f"{len(selected)} selected, {len(done & set(selected))} already done, {len(todo)} to do. Mode: {args.mode}, model: {MODEL}")
    if not todo:
        return

    client = anthropic.Anthropic()
    write_header = not csv_path.exists()
    failed = []
    input_tokens = output_tokens = 0
    with open(csv_path, "a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_COLUMNS)
        if write_header:
            writer.writeheader()
        for i, thesis_id in enumerate(todo, start=1):
            pdf_path = theses.loc[thesis_id, "pdf_path"]
            examples = pick_few_shot_examples(thesis_id, ground_truth, args.seed) if args.mode == "few-shot" else []
            print(f"({i}/{len(todo)}) thesisID={thesis_id} {pdf_path.name}" + (f" examples={examples}" if examples else ""))
            try:
                user_content = build_user_content(pdf_path, templates, examples, theses, ground_truth)
                labels, usage = extract(client, system_prompt, user_content)
            except anthropic.AuthenticationError:
                sys.exit("Authentication failed. Set ANTHROPIC_API_KEY or run `ant auth login`.")
            except (anthropic.APIError, ValueError) as exc:
                print(f"  [ERROR] {type(exc).__name__}: {exc}")
                failed.append(thesis_id)
                continue
            input_tokens += usage.input_tokens
            output_tokens += usage.output_tokens
            print(f"  {labels}")
            writer.writerow({
                "thesisID": thesis_id,
                **{f"{field}_predicted": json.dumps(labels[field], ensure_ascii=False) for field in FIELDS},
                "few_shot_example_ids": json.dumps(examples),
            })
            handle.flush()

    print(f"\nDone. Tokens this run: {input_tokens} in, {output_tokens} out.")
    if failed:
        print(f"Failed thesisIDs (rerun the same command to retry them): {failed}")
        sys.exit(1)


if __name__ == "__main__":
    main()
