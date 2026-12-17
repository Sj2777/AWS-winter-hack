# Sample Guest Data (Dev & Testing Only)

Generated deterministically by [tools/gen_sample_csv.py](../tools/gen_sample_csv.py) (`SEED = 20261217`). All names are fictional.

## Files

- `sample_guests_400.csv` — 120 families, 398 members (ages 4–87, 27 uncertain, 10 wheelchair users, including 8 families with Devanagari names).
- `sample_guests_edge_cases.csv` — valid CSV exercising UTF-8 BOM, CRLF (`\r\n`) line endings, mixed-case headers, quoted fields with commas, all boolean variants (`yes/no/true/false/y/n/1/0` and blank), blank `family`, and family names differing only in case or surrounding spaces.
- `sample_guests_errors.csv` — deliberate errors and warnings covering every rule in [contracts/csv-format.md](../contracts/csv-format.md).

## Expected issues in `sample_guests_errors.csv`

| Row | Kind | Reason |
|---:|---|---|
| 2 | valid | Baseline row (`Sharma`, `Ramesh Sharma`, `72`) |
| 3 | warning | Duplicate name + age within `Sharma` family |
| 4 | error | Missing `name` |
| 5 | error | Non-integer `age` (`thirty`) |
| 6 | error | Out-of-range `age` (`-1`, must be 0–120) |
| 7 | error | Out-of-range `age` (`121`, must be 0–120) |
| 8 | error | Unknown boolean value for `uncertain` (`maybe`) |
| 9 | error | Unknown boolean value for `wheelchair` (`sometimes`) |
| 10 | error | Member `name` exceeds 80 characters (81) |
| 11 | error | `family` name exceeds 80 characters (81) |
| 42 | error | `Bhatia` family exceeds 30 members per family (31st member) |
