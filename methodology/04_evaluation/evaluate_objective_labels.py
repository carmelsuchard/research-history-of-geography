"""
Purpose: Evaluate the objective labels (title, author, issued) predicted in step 02 against the manual ground truth.
Metrics per thesis and field: soft precision / recall / F1 (a value counts as matched if its best RapidFuzz ratio
against the other side is >= threshold, after lowercasing and removing non-alphanumerics) and exact-match Jaccard.
Input:  data/ground_truth/objective_labels_ground_truth.csv, results/output/objective_labels/predictions_<mode>.csv
Output: results/output/objective_labels/evaluation/ (per-thesis scores, mismatches, summary JSON per mode)
Creator: Carmel
"""

import argparse
import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from rapidfuzz import fuzz

sys.path.append(str(Path(__file__).resolve().parent.parent))
from constants import ground_truth_dir, results_dir

GROUND_TRUTH_CSV = ground_truth_dir / "objective_labels_ground_truth.csv"
PREDICTIONS_DIR = results_dir / "objective_labels"
OUTPUT_DIR = PREDICTIONS_DIR / "evaluation"
FIELDS = ["title", "author", "issued"]
METRICS = ["recall", "precision", "f1", "jaccard"]


def normalize_string(s):
    return re.sub(r"[^a-z0-9]+", "", s.lower())


def build_similarity_matrix(ref_values, pred_values):
    """RapidFuzz ratio matrix, rows = predictions, columns = references."""
    matrix = np.zeros((len(pred_values), len(ref_values)))
    for i, pred in enumerate(pred_values):
        for j, ref in enumerate(ref_values):
            matrix[i, j] = fuzz.ratio(pred, ref)
    return matrix


def compute_metrics(reference, predicted, threshold):
    """Soft precision/recall/F1 plus exact Jaccard, on normalized values."""
    reference = [normalize_string(v) for v in reference if normalize_string(v)]
    predicted = [normalize_string(v) for v in predicted if normalize_string(v)]
    sim = build_similarity_matrix(reference, predicted)

    if sim.size == 0:
        precision = recall = 0.0
    else:
        precision = (sim.max(axis=1) >= threshold).mean()  # share of predictions that match a reference
        recall = (sim.max(axis=0) >= threshold).mean()  # share of references that are found
    f1 = 0.0 if precision + recall == 0 else 2 * precision * recall / (precision + recall)

    ref_set, pred_set = set(reference), set(predicted)
    jaccard = 1.0 if not ref_set and not pred_set else len(ref_set & pred_set) / len(ref_set | pred_set)
    return {"recall": recall, "precision": precision, "f1": f1, "jaccard": jaccard}, sim


def evaluate_field(field, mode, threshold, ground_truth, predictions):
    df = ground_truth[["thesisID", field]].merge(predictions[["thesisID", f"{field}_predicted"]], on="thesisID", how="left", suffixes=("_ref", ""))
    no_prediction = df[df[f"{field}_predicted"].isna()]["thesisID"].tolist()
    if no_prediction:
        print(f"[WARN] ({field}) no prediction for thesisIDs {no_prediction}; they are left out")
    df = df.dropna(subset=[f"{field}_predicted"])

    rows, mismatches = [], []
    for _, row in df.iterrows():
        reference = json.loads(row[field])
        predicted = json.loads(row[f"{field}_predicted"])
        if not reference:
            print(f"[WARN] ({field}) empty reference for thesisID={row['thesisID']}; skipped")
            continue
        metrics, sim = compute_metrics(reference, predicted, threshold)
        rows.append({"thesisID": row["thesisID"], **{m: round(metrics[m], 2) for m in METRICS}})

        # Predictions that match no reference value, for manual inspection
        norm_pred_idx = [i for i, v in enumerate(predicted) if normalize_string(v)]
        if sim.size:
            for sim_row, i in zip(sim, norm_pred_idx):
                if sim_row.max() < threshold:
                    mismatches.append({"thesisID": row["thesisID"], "predicted_value": predicted[i],
                                       "reference_values": " | ".join(reference), "max_similarity": round(sim_row.max(), 2)})

    per_thesis = pd.DataFrame(rows, columns=["thesisID"] + METRICS)
    per_thesis.to_csv(OUTPUT_DIR / f"{mode}_{field}_per_thesis.csv", index=False)
    pd.DataFrame(mismatches, columns=["thesisID", "predicted_value", "reference_values", "max_similarity"]).to_csv(
        OUTPUT_DIR / f"{mode}_{field}_mismatches.csv", index=False)

    averages = per_thesis[METRICS].mean()
    print(f"[{mode}] {field}: n={len(per_thesis)}  " + "  ".join(f"{m}={averages[m]:.2f}" for m in METRICS) + f"  ({len(mismatches)} mismatched predictions)")
    return {m: float(averages[m]) for m in METRICS}, len(per_thesis)


def main():
    parser = argparse.ArgumentParser(description="Evaluate objective label predictions against the ground truth.")
    parser.add_argument("--mode", choices=["zero-shot", "few-shot", "all"], default="all")
    parser.add_argument("--field", choices=FIELDS + ["all"], default="all")
    parser.add_argument("--threshold", type=float, default=80.0, help="Minimum RapidFuzz ratio (0-100) to count as a match.")
    args = parser.parse_args()
    if not 0 <= args.threshold <= 100:
        parser.error("--threshold must be between 0 and 100.")

    ground_truth = pd.read_csv(GROUND_TRUTH_CSV, dtype=str)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    fields = FIELDS if args.field == "all" else [args.field]
    modes = ["zero-shot", "few-shot"] if args.mode == "all" else [args.mode]

    for mode in modes:
        predictions_csv = PREDICTIONS_DIR / f"predictions_{mode}.csv"
        if not predictions_csv.exists():
            print(f"[SKIP] No predictions for {mode}: {predictions_csv}")
            continue
        predictions = pd.read_csv(predictions_csv, dtype=str)
        collected, counts = {}, {}
        for field in fields:
            collected[field], counts[field] = evaluate_field(field, mode, args.threshold, ground_truth, predictions)

        summary = {"mode": mode, "threshold": args.threshold, "n_theses": counts}
        for metric in METRICS:
            per_field = {f: round(collected[f][metric], 3) for f in fields}
            per_field["mean_over_fields"] = round(float(np.mean(list(per_field.values()))), 4)
            summary[metric] = per_field
        summary_path = OUTPUT_DIR / f"{mode}_summary.json"
        summary_path.write_text(json.dumps(summary, indent=4), encoding="utf-8")
        print(f"Wrote {summary_path}")


if __name__ == "__main__":
    main()
