"""
Turns a spreadsheet into library entries.

  python tools/import_csv.py my_cards.csv             writes library/entries/my_cards.json
  python tools/import_csv.py my_cards.csv --check     only checks the file

The first row names the columns. "name" and "brief" are needed; "format", "kind", "theme",
"camera" and "id" are optional. Every other column (cost, attack, rules, ...) is kept under
the entry's details.
"""
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from forge import library  # noqa: E402

FIELDS = ("id", "name", "format", "kind", "theme", "brief", "camera")


def convert(rows) -> list:
    """Checked entries from dict rows. Raises ValueError with the row number."""
    out, seen = [], set()
    for number, row in enumerate(rows, 2):      # row 1 holds the column names
        row = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items() if isinstance(v, str)}
        if not any(row.values()):
            continue
        entry = {k: row[k] for k in FIELDS if row.get(k)}
        details = {k: int(v) if v.isdecimal() else v for k, v in row.items() if k and k not in FIELDS and v}
        try:
            if not entry.get("brief"):
                raise ValueError("the brief is empty")
            entry["id"] = library.check_entry(entry)["id"]
            if entry["id"] in seen:
                raise ValueError(f"the id {entry['id']} is used twice")
        except ValueError as e:
            raise ValueError(f"Row {number}: {e}")
        seen.add(entry["id"])
        out.append({**entry, "details": details} if details else entry)
    return out


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) != 1:
        sys.exit(__doc__)
    source = Path(args[0])
    try:
        with open(source, encoding="utf-8-sig", newline="") as f:
            entries = convert(csv.DictReader(f))
    except (OSError, ValueError) as e:
        sys.exit(str(e))
    print(f"{len(entries)} entries are fine")
    if "--check" in sys.argv:
        return
    dest = library.LIBRARY / "entries" / f"{library.slug(source.stem) or 'imported'}.json"
    if dest.exists():
        sys.exit(f"{dest.name} already exists in library/entries. Rename your CSV or remove that file first.")
    library.write(dest, entries)
    print(f"Written to {dest.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
