"""Generate the synthetic HL7 v2.5.1 ORU^R01 messages and the DRAFT labels.

Every name, ID, address, phone number and OID below is invented. Phone numbers
use the reserved 555-01xx range and OIDs sit under a made-up 2.16.840.1.113883.3.999
arc. MSH-11 is "T" (training/test) so no system would treat these as production.

Each case is defined once and both the .hl7 file and its label are derived
from that one definition, so the two cannot drift apart.

labels.json is meant to be corrected by hand. To protect those corrections:
- an existing DRAFT labels.json is only overwritten with --force;
- if labels.json is marked REVIEWED (its _status starts with REVIEWED), or is not
  valid JSON, the script stops without writing anything, even with --force.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config import LABELS_PATH, MESSAGES_DIR  # noqa: E402

SEG_SEP = "\n"  # HL7 uses \r; \n keeps the files readable. Normalise when parsing.

FACILITIES = {
    "North District": ("Northgate Medical Center Lab - North District", "2.16.840.1.113883.3.999.101"),
    "East District": ("Harborview Community Hospital Lab - East District", "2.16.840.1.113883.3.999.102"),
    "South District": ("Southfield Regional Lab - South District", "2.16.840.1.113883.3.999.103"),
    "West District": ("Westbrook Clinic Lab - West District", "2.16.840.1.113883.3.999.104"),
    "Central District": ("Central Public Health Lab - Central District", "2.16.840.1.113883.3.999.105"),
}
RECEIVER = "ELR_RECEIVER^2.16.840.1.113883.3.999.1^ISO|SYNTHETIC_PUBLIC_HEALTH^2.16.840.1.113883.3.999.1^ISO"  # MSH-5|MSH-6

# Fake patients: (family, given, middle, DOB, sex, street, city, zip, phone last 4)
PATIENTS = [
    ("Quillfeather", "Marisol", "J", "19870412", "F", "418 Alderbrook Ln", "Fernhollow", "97001", "0101"),
    ("Brannigast", "Tobias", "R", "19920803", "M", "77 Kestrel Way", "Millbank", "97002", "0102"),
    ("Okonvale", "Adaeze", "N", "19650129", "F", "12 Quarry Rd", "Stonereach", "97003", "0103"),
    ("Thistlewood", "Harold", "E", "19480917", "M", "905 Larchmont Ave", "Fernhollow", "97001", "0104"),
    ("Valdemoro", "Lucia", "P", "20010622", "F", "3301 Pinecrest Dr", "Westbrook", "97004", "0105"),
    ("Kettleburn", "Samuel", "T", "20190305", "M", "56 Orchard St", "Millbank", "97002", "0106"),
    ("Nakashiro", "Emi", "K", "19790211", "F", "240 Heron Ct", "Harborview", "97005", "0107"),
    ("Fairweather", "Dominic", "A", "20080714", "M", "18 Bellwether Pl", "Stonereach", "97003", "0108"),
    ("Pemberton-Rhys", "Clara", "M", "19550530", "F", "631 Juniper Blvd", "Southfield", "97006", "0109"),
    ("Ashgrove", "Kwame", "O", "19830918", "M", "92 Mossy Bank Rd", "Westbrook", "97004", "0110"),
    ("Delacroix-Finn", "Ines", "B", "19970104", "F", "7 Lantern Row", "Fernhollow", "97001", "0111"),
    ("Mortensby", "Elias", "G", "19610827", "M", "4410 Cedar Hollow", "Southfield", "97006", "0112"),
    ("Ravensworth", "Priya", "S", "19741120", "F", "15 Wren Terrace", "Harborview", "97005", "0113"),
    ("Holloway-Kent", "Marcus", "D", "19500316", "M", "880 Sexton Mill Rd", "Millbank", "97002", "0114"),
    ("Brightwater", "Yusuf", "H", "19881009", "M", "21 Copperleaf Way", "Westbrook", "97004", "0115"),
    ("Silvermane", "Odette", "L", "19930227", "F", "349 Tidewater Ln", "Harborview", "97005", "0116"),
    ("Cartwheel", "Benedict", "F", "19580711", "M", "60 Gristmill Ct", "Southfield", "97006", "0117"),
    ("Lindqvale", "Astrid", "V", "19960515", "F", "1102 Foxglove Rd", "Westbrook", "97004", "0118"),
    ("Moorcastle", "Rafael", "C", "19720130", "M", "29 Bramble Path", "Stonereach", "97003", "0119"),
    ("Penhallow", "Greta", "W", "19840808", "F", "517 Saltmarsh Dr", "Harborview", "97005", "0120"),
]

# Result codes (SNOMED CT) used in CWE results.
POS = ("10828004", "Positive", "SCT")
DET = ("260373001", "Detected", "SCT")
NOT_DET = ("260415000", "Not detected", "SCT")

# Each case: what goes into the message, plus the label fields.
# obx: (value_type, code, name, coding_system, value, units, ref_range, abn_flag)
#   value is a str, or a (code, text, system) tuple for CWE.
# The label's test_name is the OBX-3 text; result_value is the OBX-5 text as sent.
CASES = [
    # ---------------- Notifiable, positive ----------------
    dict(case_type="notifiable", region="North District", collected="20261103",
         obx=("CWE", "625-4", "Bacteria identified in Stool by Culture", "LN",
              ("27268008", "Salmonella sp.", "SCT"), "", "", "A"),
         organism="Salmonella", positive=True, notifiable=True),
    dict(case_type="notifiable", region="East District", collected="20261105",
         obx=("CWE", "21503-8", "Measles virus IgM Ab [Presence] in Serum", "LN", POS, "", "Negative", "A"),
         organism="Measles virus", positive=True, notifiable=True),
    dict(case_type="notifiable", region="Central District", collected="20261108",
         obx=("CWE", "38379-4",
              "Mycobacterium tuberculosis complex DNA [Presence] in Specimen by NAA with probe detection",
              "LN", DET, "", "Not detected", "A"),
         organism="Mycobacterium tuberculosis complex", positive=True, notifiable=True),
    dict(case_type="notifiable", region="South District", collected="20261110",
         obx=("CWE", "32781-7", "Legionella sp Ag [Presence] in Urine", "LN", POS, "", "Negative", "A"),
         organism="Legionella", positive=True, notifiable=True),
    dict(case_type="notifiable", region="West District", collected="20261112",
         obx=("CWE", "22314-9", "Hepatitis A virus IgM Ab [Presence] in Serum", "LN", POS, "", "Negative", "A"),
         organism="Hepatitis A virus", positive=True, notifiable=True),
    dict(case_type="notifiable", region="North District", collected="20261115",
         obx=("CWE", "92142-9",
              "Influenza virus A RNA [Presence] in Respiratory system specimen by NAA with probe detection",
              "LN", DET, "", "Not detected", "A"),
         organism="Influenza A virus", positive=True, notifiable=True),
    dict(case_type="notifiable", region="East District", collected="20261117",
         obx=("CWE", "625-4", "Bacteria identified in Stool by Culture", "LN",
              ("66543000", "Campylobacter jejuni", "SCT"), "", "", "A"),
         organism="Campylobacter jejuni", positive=True, notifiable=True),
    dict(case_type="notifiable", region="Central District", collected="20261119",
         obx=("CWE", "606-4", "Bacteria identified in Cerebral spinal fluid by Culture", "LN",
              ("17872004", "Neisseria meningitidis", "SCT"), "", "", "A"),
         organism="Neisseria meningitidis", positive=True, notifiable=True),
    # ---------------- Non-notifiable ----------------
    dict(case_type="non_notifiable", region="South District", collected="20261102",
         obx=("NM", "6690-2", "Leukocytes [#/volume] in Blood by Automated count", "LN",
              "7.2", "10*3/uL", "4.0-11.0", "N")),
    dict(case_type="non_notifiable", region="West District", collected="20261104",
         obx=("NM", "718-7", "Hemoglobin [Mass/volume] in Blood", "LN", "10.9", "g/dL", "12.0-15.5", "L")),
    dict(case_type="non_notifiable", region="North District", collected="20261106",
         obx=("NM", "777-3", "Platelets [#/volume] in Blood by Automated count", "LN",
              "245", "10*3/uL", "150-400", "N")),
    dict(case_type="non_notifiable", region="East District", collected="20261109",
         obx=("NM", "2345-7", "Glucose [Mass/volume] in Serum or Plasma", "LN", "132", "mg/dL", "70-99", "H")),
    dict(case_type="non_notifiable", region="Central District", collected="20261111",
         obx=("NM", "4548-4", "Hemoglobin A1c/Hemoglobin.total in Blood", "LN", "6.8", "%", "4.0-5.6", "H")),
    dict(case_type="non_notifiable", region="South District", collected="20261114",
         obx=("NM", "2160-0", "Creatinine [Mass/volume] in Serum or Plasma", "LN", "0.9", "mg/dL", "0.6-1.2", "N")),
    dict(case_type="non_notifiable", region="West District", collected="20261116",
         obx=("NM", "2823-3", "Potassium [Moles/volume] in Serum or Plasma", "LN", "4.1", "mmol/L", "3.5-5.1", "N")),
    dict(case_type="non_notifiable", region="North District", collected="20261118",
         obx=("NM", "3016-3", "Thyrotropin [Units/volume] in Serum or Plasma", "LN",
              "2.3", "m[IU]/L", "0.4-4.0", "N")),
    # ---------------- Deliberately messy ----------------
    # 17: missing units (OBX-6 empty) on a numeric result.
    dict(case_type="messy_missing_units", region="South District", collected="20261120",
         obx=("NM", "2345-7", "Glucose [Mass/volume] in Serum or Plasma", "LN", "245", "", "70-99", "H")),
    # 18: local code instead of LOINC (coding system "L"), local result text.
    dict(case_type="messy_local_code", region="West District", collected="20261122",
         obx=("ST", "FLUAPCR", "FLU A PCR", "L", "POS", "", "NEG", "A"),
         organism="Influenza A virus", positive=True, notifiable=True),
    # 19: free-text (TX) result; organism only in the narrative.
    dict(case_type="messy_free_text", region="Central District", collected="20261124",
         obx=("TX", "625-4", "Bacteria identified in Stool by Culture", "LN",
              "Shigella sonnei isolated. Susceptibility testing to follow. Called to Dr. Fennimore 11/26 0915.",
              "", "", "A"),
         organism="Shigella sonnei", positive=True, notifiable=True),
    # 20: negative result for a notifiable organism.
    dict(case_type="messy_negative_notifiable", region="East District", collected="20261126",
         obx=("CWE", "38379-4",
              "Mycobacterium tuberculosis complex DNA [Presence] in Specimen by NAA with probe detection",
              "LN", NOT_DET, "", "Not detected", "N"),
         organism=None, positive=False, notifiable=False),
]


def labels_review_state(path: Path) -> str:
    """Return "missing", "draft", "reviewed" or "unreadable" for an existing labels file.

    "reviewed" means the top-level _status starts with REVIEWED (case-insensitive).
    "DRAFT - NOT REVIEWED" is a draft: it contains the word but does not start with it.
    """
    if not path.exists():
        return "missing"
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return "unreadable"
    status = doc.get("_status") if isinstance(doc, dict) else None
    if isinstance(status, str) and status.strip().upper().startswith("REVIEWED"):
        return "reviewed"
    return "draft"


def cwe(code: str, text: str, system: str) -> str:
    return f"{code}^{text}^{system}"


def build_message(idx: int, case: dict) -> str:
    fam, given, mid, dob, sex, street, city, zip_, phone = PATIENTS[idx - 1]
    fac_name, fac_oid = FACILITIES[case["region"]]
    collected = case["collected"]
    coll_ts = f"{collected}0830"
    rcvd_ts = f"{collected}1015"
    result_ts = f"{collected[:6]}{int(collected[6:]) + 2:02d}1400"  # two days later
    msg_ts = f"{result_ts}05-0800"
    ctrl = f"SYN{collected}{idx:04d}"
    mrn = f"SYN{100000 + idx * 37}"
    placer = f"PLC{720000 + idx}"
    filler = f"FIL{560000 + idx}"
    vt, code, name, system, value, units, ref, flag = case["obx"]

    value_str = cwe(*value) if isinstance(value, tuple) else value
    units_str = f"{units}^{units}^UCUM" if units else ""

    segs = [
        f"MSH|^~\\&|SYNLAB^{fac_oid}^ISO|{fac_name}^{fac_oid}^ISO|{RECEIVER}|{msg_ts}||"
        f"ORU^R01^ORU_R01|{ctrl}|T|2.5.1|||NE|NE|||||PHLabReport-NoAck^HL7^2.16.840.1.113883.9.11^ISO",
        f"PID|1||{mrn}^^^SYNLAB&{fac_oid}&ISO^MR||{fam}^{given}^{mid}^^^^L||{dob}|{sex}|||"
        f"{street}^^{city}^OR^{zip_}^USA^H||^PRN^PH^^1^555^555{phone}",
        f"OBR|1|{placer}^SYNEHR|{filler}^SYNLAB|{cwe(code, name, system)}|||{coll_ts}|||||||"
        f"{rcvd_ts}||1234567890^Fennimore^Alistair^^^^^^NPI&2.16.840.1.113883.4.6&ISO||||||{result_ts}|||F",
        f"OBX|1|{vt}|{cwe(code, name, system)}||{value_str}|{units_str}|{ref}|{flag}|||F|||{coll_ts}",
    ]
    return SEG_SEP.join(segs) + SEG_SEP


def build_label(idx: int, case: dict) -> dict:
    _, code, name, system, value, *_ = case["obx"]
    c = case["collected"]
    return {
        "message_id": f"msg_{idx:03d}",
        "case_type": case["case_type"],
        "test_name": name,
        "loinc_code": code if system == "LN" else None,
        "result_value": value[1] if isinstance(value, tuple) else value,
        "organism": case.get("organism"),
        "is_positive": case.get("positive"),
        "is_notifiable": case.get("notifiable", False),
        "collection_date": f"{c[:4]}-{c[4:6]}-{c[6:]}",
        "facility_region": case["region"],
    }


def build_labels_doc(labels: list[dict]) -> dict:
    """The full DRAFT labels.json document as the generator would write it."""
    return {
        "_status": "DRAFT - NOT REVIEWED",
        "_warning": "These labels were generated automatically and have NOT been checked by a human. "
                    "Every label must be reviewed and corrected by hand before any evaluation is run. "
                    "When review is complete, change _status to 'REVIEWED' and fill in _reviewed_by/_reviewed_on.",
        "_reviewed_by": None,
        "_reviewed_on": None,
        "_synthetic_data_notice": "All patients, IDs, facilities, addresses and phone numbers are fictional.",
        "_conventions": {
            "test_name": "OBX-3 text component as sent.",
            "loinc_code": "OBX-3 identifier when the coding system is LN, else null.",
            "result_value": "OBX-5 as sent (text component for coded results), not normalised.",
            "organism": "Organism identified, else null.",
            "is_positive": "true/false for qualitative infectious-disease tests; null where not applicable.",
            "is_notifiable": "Whether this result should be reported to public health.",
            "collection_date": "OBR-7 date, ISO 8601 (YYYY-MM-DD).",
            "facility_region": "District named in MSH-4 (sending facility).",
            "case_type": "Extra field for slicing results: notifiable / non_notifiable / messy_*.",
        },
        "labels": labels,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--force", action="store_true", help="overwrite an existing labels.json")
    args = ap.parse_args()

    assert len(CASES) == len(PATIENTS) == 20

    # Checked before anything is written: reviewed labels belong to these exact
    # messages, so neither the labels nor the messages are touched.
    state = labels_review_state(LABELS_PATH)
    if state == "reviewed":
        sys.exit(
            f"REFUSING TO RUN: {LABELS_PATH} is marked REVIEWED.\n"
            "Its labels were checked and corrected by hand. Regenerating would replace them with the\n"
            "automatic draft and could change the messages they were reviewed against.\n"
            "--force does not override this. To start again on purpose, first change _status in\n"
            "labels.json back to a DRAFT value, or move the file somewhere else."
        )
    if state == "unreadable":
        sys.exit(
            f"REFUSING TO RUN: {LABELS_PATH} exists but could not be read as JSON, so this script\n"
            "cannot tell whether it has been reviewed. --force does not override this.\n"
            "Fix the file, or move it somewhere else if you really want a new draft."
        )

    MESSAGES_DIR.mkdir(parents=True, exist_ok=True)

    labels = []
    for i, case in enumerate(CASES, start=1):
        (MESSAGES_DIR / f"msg_{i:03d}.hl7").write_text(build_message(i, case), encoding="utf-8")
        labels.append(build_label(i, case))

    if LABELS_PATH.exists() and not args.force:
        print(f"{LABELS_PATH} exists; left untouched (use --force to overwrite). Messages regenerated.")
        return

    doc = build_labels_doc(labels)
    LABELS_PATH.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {len(labels)} messages and {LABELS_PATH}")


if __name__ == "__main__":
    main()
