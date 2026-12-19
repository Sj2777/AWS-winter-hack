# Guest CSV import format

The organizer imports a UTF-8 CSV with a header row. The required column is `Name` (also accepts `Full Name`). `Age` is recommended; a missing age defaults to 35 and appears as a warning. If `Age` is blank, `Age Group` is accepted as a fallback using the existing age-group map.

Recognized optional columns are `Family Side` (`bride` or `groom`), `VIP Tier` (0–5), and `Mobility Need` (`wheelchair`, `walker`, `limited_mobility`, `yes`, `none`, or `no`). Unknown columns are ignored so older extended sample files remain importable.

The preview endpoint does not write guest records. It returns valid rows, row errors, and warnings. The commit endpoint rejects invalid rows. If an event already has guests, the organizer must pass `replace=true` to replace them; repeated imports never silently append duplicates.

## Limits

- CSV content: at most 1 MB.
- Rows: at most 1,000.
- Names: 1–80 characters.
- Age: 0–120; missing age defaults to 35 with a warning.
- VIP tier: 0–5.

## Template

Download [guests-name-age.csv](examples/guests-name-age.csv) for the minimal supported format:

```csv
Name,Age
Asha Sharma,34
Ramesh Sharma,72
```
