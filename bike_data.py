"""Time-keyed UCI Bike Sharing data. All clock times are local, at hour start."""
from __future__ import annotations

import csv
import hashlib
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from io import BytesIO, TextIOWrapper
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen
from zipfile import BadZipFile, ZipFile, is_zipfile

URL = "https://archive.ics.uci.edu/static/public/275/bike+sharing+dataset.zip"
DIGEST = "b70182d0d0508e9abbb79306ce5c0cec34869000f8220175ac83d11dbe845401"
DAY = timedelta(days=1)
START = date(2011, 1, 1)
TEST = date(2012, 10, 1)
STOP = date(2013, 1, 1)
WINDOWS = {"AM": (7, 8, 9), "PM": (16, 17, 18)}
LAGS = (1, 7, 14, 21, 28)
REQUIRED = {"dteday", "hr", "cnt", "workingday", "casual", "registered"}


def get_archive(path: Path | None = None) -> bytes:
    if path:
        data = path.read_bytes()
    else:
        try:
            with urlopen(URL, timeout=45) as response:
                data = response.read()
        except (TimeoutError, URLError) as exc:
            raise ConnectionError(f"Cannot fetch UCI archive. Retry or use --archive. {exc}") from exc
    if not is_zipfile(BytesIO(data)):
        raise BadZipFile("UCI download is not a ZIP file")
    if hashlib.sha256(data).hexdigest() != DIGEST:
        raise ValueError("Unexpected SHA-256. Review the source revision before proceeding.")
    return data


def rows_between(data: bytes, start: date, stop: date):
    """In development, exclude Q4 rows by date before extracting any numeric fields."""
    first, last = start.isoformat(), stop.isoformat()
    with ZipFile(BytesIO(data)) as z, z.open("hour.csv") as raw:
        with TextIOWrapper(raw, encoding="utf-8-sig", newline="") as f:
            names = next(csv.reader(f))
            if not REQUIRED <= set(names) or names[1] != "dteday":
                raise ValueError(f"Unexpected header: {names}")
            for line in f:
                day = line.split(",", 2)[1]
                if day >= last:
                    break  # The hash-pinned source is sorted by date.
                if day >= first:
                    yield dict(zip(names, next(csv.reader([line])), strict=True))


def days(start, stop):
    for i in range((stop - start).days):
        yield start + DAY * i


def issue_time(target):
    return datetime.combine(target - DAY, time(20))


class BikeWindowDataset:
    def __init__(self):
        self.counts = defaultdict(dict)
        self.working = {}

    def add(self, row):
        d = date.fromisoformat(row["dteday"])
        for field in ("hr", "cnt", "casual", "registered", "workingday"):
            if not str(row[field]).isdecimal():
                raise ValueError(f"{d}: invalid {field}={row[field]}")
        h, n, casual, registered, wd = (
            int(row[key]) for key in ("hr", "cnt", "casual", "registered", "workingday")
        )
        if h >= 24 or h in self.counts[d]:
            raise ValueError(f"{d}: invalid or duplicated hr={h}")
        if n != casual + registered:
            raise ValueError(f"{d} hr={h}: cnt != casual + registered")
        if wd not in (0, 1) or self.working.get(d, wd) != wd:
            raise ValueError(f"{d} hr={h}: invalid workingday")
        self.counts[d][h] = n
        self.working[d] = wd

    def total(self, d, window):
        record = self.counts.get(d, {})
        if all(h in record for h in WINDOWS[window]):
            return sum(record[h] for h in WINDOWS[window])
        return None

    def make_lags(self, as_of, target, window):
        """Query exact historical keys. A missing hour invalidates just its window."""
        lags = {}
        for k in LAGS:
            source_day = target - k * DAY
            arrival = datetime.combine(source_day, time(max(WINDOWS[window])+1, 30))
            if arrival > as_of:
                raise ValueError(f"{window} {source_day} not available at {as_of}")
            lags[k] = self.total(source_day, window)
        return lags

    def add_interval(self, data, start, stop):
        previous = start
        for row in rows_between(data, start, stop):
            d = date.fromisoformat(row["dteday"])
            if d < previous:
                raise ValueError(f"Source out of order at {d}")
            self.add(row)
            previous = d


def feature_row(d, lags):
    """The entire model input. No target-day table field or observation index."""
    if any(lags[k] is None for k in LAGS):
        return None
    return [d.weekday(), d.month, *(lags[k] for k in LAGS)]


def training_sample(ds, window, stop):
    records = []
    for d in days(START, stop):
        y = ds.total(d, window)
        x = feature_row(d, ds.make_lags(issue_time(d), d, window))
        if x is not None and y is not None:
            records.append((d, x, y))
    return records
