"""Store a validated shift and look up the census at a UTC instant."""

import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from wardflow import analyze, timestamp


def import_shift(db, dataset):
    report = analyze(dataset)
    start = report["window"]["start"]
    end = report["window"]["end"]
    with db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS census (
                ward TEXT, shift_start TEXT, shift_end TEXT,
                start TEXT, end TEXT, beds INTEGER, occupied INTEGER,
                PRIMARY KEY (ward, start)
            )
        """)
        # Acquire the write lock before checking for overlapping published shifts.
        db.execute("DELETE FROM census WHERE shift_start = ? AND shift_end = ?", (start, end))
        for ward in report["wards"]:
            overlap = db.execute("""
                SELECT 1 FROM census WHERE ward = ? AND start < ? AND end > ? LIMIT 1
            """, (ward["ward"], end, start)).fetchone()
            if overlap:
                raise ValueError(f"overlapping published shift for {ward['ward']}")
            db.executemany("INSERT INTO census VALUES (?, ?, ?, ?, ?, ?, ?)", (
                (ward["ward"], start, end, row["start"], row["end"],
                 ward["staffed_beds"], row["census"]) for row in ward["intervals"]
            ))


def lookup(db, ward, instant):
    at = timestamp(instant).isoformat()
    row = db.execute("""
        SELECT start, end, beds, occupied FROM census
        WHERE ward = ? AND start <= ? ORDER BY start DESC LIMIT 1
    """, (ward, at)).fetchone()
    if row is None or at >= row[1]:
        return None
    return dict(zip(("start", "end", "beds", "occupied"), row))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("import").add_argument("dataset", type=Path)
    query = sub.add_parser("lookup")
    query.add_argument("ward")
    query.add_argument("instant")
    args = parser.parse_args()
    try:
        with closing(sqlite3.connect(args.database)) as db:
            if args.command == "import":
                import_shift(db, json.loads(args.dataset.read_text(encoding="utf-8")))
            else:
                print(json.dumps(lookup(db, args.ward, args.instant)))
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error) as error:
        parser.exit(2, f"census_store: {error}\n")


if __name__ == "__main__":
    main()
