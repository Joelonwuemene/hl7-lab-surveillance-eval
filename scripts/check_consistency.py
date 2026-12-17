"""Check that the HL7 messages, labels.json and the generator all agree.

1. label-vs-message: each label's fields match what is in its .hl7 file, and
   the key MSH/PID/OBR/OBX fields are filled in where expected.
2. generator-vs-files: the generator's case definitions, built in memory,
   reproduce every .hl7 file and the whole labels.json document byte for byte,
   except the sign-off fields set by hand during review (SIGN_OFF_FIELDS).

Read-only: it never writes a file and never calls the generator's main().
Exits with status 1 if any check fails.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MESSAGES_DIR = ROOT / "data" / "messages"
LABELS_PATH = ROOT / "data" / "labels.json"
GENERATOR = ROOT / "scripts" / "build_synthetic_data.py"

# Set by hand when labels.json is signed off, so the generator cannot predict them.
SIGN_OFF_FIELDS = {"_status", "_warning", "_reviewed_by", "_reviewed_on"}


def check_labels_vs_messages(doc: dict) -> int:
    errors = 0
    n_checks = 0
    for label in doc["labels"]:
        text = (MESSAGES_DIR / f"{label['message_id']}.hl7").read_text(encoding="utf-8")
        segs = {s.split("|")[0]: s.split("|") for s in text.splitlines()}
        # MSH-1 is the field separator itself, so msh[n] is MSH-(n+1).
        msh, pid, obr, obx = segs["MSH"], segs["PID"], segs["OBR"], segs["OBX"]
        code, name, system = obx[3].split("^")[:3]
        checks = {
            "MSH-6": msh[5].startswith("SYNTHETIC_PUBLIC_HEALTH"),
            "MSH-7": msh[6].endswith("-0800"),
            "MSH-9": msh[8] == "ORU^R01^ORU_R01",
            "MSH-11": msh[10] == "T",
            "MSH-12": msh[11] == "2.5.1",
            "MSH-21": msh[20].startswith("PHLabReport"),
            "PID-3": pid[3].endswith("^MR"),
            "PID-7": len(pid[7]) == 8,
            "OBR-4=OBX-3": obr[4] == obx[3],
            "OBR-7": len(obr[7]) == 12,
            "OBR-14": len(obr[14]) == 12,
            "OBR-16": "NPI" in obr[16],
            "OBR-22": len(obr[22]) == 12,
            "OBR-25": obr[25] == "F",
            "OBX-11": obx[11] == "F",
            "OBX-14": obx[14] == obr[7],
            "region": label["facility_region"] in msh[3],
            "date": obr[7][:8] == label["collection_date"].replace("-", ""),
            "test": name == label["test_name"],
            "loinc": (code if system == "LN" else None) == label["loinc_code"],
            "value": label["result_value"] in obx[5],
            "units": (obx[6] == "") == (obx[2] != "NM" or label["case_type"] == "messy_missing_units"),
        }
        n_checks = len(checks)
        bad = [k for k, ok in checks.items() if not ok]
        if bad:
            errors += 1
            print(f"  {label['message_id']}: {bad}")
    print(f"label-vs-message: {len(doc['labels'])} messages, {n_checks} checks each, errors: {errors}")
    return errors


def check_generator_vs_files(doc: dict) -> int:
    spec = importlib.util.spec_from_file_location("build_synthetic_data", GENERATOR)
    gen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gen)  # defines functions only; main() is not called

    mismatches = 0
    labels = []
    for i, case in enumerate(gen.CASES, start=1):
        mid = f"msg_{i:03d}"
        if gen.build_message(i, case) != (MESSAGES_DIR / f"{mid}.hl7").read_text(encoding="utf-8"):
            mismatches += 1
            print(f"  {mid}: message differs from generator")
        labels.append(gen.build_label(i, case))

    expected = gen.build_labels_doc(labels)
    strip = lambda d: {k: v for k, v in d.items() if k not in SIGN_OFF_FIELDS}  # noqa: E731
    exp, act = strip(expected), strip(doc)
    if set(exp) != set(act):
        mismatches += 1
        print(f"  labels.json top-level keys differ: missing {sorted(set(exp) - set(act))}, "
              f"extra {sorted(set(act) - set(exp))}")
    for key in sorted(set(exp) & set(act) - {"labels"}):
        if exp[key] != act[key]:
            mismatches += 1
            print(f"  labels.json {key} differs from generator")
    for e, a in zip(exp.get("labels", []), act.get("labels", [])):
        if e != a:
            mismatches += 1
            print(f"  {a.get('message_id')}: label differs from generator")
    if len(exp.get("labels", [])) != len(act.get("labels", [])):
        mismatches += 1
        print("  labels.json has a different number of labels than the generator")

    print(f"generator-vs-files: {len(gen.CASES)} cases + labels.json header "
          f"(ignoring {', '.join(sorted(SIGN_OFF_FIELDS))}), mismatches: {mismatches}")
    return mismatches


def main() -> None:
    doc = json.loads(LABELS_PATH.read_text(encoding="utf-8"))
    failures = check_labels_vs_messages(doc) + check_generator_vs_files(doc)
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
