#!/usr/bin/env python3
"""Builds spam-numbers.txt from the FTC's public Do Not Call complaint files.

The FTC publishes one CSV per weekday with the phone numbers people reported for unwanted calls
(https://www.ftc.gov/policy-notices/open-government/data-sets/do-not-call-data, public domain).
This keeps numbers reported at least MIN_REPORTS times in the last DAYS days, so one mistaken or
spoofed report does not block a real person's phone. Output: one 10-digit US number per line, sorted.

Usage: build_spam_numbers.py OUT_FILE [DAYS_JSON] [DAYS] [MIN_REPORTS]
A number is kept when reported on 2+ different days or MIN_REPORTS+ times (default 5).
Env: FTC_API_KEY (free, api.data.gov), MAX_NEW_DAYS (days read per run; the API allows 1,000 requests an hour).
Exit code 0 also when some days are missing (weekends, holidays); 2 when no file could be read at all,
so the workflow keeps the last published list instead of replacing it with an empty one.
"""
import csv
import datetime as dt
import io
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

URL = "https://www.ftc.gov/sites/default/files/DNC_Complaint_Numbers_{day}.csv"
AGENT = "data-removal-catalog (+https://github.com/nnb101-code/data-removal-catalog)"


def normalize(raw: str) -> str | None:
    """A 10-digit US number, or None. Drops a leading country code 1."""
    # Only 0-9: str.isdigit() also accepts digits such as "²" or "٢", which the ASCII output can't hold.
    digits = "".join(ch for ch in raw if "0" <= ch <= "9")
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


API = "https://api.ftc.gov/v0/dnc-complaints"


class RateLimited(Exception):
    """The key's hourly limit is used up: stop this run, keep what was read."""


def fetch_api(day: dt.date, key: str) -> list[str] | None:
    """All reported numbers of one day from the FTC API (50 per page). None when the API can't be read."""
    out: list[str] = []
    # The API's pages overlap (its order is not stable), so each complaint is counted once, by its "seq" id.
    seen: set[str] = set()
    offset = 0
    while offset < 60000:
        query = urllib.parse.urlencode({
            "api_key": key,
            "created_date": f'"{day.isoformat()}"',
            "items_per_page": 50,
            "offset": offset,
        })
        req = urllib.request.Request(f"{API}?{query}", headers={"User-Agent": AGENT})
        for attempt in range(3):
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    page = json.loads(r.read().decode("utf-8"))
                break
            except urllib.error.HTTPError as e:
                if e.code == 429:
                    raise RateLimited() from e
                if attempt < 2 and e.code >= 500:
                    time.sleep(10)
                    continue
                # A day read only in part is not kept: it is read again whole on a later run.
                print(f"{day}: API error {e.code}")
                return None
            except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
                if attempt < 2:
                    time.sleep(10)
                    continue
                print(f"{day}: API not read ({e})")
                return None
        rows = page.get("data") or []
        for row in rows:
            attrs = row.get("attributes") or {}
            cid = str(attrs.get("seq") or row.get("id") or "")
            if cid and cid in seen:
                continue
            seen.add(cid)
            n = normalize(str(attrs.get("company-phone-number") or ""))
            if n:
                out.append(n)
        if len(rows) < 50:
            break
        offset += 50
    return out


def write_whole(path: str, content: str, encoding: str) -> None:
    tmp = path + ".tmp"
    with open(tmp, "w", encoding=encoding) as f:
        f.write(content)
    os.replace(tmp, path)


def main() -> int:
    out_file = sys.argv[1]
    days_file = sys.argv[2] if len(sys.argv) > 2 else "days.json"
    days = int(sys.argv[3]) if len(sys.argv) > 3 else 30
    min_reports = int(sys.argv[4]) if len(sys.argv) > 4 else 5
    max_new_days = int(os.environ.get("MAX_NEW_DAYS", "2"))
    key = os.environ.get("FTC_API_KEY", "").strip()
    # Numbers per day already read in earlier runs (kept as a release asset), so each run reads only new days.
    try:
        with open(days_file, encoding="utf-8") as f:
            known: dict[str, list[str]] = json.load(f)
    except (OSError, ValueError):
        known = {}
    today = dt.date.today()
    window = [today - dt.timedelta(days=back) for back in range(1, days + 1)]
    keep_days = {d.isoformat() for d in window}
    known = {d: v for d, v in known.items() if d in keep_days}
    fetched = 0
    for day in window:
        if day.isoformat() in known or fetched >= max_new_days:
            continue
        # The FTC's daily CSV files refuse data-center addresses (GitHub's servers get 403); its API works with
        # a free api.data.gov key, so that is used first when the repository has one.
        try:
            numbers = fetch_api(day, key) if key else None
        except RateLimited:
            print(f"{day}: hourly API limit reached; the next run continues")
            break
        if numbers is None:
            text = fetch(day)
            numbers = numbers_in(text) if text is not None else None
        # An empty day is usually one the FTC has not published yet (it lags a day or two): tried again next run.
        if not numbers:
            print(f"{day}: no data yet")
            continue
        known[day.isoformat()] = numbers
        fetched += 1
    if not known:
        print("No FTC data could be read; keeping the last published list.")
        return 2
    counts: dict[str, int] = {}
    days_seen: dict[str, int] = {}
    for numbers in known.values():
        for n in numbers:
            counts[n] = counts.get(n, 0) + 1
        for n in set(numbers):
            days_seen[n] = days_seen.get(n, 0) + 1
    # Spam numbers are reported again and again. A real person's number that a robocaller faked once gets a few
    # reports on one day; so a number is kept when reported on 2+ different days, or [min_reports]+ times in all.
    keep = sorted(n for n, c in counts.items() if days_seen[n] >= 2 or c >= min_reports)
    # The list first, then the record of days read, each written whole and then swapped in: a failed
    # write never leaves a record that says a day was read when its numbers never reached the list.
    write_whole(out_file, "\n".join(keep) + "\n", "ascii")
    write_whole(days_file, json.dumps(known, separators=(",", ":")), "utf-8")
    print(f"{fetched} new days, {len(known)} days kept, {len(counts)} numbers, {len(keep)} kept")
    return 0


if __name__ == "__main__":
    sys.exit(main())
