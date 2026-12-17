"""Turn one run's extractions into a one-page surveillance summary.

Reads results/<run>/extractions.json (the model's extractions, not the labels)
and writes results/<run>/surveillance_summary.md for a public health officer:
notifiable case counts by organism and region, a line list without patient
identifiers, and data quality issues found in the source messages
(missing units, local codes instead of LOINC, free-text results).

The data quality checks read the original .hl7 files because those details
(OBX-2 value type, OBX-6 units, OBX-3 coding system) are not in the extraction
schema. Nothing from the PID segment is used.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config import MESSAGES_DIR, PROJECT_ROOT  # noqa: E402

RESULTS_DIR = PROJECT_ROOT / "results"
FREE_TEXT_TYPES = {"TX", "FT"}  # HL7 free-text value types


def obx_fields(message_id: str) -> list[str]:
    text = (MESSAGES_DIR / f"{message_id}.hl7").read_text(encoding="utf-8")
    return next(l for l in text.splitlines() if l.startswith("OBX|")).split("|")


def data_quality_issues(message_id: str) -> list[str]:
    obx = obx_fields(message_id)
    value_type, code_parts, units = obx[2], obx[3].split("^"), obx[6]
    issues = []
    if len(code_parts) > 2 and code_parts[2] != "LN":
        issues.append(f"Local test code `{code_parts[0]}` (coding system `{code_parts[2]}`) instead of LOINC")
    if value_type == "NM" and not units:
        issues.append("Numeric result with no units (OBX-6 empty)")
    if value_type in FREE_TEXT_TYPES:
        issues.append(f"Free-text result (OBX-2 `{value_type}`); organism had to be read from narrative text")
    return issues


def iso_week(d: str) -> str:
    y, w, _ = date.fromisoformat(d).isocalendar()
    return f"{y}-W{w:02d}"


def main() -> None:
    ap = argparse.ArgumentParser(description="Write a one-page surveillance summary for a run.")
    ap.add_argument("--run", required=True, help="run name under results/")
    args = ap.parse_args()
    run_dir = RESULTS_DIR / args.run
    out_path = run_dir / "surveillance_summary.md"
    if out_path.exists():
        sys.exit(f"{out_path.relative_to(PROJECT_ROOT)} already exists; summaries are never overwritten.")

    run = json.loads((run_dir / "extractions.json").read_text(encoding="utf-8"))
    records = [r for r in run["records"] if r.get("extraction")]
    failed = [r["message_id"] for r in run["records"] if not r.get("extraction")]
    exts = {r["message_id"]: r["extraction"] for r in records}

    dates = sorted(e["collection_date"] for e in exts.values() if e.get("collection_date"))
    notifiable = {m: e for m, e in exts.items() if e.get("is_notifiable")}
    regions = sorted({e.get("facility_region") or "Unknown" for e in exts.values()})
    by_org_region: dict[str, Counter] = defaultdict(Counter)
    for e in notifiable.values():
        by_org_region[e.get("organism") or "Unknown"][e.get("facility_region") or "Unknown"] += 1
    negatives_for_listed = [m for m, e in exts.items()
                            if e.get("is_positive") is False and not e.get("is_notifiable")]
    weeks = Counter(iso_week(e["collection_date"]) for e in notifiable.values() if e.get("collection_date"))
    quality = {m: data_quality_issues(m) for m in sorted(exts)}
    quality = {m: q for m, q in quality.items() if q}

    o = []
    o.append("# Weekly notifiable disease surveillance summary\n")
    o.append("> **SYNTHETIC DATA. Evaluation output, not for public health action.** "
             "All patients, facilities and results are fictional.\n")
    o.append(f"- **Reporting period:** specimens collected {dates[0]} to {dates[-1]}. "
             f"This test set spans {len(set(map(iso_week, dates)))} ISO weeks, so it demonstrates the weekly "
             "format rather than describing one real week.")
    o.append(f"- **Source:** {len(exts)} lab results extracted by `{run['model']}` "
             f"(run `{args.run}`, {run['run_at']}). Patient identifiers were removed before extraction "
             "and none appear here.")
    o.append(f"- **Results received:** {len(exts)} | **Notifiable:** {len(notifiable)} | "
             f"**Negative tests for infectious disease:** {len(negatives_for_listed)} | "
             f"**Regions reporting:** {len(regions)}\n")

    o.append("## Notifiable cases by organism and region\n")
    o.append("| Organism | " + " | ".join(regions) + " | Total |")
    o.append("|---|" + "---|" * len(regions) + "---|")
    for org in sorted(by_org_region, key=lambda k: (-sum(by_org_region[k].values()), k)):
        row = by_org_region[org]
        o.append(f"| {org} | " + " | ".join(str(row.get(r, 0) or "·") for r in regions)
                 + f" | **{sum(row.values())}** |")
    totals = [sum(by_org_region[org].get(r, 0) for org in by_org_region) for r in regions]
    o.append("| **Total** | " + " | ".join(f"**{t}**" for t in totals) + f" | **{len(notifiable)}** |\n")

    o.append("Notifiable cases by collection week: "
             + ", ".join(f"{w}: {n}" for w, n in sorted(weeks.items())) + "\n")

    o.append("## Notifiable case line list\n")
    o.append("| Lab result | Collected | Region | Organism | Test |")
    o.append("|---|---|---|---|---|")
    for m, e in sorted(notifiable.items(), key=lambda kv: (kv[1].get("collection_date") or "", kv[0])):
        o.append(f"| {m} | {e.get('collection_date')} | {e.get('facility_region')} | {e.get('organism')} | "
                 f"{e.get('test_name')} |")
    o.append("")

    o.append("## Data quality issues\n")
    if quality:
        o.append("| Lab result | Issue | Notifiable? |")
        o.append("|---|---|---|")
        for m, issues in quality.items():
            for issue in issues:
                o.append(f"| {m} | {issue} | {'Yes' if exts[m].get('is_notifiable') else 'No'} |")
        o.append("\nResults with local codes or free text need manual checking before they can be "
                 "processed automatically; ask the sending labs to send LOINC codes, coded results and units.")
    else:
        o.append("None found.")
    if failed:
        o.append(f"\n**Not extracted:** {', '.join(failed)}. Review these messages by hand.")
    o.append("")
    o.append("---\n*Generated by `src/summarize.py` from model extractions. On this synthetic test set the same "
             "extractions matched the hand-reviewed labels on all fields (see `report.md`); that does not "
             "establish accuracy on real or harder messages.*")

    out_path.write_text("\n".join(o) + "\n", encoding="utf-8")
    print(f"Wrote {out_path.relative_to(PROJECT_ROOT)}: {len(notifiable)} notifiable cases, "
          f"{sum(len(q) for q in quality.values())} data quality issues")


if __name__ == "__main__":
    main()
