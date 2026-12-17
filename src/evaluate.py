"""Score results/<run>/extractions.json against data/labels.json; write results/<run>/report.md.

Scoring rules
- null in a label is a real answer: null vs null is a match, null vs a value is not.
- organism: exact match after normalisation (case-insensitive, trimmed, inner
  whitespace collapsed, trailing period dropped). If the model's organism is the
  label's organism plus more words (e.g. "Legionella pneumophila" for
  "Legionella"), it counts as a match but is flagged "over-specific".
- result_value, test_name, facility_region: raw text, case-insensitive, trimmed.
- loinc_code, collection_date: exact after trimming. Booleans: exact.
- is_notifiable errors are attributed using data/notifiable_conditions.json:
  "wrong organism/positivity" if the model applied the rule correctly to its own
  (wrong) organism or positivity, "wrong rule" if its own organism and positivity
  imply a different answer.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config import DATA_DIR, LABELS_PATH, PROJECT_ROOT  # noqa: E402

RESULTS_DIR = PROJECT_ROOT / "results"  # reads results/<run>/extractions.json, writes results/<run>/report.md
CONDITIONS_PATH = DATA_DIR / "notifiable_conditions.json"

FIELDS = ["test_name", "loinc_code", "result_value", "organism", "is_positive",
          "is_notifiable", "collection_date", "facility_region"]
MISSING = object()  # no extraction at all for this message


def norm_text(v):
    return v.strip().casefold() if isinstance(v, str) else v


def norm_organism(v):
    if not isinstance(v, str):
        return v
    v = re.sub(r"\s+", " ", v.strip().casefold())
    return v[:-1] if v.endswith(".") else v


def compare(field: str, expected, actual) -> tuple[bool, str | None]:
    """Return (match, flag). flag is "over-specific" for a more specific organism."""
    if actual is MISSING:
        return False, None
    if expected is None or actual is None:
        return expected is None and actual is None, None
    if field == "organism":
        e, a = norm_organism(expected), norm_organism(actual)
        if a == e:
            return True, None
        # More words after the label's organism = more specific. "sp."/"spp." only mean
        # "species not named", so "Salmonella sp." is not more specific than "Salmonella".
        if a.startswith(e + " ") and a[len(e) + 1:].rstrip(".") not in {"sp", "spp"}:
            return True, "over-specific"
        return False, None
    if field in ("result_value", "test_name", "facility_region"):
        return norm_text(expected) == norm_text(actual), None
    if field in ("loinc_code", "collection_date"):
        return str(expected).strip() == str(actual).strip(), None
    return expected == actual, None


def load_conditions() -> list[str]:
    data = json.loads(CONDITIONS_PATH.read_text(encoding="utf-8"))
    return [norm_organism(o) for o in data["notifiable_organisms"]]


def on_list(organism, conditions: list[str]) -> bool:
    """True if the organism names a listed condition, matched at word boundaries
    ("Measles" matches "Measles virus"; "Salmonella" matches "Salmonella sp.")."""
    if not isinstance(organism, str):
        return False
    o = norm_organism(organism)
    return any(re.search(rf"(^|\b){re.escape(c)}(\b|$)", o) for c in conditions)


def rule_says_notifiable(rec: dict, conditions: list[str]) -> bool:
    return rec.get("is_positive") is True and on_list(rec.get("organism"), conditions)


def fmt(v) -> str:
    if v is MISSING:
        return "*(no extraction)*"
    if v is None:
        return "`null`"
    if isinstance(v, bool):
        return f"`{str(v).lower()}`"
    return "`" + str(v).replace("|", "\\|").replace("\n", " ") + "`"


def main() -> None:
    ap = argparse.ArgumentParser(description="Score a run's extractions against the labels.")
    ap.add_argument("--run", required=True, help="run name under results/")
    args = ap.parse_args()
    run_dir = RESULTS_DIR / args.run
    extractions_path, report_path = run_dir / "extractions.json", run_dir / "report.md"
    if report_path.exists():
        sys.exit(f"{report_path.relative_to(PROJECT_ROOT)} already exists; reports are never overwritten.")

    labels_doc = json.loads(LABELS_PATH.read_text(encoding="utf-8"))
    run = json.loads(extractions_path.read_text(encoding="utf-8"))
    conditions = load_conditions()
    extractions = {r["message_id"]: r.get("extraction") for r in run["records"]}

    per_field = {f: [0, 0] for f in FIELDS}  # [matches, total]
    mistakes, over_specific, false_negatives, false_positives = [], [], [], []
    notifiable_sources, label_rule_issues = [], []

    for label in labels_doc["labels"]:
        mid = label["message_id"]
        ext = extractions.get(mid)
        for f in FIELDS:
            actual = MISSING if ext is None else ext.get(f)
            ok, flag = compare(f, label[f], actual)
            per_field[f][0] += ok
            per_field[f][1] += 1
            if flag == "over-specific":
                over_specific.append((mid, label[f], actual))
            if not ok:
                mistakes.append((mid, f, label[f], actual))

        # Labels themselves should follow the demo rule; say so if one does not.
        if label["is_notifiable"] != rule_says_notifiable(label, conditions):
            label_rule_issues.append(mid)

        if ext is None:
            if label["is_notifiable"]:
                false_negatives.append((mid, label, None, "no extraction"))
            continue
        if label["is_notifiable"] == ext.get("is_notifiable"):
            continue
        model_rule = rule_says_notifiable(ext, conditions)
        if ext.get("is_notifiable") == model_rule:
            source = "wrong organism/positivity (rule applied correctly to the model's own extraction)"
        else:
            source = (f"wrong rule (the model's own organism/positivity imply "
                      f"is_notifiable={str(model_rule).lower()})")
        notifiable_sources.append((mid, source))
        if label["is_notifiable"] and not ext.get("is_notifiable"):
            false_negatives.append((mid, label, ext, source))
        else:
            false_positives.append((mid, label, ext, source))

    total_match = sum(m for m, _ in per_field.values())
    total = sum(t for _, t in per_field.values())
    n_msgs = len(labels_doc["labels"])
    n_extracted = sum(1 for l in labels_doc["labels"] if extractions.get(l["message_id"]) is not None)
    perfect = n_msgs - len({m[0] for m in mistakes})

    out = []
    out.append("# HL7 lab surveillance extraction: evaluation report\n")
    out.append(f"- Model: `{run['model']}`, run at {run['run_at']}")
    out.append(f"- Labels: `{labels_doc['_status']}` by {labels_doc.get('_reviewed_by')} "
               f"on {labels_doc.get('_reviewed_on')}")
    out.append(f"- Messages: {n_msgs}; extracted: {n_extracted}; all fields correct: {perfect}")
    u = run["usage_totals"]
    out.append(f"- Tokens: {u['input_tokens']:,} input, {u['output_tokens']:,} output; "
               f"estimated cost ${run['estimated_cost_usd']:.4f}\n")

    out.append(f"## Overall accuracy\n\n**{total_match}/{total} fields = {total_match / total:.1%}**\n")

    out.append("## Accuracy per field\n")
    out.append("| Field | Correct | Accuracy |")
    out.append("|---|---|---|")
    for f in FIELDS:
        m, t = per_field[f]
        out.append(f"| {f} | {m}/{t} | {m / t:.0%} |")
    out.append("")

    out.append("## is_notifiable false negatives (most serious)\n")
    out.append("A notifiable result the model said was not notifiable would not be reported to public health.\n")
    if false_negatives:
        out.append("| Message | Expected organism | Model organism | Model is_positive | Cause |")
        out.append("|---|---|---|---|---|")
        for mid, label, ext, source in false_negatives:
            out.append(f"| {mid} | {fmt(label['organism'])} | "
                       f"{fmt(MISSING if ext is None else ext.get('organism'))} | "
                       f"{fmt(MISSING if ext is None else ext.get('is_positive'))} | {source} |")
    else:
        out.append("**None.** Every notifiable result was flagged as notifiable.")
    out.append("")

    out.append("## is_notifiable false positives\n")
    if false_positives:
        out.append("| Message | Expected organism | Model organism | Cause |")
        out.append("|---|---|---|---|")
        for mid, label, ext, source in false_positives:
            out.append(f"| {mid} | {fmt(label['organism'])} | {fmt(ext.get('organism'))} | {source} |")
    else:
        out.append("None.")
    out.append("")

    out.append("## Over-specific organisms (counted as matches)\n")
    if over_specific:
        out.append("| Message | Label | Model |")
        out.append("|---|---|---|")
        for mid, e, a in over_specific:
            out.append(f"| {mid} | {fmt(e)} | {fmt(a)} |")
    else:
        out.append("None.")
    out.append("")

    out.append(f"## Every mistake ({len(mistakes)})\n")
    if mistakes:
        out.append("| Message | Field | Expected | Actual |")
        out.append("|---|---|---|---|")
        for mid, f, e, a in mistakes:
            out.append(f"| {mid} | {f} | {fmt(e)} | {fmt(a)} |")
    else:
        out.append("None.")
    out.append("")

    out.append("## Notes\n")
    out.append("- Scoring rules are in the docstring of `src/evaluate.py`.")
    out.append("- The notifiable rule used for attributing errors: positive result whose organism names an entry in "
               "`data/notifiable_conditions.json` (word-boundary match).")
    if label_rule_issues:
        out.append(f"- Labels whose `is_notifiable` disagrees with that rule: {', '.join(label_rule_issues)}. "
                   "Check the rule or the labels.")
    else:
        out.append("- Every label's `is_notifiable` agrees with that rule.")
    failed = [l["message_id"] for l in labels_doc["labels"] if extractions.get(l["message_id"]) is None]
    if failed:
        out.append(f"- No extraction for {', '.join(failed)}; all their fields count as wrong.")

    report_path.write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"Wrote {report_path.relative_to(PROJECT_ROOT)}")
    print(f"Overall accuracy: {total_match}/{total} = {total_match / total:.1%}; "
          f"is_notifiable false negatives: {len(false_negatives)}")


if __name__ == "__main__":
    main()
