"""Synthetic data only. Run 'python -m unittest -v' before touching the holdout."""
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch
from zipfile import BadZipFile, ZipFile

from bike_data import (DAY, LAGS, WINDOWS, BikeWindowDataset, feature_row,
                       get_archive, issue_time, rows_between)
from metrics import connect, error_metrics, policies, training_medians
from run import CANDIDATES, choose, fit_model, forecast, predict, split_by_date


def fake(d, h, n):
    return dict(dteday=d.isoformat(), hr=str(h), cnt=str(n), workingday="1",
                casual="0", registered=str(n))


def history(d, missing=None):
    ds = BikeWindowDataset()
    for k in reversed(range(1, 30)):
        for h in WINDOWS["AM"] + WINDOWS["PM"]:
            if missing != (k, h):
                ds.add(fake(d-k*DAY, h, k))
    return ds


class TestTime(unittest.TestCase):
    d = date(2012, 10, 1)

    def test_cross_quarter_and_future(self):
        ds = history(self.d)
        expected = {k: k*3 for k in LAGS}
        self.assertEqual(ds.make_lags(issue_time(self.d), self.d, "AM"), expected)
        for h in WINDOWS["AM"]:
            ds.add(fake(self.d, h, 999))
        x = ds.make_lags(issue_time(self.d), self.d, "AM")
        self.assertEqual(x, expected)
        self.assertEqual(feature_row(self.d, x), [0, 10, 3, 21, 42, 63, 84])

    def test_availability_cutoff(self):
        ds = history(self.d)
        late = issue_time(self.d)-timedelta(minutes=30)
        self.assertEqual(ds.make_lags(late, self.d, "PM")[1], 3)
        with self.assertRaisesRegex(ValueError, "not available"):
            ds.make_lags(late-timedelta(seconds=1), self.d, "PM")

    def test_missing_hour_not_zero(self):
        ds = history(self.d, (7, 8))
        lags = ds.make_lags(issue_time(self.d), self.d, "AM")
        self.assertIsNone(lags[7])
        self.assertIsNone(feature_row(self.d, lags))
        self.assertEqual(ds.total(self.d-7*DAY, "PM"), 21)
        for h in WINDOWS["AM"]:
            ds.add(fake(self.d, h, 0))
        self.assertEqual(ds.total(self.d, "AM"), 0)

    def test_reject_bad_data(self):
        ds = BikeWindowDataset()
        ds.add(fake(self.d, 16, 7))
        for bad in [fake(self.d, 16, 7), fake(self.d, 18, -1),
                    fake(self.d, 24, 0), dict(fake(self.d, 17, 2), casual="10")]:
            with self.assertRaisesRegex(ValueError, "2012-10-01"):
                ds.add(bad)

    def test_dev_does_not_parse_test(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)/"test.zip"
            with ZipFile(p, "w") as z:
                z.writestr("hour.csv", "id,dteday,hr,cnt,workingday,casual,registered\n"
                           "1,2012-09-30,8,4,0,2,2\n2,2012-10-01,FORBIDDEN\n")
            rows = list(rows_between(p.read_bytes(), self.d-DAY, self.d))
            self.assertEqual([r["cnt"] for r in rows], ["4"])
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                get_archive(p)
            p.write_bytes(b"broken")
            with self.assertRaises(BadZipFile):
                get_archive(p)
        with patch("bike_data.urlopen", side_effect=TimeoutError):
            with self.assertRaises(ConnectionError):
                get_archive()


class TestModels(unittest.TestCase):
    def test_transform_fit_only_on_past(self):
        d = date(2012, 4, 1)
        rows = [(d-DAY*2, [4, 3]+[1]*5, 1), (d-DAY, [5, 3]+[3]*5, 3),
                (d, [6, 4]+[10000]*5, 999), (d+DAY, [0, 4]+[100]*5, 999)]
        train, val = split_by_date(rows, d, d+DAY)
        self.assertEqual([r[0] for r in val], [d])
        self.assertEqual(len(train), 2)
        pipe = fit_model("ridge_1", train)
        self.assertGreaterEqual(predict(pipe, [val[0][1]])[0], 0)
        transform = pipe[0].named_transformers_
        self.assertEqual(transform["calendar"].categories_[1].tolist(), [3])
        self.assertEqual(transform["lag"].mean_.tolist(), [2]*5)

    def test_ties(self):
        selection = choose({k: 1 for k in CANDIDATES})
        self.assertEqual(selection["winner"], "ridge")
        self.assertEqual(selection["candidates"], {"ridge": "ridge_1", "forest": "forest_1"})

    def test_fallback_order_and_past_median(self):
        d = date(2011, 2, 1)
        ds = history(d, (7, 8))
        for h in WINDOWS["AM"]:
            ds.add(fake(d, h, 999))
        med = training_medians(ds, "AM", d)
        self.assertEqual(med[d.weekday()], 63)
        row = forecast(ds, d, "AM", {"ridge": None, "forest": None}, "ridge", med)
        self.assertEqual((row["policy_source"], row["policy"]), ("median", 63))
        self.assertEqual(policies(None, 20, 77)["policy"], 20)
        self.assertEqual(policies(0, 20, 77)["policy"], 0)

    def test_pairing_and_metrics(self):
        rows = [dict(window="AM", date=d, ridge=1, forest=2,
                     **{f"lag_{k}": 3 for k in LAGS}) for d in [1, 2]]
        labels = {("AM", 2): (30, 0), ("AM", 1): (None, 0)}
        self.assertEqual([r["common"] for r in connect(rows, labels)], [0, 1])
        with self.assertRaises(ValueError):
            connect(rows+rows, labels)
        with self.assertRaises(ValueError):
            connect(rows[:1], labels)
        result = error_metrics([11, 14], [8, 18])
        self.assertEqual(result["mae"], 3.5)
        self.assertAlmostEqual(result["rmse"], 12.5**0.5)


if __name__ == "__main__":
    unittest.main()
