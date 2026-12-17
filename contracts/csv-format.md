# CSV import format

Header required, case-insensitive, UTF-8 (BOM tolerated): `family,name,age,uncertain,wheelchair`.

- `uncertain`, `wheelchair`: `yes/no/true/false/y/n/1/0`, blank = no. `wheelchair` column optional.
- Rows with the same `family` (trimmed, case-insensitive) form one family. Blank `family` → a single-person family named after the member.
- Errors (row number + reason): missing name, non-integer or out-of-range age, unknown boolean value, exceeding limits. Warnings: duplicate name + age within a family.
- The server only parses; the client merges (**Append**/**Replace**) into its local state and saves with `PUT /guests`.

## Limits

- CSV content: at most 1 MB.
- Members per event: 1,000.
- Members per family: 30.
- Names: at most 80 characters.
- Age: 0–120.

## Worked example

This CSV corresponds to `contracts/examples/import-preview.json`:

```csv
family,name,age,uncertain,wheelchair
Sharma,Ramesh Sharma,72,yes,no
Sharma,Anita Sharma,45,no,no
Sharma,Ramesh Sharma,72,yes,no
Verma,Deepak Verma,38,no,no
Verma,,40,no,no
```

The parser produces two families:

- `Sharma` with Ramesh, Anita and a duplicate Ramesh row.
- `Verma` with Deepak.

It also produces:

- one warning for row 4: duplicate name + age within the `Sharma` family;
- one error for row 6: missing name.

The preview is not saved. The frontend decides whether to append or replace the parsed families in its local draft and then saves with `PUT /guests`.
