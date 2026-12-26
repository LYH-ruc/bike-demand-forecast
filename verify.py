"""Read-only, standard-library audit of saved predictions, chronology and scores."""
import argparse
import csv
import hashlib
import json
from datetime import date, timedelta
from math import isclose
from pathlib import Path
from statistics import mean, median


def checksum(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def checked(condition, why):
    if not condition:
        raise ValueError(why)


def verify_package(root):
    """Check the distributed snapshot without reading external files."""
    records = (root/"SHA256SUMS").read_text(encoding="utf-8").splitlines()
    seen = set()
    for line in records:
        expected, name = line.split("  ", 1)
        path = (root/name).resolve()
        checked(not Path(name).is_absolute() and path.is_relative_to(root),
                "Expected a local package member")
        checked(name not in seen and path.is_file(), "Missing or duplicate file: "+name)
        checked(checksum(path) == expected, "Package file changed: "+name)
        seen.add(name)
    checked({"run.py", "results/frozen.json", "results/holdout.json", "build_report.py"} <= seen,
            "Incomplete manifest")
    print(f"Verified {len(seen)} packaged files.")


def as_csv(path):
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def verify(out):
    lock = json.loads((out/"frozen.json").read_text())
    final = json.loads((out/"holdout.json").read_text())
    checked(lock["frozen_at"] <= final["issue_run_start"], "Wrong run chronology")
    checked(checksum(out/"frozen.json") == (out/"frozen.sha256").read_text().split()[0],
            "Freeze digest")
    for p, h in {**lock["evidence"], **final["artifacts"]}.items():
        checked(checksum(out/p) == h, "Evidence changed: "+p)
    for p, h in lock["code"].items():
        checked(checksum(Path(__file__).parent/p) == h, "Code changed: "+p)

    valid, folds, paired, issued, metrics = [
        as_csv(out/(name+".csv")) for name in ("validation", "folds", "paired", "issued", "metrics")]
    checked(len(valid) == 548 and len(folds) == 78, "Validation count mismatch")
    checked(len(paired) == len(issued) == 184, "Expected 92 days and two windows")
    checked(len({(r["date"], r["window"]) for r in paired}) == 184, "Duplicate forecast")
    checked("target" not in issued[0] and "workingday" not in issued[0], "Issued data contains outcome")
    # Lengths were checked above. Keep this read-only path usable with Python 3.9.
    for a, b in zip(issued, paired):
        checked(all(b[k] == v for k, v in a.items()), "Forecast modified after issue")
    for w in ("AM", "PM"):
        chosen = lock["selection"][w]
        dev = [r for r in valid if r["window"] == w]
        history = {date.fromisoformat(r["date"]): float(r["target"]) for r in dev}
        checked(len(history) == 274 and max(history) < date(2012, 10, 1), "Validation overlaps test")
        for fold in (row for row in folds if row["window"] == w):
            xs = [r for r in dev if r["fold"] == fold["fold"]]
            checked(len(xs) == int(fold["n"]) and fold["train_stop"] < min(r["date"] for r in xs),
                    "Validation dates")
            errors = [float(r[fold["candidate"]])-float(r["target"]) for r in xs]
            checked(isclose(mean(map(abs, errors)), float(fold["mae"])), "Fold MAE")
            checked(isclose(mean(e*e for e in errors)**0.5, float(fold["rmse"])), "Fold RMSE")
        pooled = {k: mean(abs(float(r[k])-float(r["target"])) for r in dev) for k in lock["grid"]}
        best = min(pooled, key=pooled.get)
        checked(chosen["candidates"][chosen["winner"]] == best, "Wrong pooled winner")

        sample = [r for r in paired if r["window"] == w]
        for i, row in enumerate(sample):
            d = date.fromisoformat(row["date"])
            checked(d == date(2012, 10, 1)+timedelta(i), "Missing forecast date")
            checked(row["issued_local"] == (d-timedelta(1)).isoformat()+"T20:00:00", "Issue time")
            for k in (1, 7, 14, 21, 28):
                child = d-timedelta(k)
                y = history.get(child)
                checked(row[f"date_{k}"] == child.isoformat(), "Wrong lag day")
                checked(row[f"lag_{k}"] == ("" if y is None else str(int(y))), "Wrong history")
            if row["target"]:
                history[d] = float(row["target"])
            checked(row["week"] == row["lag_7"], "Weekly forecast")
            selected = row[chosen["winner"]]
            fallback = final["coverage"][w]["training_medians"][str(d.weekday())]
            novice = float(row["week"]) if row["week"] else fallback
            checked(float(row["naive"]) == novice, "Baseline fallback")
            checked(float(row["policy"]) == (float(selected) if selected else novice), "Fallback error")

        # Descriptive replay after model selection, with no refitting or reranking.
        common = [r for r in sample if r["common"] == "1"]
        week_errors = [abs(float(r["week"])-float(r["target"])) for r in common]
        model_errors = [abs(float(r[chosen["winner"]])-float(r["target"])) for r in common]
        better = sum(a>b for a,b in zip(week_errors, model_errors))
        print(f"{w}: model closer on {better}/{len(common)} dates, "
              f"MAE decrease {1-mean(model_errors)/mean(week_errors):.1%}, "
              f"median absolute errors {median(week_errors):.2f} vs {median(model_errors):.2f}")
        scores = [r for r in metrics if r["window"] == w]
        checked(len(scores) == 20, "Unexpected number of metric records")
        for entry in scores:
            scope = entry["scope"]
            xs = [r for r in sample if r["target"] and (scope == "all_observed" or r["common"] == "1")]
            if scope.startswith("month_"):
                xs = [r for r in xs if int(r["date"][5:7]) == int(scope.split("_")[1])]
            if scope.startswith("workingday_"):
                xs = [r for r in xs if r["workingday"] == scope[-1]]
            checked(len(xs) == int(entry["n"]), "Score denominator")
            errors = [float(r[entry["method"]])-float(r["target"]) for r in xs]
            mae = mean(map(abs, errors))
            base = mean(abs(float(r[entry["reference"]])-float(r["target"])) for r in xs)
            checked(isclose(mae, float(entry["mae"])), "Score MAE")
            checked(isclose(mean(e*e for e in errors)**0.5, float(entry["rmse"])), "Score RMSE")
            checked(isclose(mae-base, float(entry["delta_mae"]), abs_tol=1e-9), "Paired difference")
    print("Verified frozen hashes, 78 fold scores, all 184 forecasts, 920 lag keys and 40 score rows.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", nargs="?", type=Path,
                        help="Verify this run only. Omit to check the package and bundled results.")
    out = parser.parse_args().out
    if out is None:
        root = Path(__file__).resolve().parent
        verify_package(root)
        out = root/"results"
    verify(out)
