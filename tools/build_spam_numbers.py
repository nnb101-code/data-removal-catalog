#!/usr/bin/env python3
"""Builds spam-numbers.txt from the FTC's public Do Not Call complaint files.

The FTC publishes one CSV per weekday with the phone numbers people reported for unwanted calls
(https://www.ftc.gov/policy-notices/open-government/data-sets/do-not-call-data, public domain).
This keeps numbers reported at least MIN_REPORTS times in the last DAYS days, so one mistaken or
spoofed report does not block a real person's phone. Output: one 10-digit US number per line, sorted.

Usage: build_spam_numbers.py OUT_FILE [DAYS] [MIN_REPORTS]
Exit code 0 also when some days are missing (weekends, holidays); 2 when no file could be read at all,
so the workflow keeps the last published list instead of replacing it with an empty one.
"""
import csv
import datetime as dt
import io
import sys
import time
import urllib.error
import urllib.request

URL = "https://www.ftc.gov/sites/default/files/DNC_Complaint_Numbers_{day}.csv"
AGENT = "data-removal-catalog (+https://github.com/nnb101-code/data-removal-catalog)"


def normalize(raw: str) -> str | None:
    """A 10-digit US number, or None. Drops a leading country code 1."""
    digits = "".join(ch for ch in raw if ch.isdigit())
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    if len(digits) != 10 or digits[0] in "01" or digits[3] in "01":
        return None
    return digits


def phone_column(header: list[str]) -> int:
    for i, name in enumerate(header):
        low = name.lower()
        if "phone" in low and "consumer" not in low:
            return i
    return 0


def numbers_in(text: str) -> list[str]:
    rows = csv.reader(io.StringIO(text))
    header = next(rows, None)
    if not header:
        return []
    col = phone_column(header)
    out = []
    for row in rows:
        if len(row) > col:
            n = normalize(row[col])
            if n:
                out.append(n)
    return out


def fetch(day: dt.date) -> str | None:
    req = urllib.request.Request(URL.format(day=day.isoformat()), headers={"User-Agent": AGENT})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            body = r.read().decode("utf-8", errors="replace")
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        print(f"{day}: not read ({e})")
        return None
    if "phone" not in body.lstrip().split("\n", 1)[0].lower():
        print(f"{day}: not a CSV (blocked or missing)")
        return None
    return body


def main() -> int:
    out_file = sys.argv[1]
    days = int(sys.argv[2]) if len(sys.argv) > 2 else 30
    min_reports = int(sys.argv[3]) if len(sys.argv) > 3 else 2
    counts: dict[str, int] = {}
    read = 0
    today = dt.date.today()
    for back in range(days):
        day = today - dt.timedelta(days=back)
        if day.weekday() >= 5:
            continue
        text = fetch(day)
        if text is None:
            continue
        read += 1
        for n in numbers_in(text):
            counts[n] = counts.get(n, 0) + 1
        time.sleep(1)
    if read == 0:
        print("No FTC file could be read; keeping the last published list.")
        return 2
    keep = sorted(n for n, c in counts.items() if c >= min_reports)
    with open(out_file, "w", encoding="ascii") as f:
        f.write("\n".join(keep) + "\n")
    print(f"{read} files, {len(counts)} numbers, {len(keep)} reported {min_reports}+ times")
    return 0


if __name__ == "__main__":
    sys.exit(main())
