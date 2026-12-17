# hl7-lab-surveillance-eval

A small evaluation of how well Claude extracts public health surveillance data
from HL7 v2.5.1 ORU^R01 lab result messages.

**All data is synthetic.** Every patient, ID, facility, address and phone number
is fictional. No real patient information is used anywhere.

## Purpose

Electronic lab reports reach public health agencies as HL7 v2 messages. To act
on them, an agency needs a few fields: what was tested, what was found, whether
it is positive, whether it must be reported, when the specimen was collected,
and where it came from. Labs often send messy messages: local codes instead of
LOINC, results as free text, missing units.

This project asks: given one HL7 message, can Claude return those fields
correctly, in a structured form, without seeing patient identifiers?

## How it works

### Test set

20 synthetic ORU^R01 messages in `data/messages/`, one OBX result each:

| Group | Messages | Content |
|---|---|---|
| Notifiable | msg_001–008 | Salmonella, measles IgM, TB NAAT, Legionella antigen, hepatitis A IgM, influenza A PCR, Campylobacter, N. meningitidis |
| Non-notifiable | msg_009–016 | Blood counts, glucose, HbA1c, creatinine, potassium, TSH |
| Deliberately messy | msg_017–020 | Missing units; local code instead of LOINC; free-text Shigella result; negative TB test |

`data/labels.json` holds the expected answer for each message. The labels were
reviewed and corrected by hand; every decision is recorded in
[`data/REVIEW_NOTES.md`](data/REVIEW_NOTES.md). `data/notifiable_conditions.json`
is a demo list of notifiable organisms for this evaluation only, not any real
jurisdiction's list.

### Identifier removal

Before any message is sent to the API, `src/extract.py` blanks the patient
identifier fields in PID (PID-3 ID, PID-5 name, PID-7 date of birth, PID-11
address, PID-13 phone). It then checks that none of the patient ID, family and
given name, birth date, street, ZIP code or phone number appears anywhere in the
outgoing text, and stops without sending if one does. Surveillance fields do not
need identifiers, so the model never sees them.

### Structured output

The model answers through a single tool, `record_lab_result`, whose JSON schema
is enforced with `strict: true`, so every answer parses and has every field.
`tool_choice` is `auto`: forcing the tool (`any` or `tool`) returns HTTP 400 on
`claude-sonnet-5-5`, which was confirmed in testing. If no tool call comes back,
the script retries once. In both runs all 20 messages returned a valid tool call
on the first attempt.

The prompt gives the model the field definitions and the notifiable list. It
never sees the labels.

### Scoring rules (`src/evaluate.py`)

- 8 fields per message, 160 per run: `test_name`, `loinc_code`, `result_value`,
  `organism`, `is_positive`, `is_notifiable`, `collection_date`, `facility_region`.
- `null` in a label is a real answer: `null` vs `null` is a match.
- `organism`: exact match after normalising case, whitespace and a trailing
  period. A more specific answer than the label (e.g. "Legionella pneumophila"
  for "Legionella") counts as a match but is flagged "over-specific".
  "Salmonella sp." is not treated as more specific than "Salmonella".
- `result_value`, `test_name`, `facility_region`: raw text, case-insensitive,
  trimmed. `loinc_code`, `collection_date`, booleans: exact.
- `is_notifiable` is also checked against the notifiable list, so each error is
  attributed to a wrong organism/positivity or a wrong application of the rule.
  Missed notifiable results (false negatives) are reported separately as the
  most serious error, since they would not be reported to public health.

`scripts/check_consistency.py` separately checks that the messages, labels and
the data generator all agree.

## Results

Model: `claude-sonnet-5-5`, effort `high`, one run per configuration.

| | Run 1 | Run 2 |
|---|---|---|
| Run performed (UTC) | 2026-12-17 17:39 | 2026-12-17 17:47 |
| Fields correct | 156/160 (97.5%) | 160/160 on this test set |
| Messages with every field correct | 16/20 | 20/20 |
| `organism` | 16/20 | 20/20 |
| All other 7 fields | 20/20 each | 20/20 each |
| Missed notifiable results | 0 | 0 |
| Wrongly flagged as notifiable | 0 | 0 |
| Estimated cost | $0.1564 | $0.1598 |

Full reports: [`results/run1/report.md`](results/run1/report.md),
[`results/run2/report.md`](results/run2/report.md).

**What changed between the runs: the reference list, not the model or the
prompt template.** All four run 1 errors were in `organism`: the model answered
"Measles", "Hepatitis A" and "Influenza A" where the labels say "Measles virus",
"Hepatitis A virus" and "Influenza A virus". Those short names came from the
notifiable list, which the prompt includes. The list and the labels used
different names for the same organisms. Three list entries were renamed to match
the labels; nothing else in the prompt, tool or labels changed. In run 2 exactly
those four answers changed and every other answer was identical.

A sample output for a public health officer, generated from run 2:
[`results/run2/surveillance_summary.md`](results/run2/surveillance_summary.md).

## Key findings

- **The eval found an inconsistency in its own reference data before it found a
  model error.** Run 1's errors were a naming mismatch between two files the
  project wrote, not misread messages.
- **In this run, the model used the names from the reference list in its
  prompt.** Any list
  given to the model becomes part of what is being tested, and its wording has
  to match the labels.
- **No notifiable result was missed in either run**, including the messy ones:
  a local code (msg_018), a free-text Shigella result (msg_019) and a negative
  TB test correctly marked not notifiable (msg_020).
- **Identifier removal did not get in the way.** Every field was extracted
  without PID identifiers.
- **Cost is small:** about $0.16 per run of 20 messages, under 1 cent a message.

## Limitations

- **20 synthetic messages.** Far too few to estimate accuracy on real lab
  traffic; one more error would move the score by 0.6 points.
- **Generated with Claude's help and tested on Claude.** The messages and draft
  labels were written with Claude's help, then the same model family was
  evaluated on them. The messages may suit the model's own habits.
- **One run per configuration.** Run-to-run variation was not measured.
- **The test set is too easy to find the model's limits.** Run 2 got every field
  right, so this set cannot tell how much harder messages would lower the score.
- One OBX per message, one sending system's style, labels reviewed by one person.

## Next steps

- Harder messages: multiple OBX segments per message, panels, corrected and
  preliminary results, susceptibility results, conflicting codes, more free text.
- Repeated runs per configuration to measure variation.
- Other models (for example Claude Opus 5.5 and Claude Haiku 5.5) for
  accuracy versus cost.
- More messages, including formats from different lab systems.

## How to run

Requires Python 3.10+.

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Put `ANTHROPIC_API_KEY=...` in a `.env` file in the project root (ignored by git).

```bash
.venv/bin/python scripts/check_consistency.py      # messages, labels and generator agree
.venv/bin/python src/extract.py --run run3         # calls the API; writes results/run3/extractions.json
.venv/bin/python src/evaluate.py --run run3        # writes results/run3/report.md
.venv/bin/python src/summarize.py --run run3       # writes results/run3/surveillance_summary.md
```

Each run goes in its own folder and existing runs are never overwritten. The
model name is set once, in `config.py`. `scripts/build_synthetic_data.py`
refuses to run while `labels.json` is marked `REVIEWED`.

## Cost per run

20 messages on `claude-sonnet-5-5` at $2 / $10 per million input / output
tokens (output includes the model's thinking):

| Run | Input tokens | Output tokens | Estimated cost |
|---|---|---|---|
| Run 1 | 33,316 | 8,977 | $0.1564 |
| Run 2 | 33,436 | 9,294 | $0.1598 |

## Project layout

```
config.py                      model name and paths
data/messages/                 20 synthetic HL7 messages
data/labels.json               reviewed expected answers
data/notifiable_conditions.json  demo notifiable list
data/REVIEW_NOTES.md           every labelling and reference decision
scripts/build_synthetic_data.py  data generator (locked once labels are reviewed)
scripts/check_consistency.py   messages / labels / generator agreement check
src/extract.py                 identifier removal + extraction
src/evaluate.py                scoring and report
src/summarize.py               one-page surveillance summary
results/run1/, results/run2/   outputs of each run
```

---

Author: [Joel Onwuemene (Interoplix)](https://interoplix.com)
