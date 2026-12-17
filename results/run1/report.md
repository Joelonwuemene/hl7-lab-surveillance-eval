# HL7 lab surveillance extraction: evaluation report

- Model: `claude-sonnet-5-5`, run at 2026-12-17T17:39:57+00:00
- Labels: `REVIEWED` by Joel Onwuemene on 2026-12-16
- Messages: 20; extracted: 20; all fields correct: 16
- Tokens: 33,316 input, 8,977 output; estimated cost $0.1564

## Overall accuracy

**156/160 fields = 97.5%**

## Accuracy per field

| Field | Correct | Accuracy |
|---|---|---|
| test_name | 20/20 | 100% |
| loinc_code | 20/20 | 100% |
| result_value | 20/20 | 100% |
| organism | 16/20 | 80% |
| is_positive | 20/20 | 100% |
| is_notifiable | 20/20 | 100% |
| collection_date | 20/20 | 100% |
| facility_region | 20/20 | 100% |

## is_notifiable false negatives (most serious)

A notifiable result the model said was not notifiable would not be reported to public health.

**None.** Every notifiable result was flagged as notifiable.

## is_notifiable false positives

None.

## Over-specific organisms (counted as matches)

None.

## Every mistake (4)

| Message | Field | Expected | Actual |
|---|---|---|---|
| msg_002 | organism | `Measles virus` | `Measles` |
| msg_005 | organism | `Hepatitis A virus` | `Hepatitis A` |
| msg_006 | organism | `Influenza A virus` | `Influenza A` |
| msg_018 | organism | `Influenza A virus` | `Influenza A` |

## Notes

- Scoring rules are in the docstring of `src/evaluate.py`.
- The notifiable rule used for attributing errors: positive result whose organism names an entry in `data/notifiable_conditions.json` (word-boundary match).
- Every label's `is_notifiable` agrees with that rule.
