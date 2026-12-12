"""Execute the five SQL reports in sql/reports.sql and print formatted outputs."""
import os
import re
import sqlite3
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()


def _sqlite_path() -> str:
    url = os.getenv("DATABASE_URL", "sqlite:///./seatdesk.db")
    if url.startswith("sqlite:///"):
        return url[len("sqlite:///"):]
    raise RuntimeError(f"scripts/run_reports.py expects a sqlite:/// DATABASE_URL, got {url}")


def parse_reports(sql_text: str) -> list[tuple[str, str]]:
    """Split sql/reports.sql into (label, sql) pairs using '-- R<n>:' headers."""
    chunks = re.split(r"(?m)^--\s*(R\d+:[^\n]*)\n", sql_text.strip())
    # chunks[0] is empty before first header; then (header, body) pairs
    reports = []
    for i in range(1, len(chunks), 2):
        label = chunks[i].strip()
        query = chunks[i + 1].strip().rstrip(";")
        reports.append((label, query))
    return reports


def execute_reports(db_path: str | None = None) -> list[tuple[str, list[str], list[tuple]]]:
    path = db_path or _sqlite_path()
    sql_path = Path(__file__).resolve().parent.parent / "sql" / "reports.sql"
    reports = parse_reports(sql_path.read_text(encoding="utf-8"))
    results = []
    conn = sqlite3.connect(path)
    try:
        cur = conn.cursor()
        for label, query in reports:
            cur.execute(query)
            cols = [d[0] for d in cur.description]
            rows = cur.fetchall()
            results.append((label, cols, rows))
    finally:
        conn.close()
    return results


def main():
    for label, cols, rows in execute_reports():
        print(f"=== {label} ===")
        print(" | ".join(cols))
        for row in rows:
            print(" | ".join(str(v) for v in row))
        print()


if __name__ == "__main__":
    main()
