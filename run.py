"""Two independent commands: tune on development data, then evaluate once."""
import argparse
import csv
import hashlib
import json
import platform
from collections import Counter
from datetime import date, datetime
from pathlib import Path
from statistics import mean
from time import perf_counter

import numpy as np
import sklearn
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from bike_data import (DIGEST, LAGS, START, STOP, TEST, URL, WINDOWS, DAY,
                       BikeWindowDataset, days, feature_row, get_archive,
                       issue_time, training_sample)
from metrics import connect, error_metrics, evaluate, policies, training_medians

# Order embodies the exact-tie rule: stronger ridge penalty; shallower trees, bigger leaves.
GRID = {
    "ridge": [{"alpha": a} for a in (1000, 100, 10, 1, 0.1, 0.01)],
    "forest": [{"max_depth": depth, "min_samples_leaf": leaf,
                "n_estimators": 300, "random_state": 42, "n_jobs": 1}
               for depth in (3, 6, None) for leaf in (8, 2)],
}
CANDIDATES = {f"{model}_{i}": config for model, options in GRID.items()
              for i, config in enumerate(options, 1)}
TRAIN_COUNTS = {"AM": [330, 421, 512, 604], "PM": [327, 418, 509, 601]}
EVAL_COUNTS = {"AM": (82, 90, 81), "PM": (87, 91, 86)}


def clock():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def file_hash(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def write_json(path, obj):
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
                    encoding="utf-8")


def write_csv(path, records):
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(records[0]))
        w.writeheader()
        w.writerows(records)


def split_by_date(records, start, stop):
    train = [(d, x, y) for d, x, y in records if d < start]
    valid = [(d, x, y) for d, x, y in records if start <= d < stop]
    return train, valid


def fit_model(key, train):
    ridge = key.startswith("ridge_")
    transform = ColumnTransformer([
        ("calendar", OneHotEncoder(handle_unknown="ignore", sparse_output=False), [0, 1]),
        ("lag", StandardScaler() if ridge else "passthrough", list(range(2, 2+len(LAGS))))
    ])
    model = (Ridge if ridge else RandomForestRegressor)(**CANDIDATES[key])
    pipe = make_pipeline(transform, model)
    return pipe.fit([x for _, x, _ in train], [y for _, _, y in train])


def predict(pipe, features):
    values = pipe.predict(features)
    if not np.isfinite(values).all():
        raise ValueError("Missing or non-finite prediction")
    return np.maximum(values, 0).tolist()


def choose(scores):
    best = {m: min((k for k in CANDIDATES if k.startswith(m)), key=scores.get)
            for m in GRID}
    winner = min(GRID, key=lambda m: scores[best[m]])
    return {"candidates": best, "winner": winner, "pooled_mae": scores}


def tune(ds, out):
    results, validation, selection = [], [], {}
    for window in WINDOWS:
        records = training_sample(ds, window, TEST)
        window_rows = []
        for q, month in enumerate((1, 4, 7), 1):
            lo, hi = date(2012, month, 1), date(2012, month+3, 1)
            train, valid = split_by_date(records, lo, hi)
            if len(train) != TRAIN_COUNTS[window][q-1] or len(valid) != (hi-lo).days:
                raise ValueError("Unexpected fold dates")
            rows = [{"window": window, "fold": q, "date": d, "target": y,
                     "week": ds.total(d-7*DAY, window)} for d, _, y in valid]
            values = [r["target"] for r in rows]
            for key in ["week", *CANDIDATES]:
                if key != "week":
                    model = fit_model(key, train)
                    preds = predict(model, [x for _, x, _ in valid])
                    for r, pred in zip(rows, preds, strict=True):
                        r[key] = pred
                errors = error_metrics(values, [r[key] for r in rows])
                results.append({"window": window, "fold": q, "train_stop": lo-DAY,
                                "train_n": len(train), "valid_start": lo,
                                "valid_stop": hi-DAY, "candidate": key, **errors})
            window_rows.extend(rows)
        scores = {key: error_metrics([r["target"] for r in window_rows],
                                     [r[key] for r in window_rows])["mae"]
                  for key in ["week", *CANDIDATES]}
        selection[window] = choose(scores)
        validation.extend(window_rows)
    write_csv(out/"folds.csv", results)
    write_csv(out/"validation.csv", validation)
    return selection


def development_eda(ds, out):
    by_hour, gaps = [], []
    for d in days(START, TEST):
        for h in range(24):
            if h not in ds.counts.get(d, {}):
                gaps.append({"date": d, "hour": h})
    for working in (0, 1):
        for hour in range(24):
            counts = [hours[hour] for d, hours in ds.counts.items()
                      if ds.working[d] == working and hour in hours]
            by_hour.append({"workingday": working, "hour": hour,
                            "n": len(counts), "mean": mean(counts)})
    write_csv(out/"dev_hourly.csv", by_hour)
    write_csv(out/"dev_gaps.csv", gaps)


def source_hashes():
    folder = Path(__file__).parent
    return {p: file_hash(folder/p) for p in ("bike_data.py", "metrics.py", "run.py")}


def freeze(ds, out):
    if any((out/p).exists() for p in ("frozen.json", "issued.csv")):
        raise FileExistsError("Use an empty output directory. Never overwrite a frozen run.")
    start = perf_counter()
    development_eda(ds, out)
    chosen = tune(ds, out)
    info = {"frozen_at": clock(), "development_seconds": perf_counter()-start,
            "python": platform.python_version(), "sklearn": sklearn.__version__,
            "source": URL, "sha256": DIGEST, "code": source_hashes(),
            "evidence": {p: file_hash(out/p) for p in ("folds.csv", "validation.csv")},
            "features": ["weekday", "month"]+[f"lag_{k}" for k in LAGS],
            "local_hour_starts": WINDOWS, "issue": "D-1 20:00", "delay_minutes": 30,
            "start": START.isoformat(), "holdout_start": TEST.isoformat(),
            "holdout_stop_exclusive": STOP.isoformat(), "grid": CANDIDATES,
            "selection": chosen}
    write_json(out/"frozen.json", info)
    (out/"frozen.sha256").write_text(file_hash(out/"frozen.json")+"  frozen.json\n")
    print(json.dumps(chosen, indent=2))


def read_lock(out):
    path = out/"frozen.json"
    if file_hash(path) != (out/"frozen.sha256").read_text().split()[0]:
        raise ValueError("Frozen configuration changed")
    info = json.loads(path.read_text())
    if info["code"] != source_hashes() or info["grid"] != CANDIDATES:
        raise ValueError("Forecast or evaluation code changed after tuning")
    if any(file_hash(out/p) != h for p, h in info["evidence"].items()):
        raise ValueError("Development evidence changed after tuning")
    return info


def forecast(ds, d, window, models, winner, medians):
    as_of = issue_time(d)
    lags = ds.make_lags(as_of, d, window)
    x = feature_row(d, lags)
    predictions = {m: (predict(model, [x])[0] if x is not None else None)
                   for m, model in models.items()}
    return {"date": d, "window": window, "issued_local": as_of.isoformat(),
            **{f"date_{k}": d-k*DAY for k in LAGS},
            **{f"lag_{k}": v for k, v in lags.items()},
            "week": lags[7], **predictions, "winner": winner,
            **policies(predictions[winner], lags[7], medians[d.weekday()])}


def score_holdout(ds, data, out):
    lock = read_lock(out)
    if (out/"issued.csv").exists():
        raise FileExistsError("Holdout already issued. Use saved forecasts.")
    t0 = perf_counter()
    models, medians, details = {}, {}, {}
    for w in WINDOWS:
        training = training_sample(ds, w, TEST)
        if len(training) != TRAIN_COUNTS[w][-1]:
            raise ValueError("Unexpected final training sample")
        medians[w] = training_medians(ds, w, TEST)
        selected = lock["selection"][w]["candidates"]
        models[w] = {m: fit_model(key, training) for m, key in selected.items()}
        details[w] = {"train_n": len(training), "training_medians": medians[w]}
    fit_seconds = perf_counter()-t0
    if fit_seconds + lock["development_seconds"] >= 1800:
        raise ValueError("Refit budget exceeded")

    issued, labels = [], {}
    start = clock()
    with (out/"issued.csv").open("x", newline="", encoding="utf-8") as f:
        writer = None
        for d in days(TEST, STOP):
            if max(ds.counts) >= d:
                raise ValueError(f"{d}: future observations already present")
            for w in WINDOWS:
                winner = lock["selection"][w]["winner"]
                p = forecast(ds, d, w, models[w], winner, medians[w])
                if writer is None:
                    writer = csv.DictWriter(f, fieldnames=list(p))
                    writer.writeheader()
                writer.writerow(p)
                issued.append(p)
            f.flush()  # Persist both forecasts before unlocking the target day's outcomes.
            ds.add_interval(data, d, d+DAY)
            for w in WINDOWS:
                labels[(w, d)] = (ds.total(d, w), ds.working.get(d))

    paired = connect(issued, labels)
    metrics = []
    for w in WINDOWS:
        block = [r for r in paired if r["window"] == w]
        observed = [r for r in block if r["target"] is not None]
        counts = (sum(r["ridge"] is not None for r in block),
                  len(observed), sum(r["common"] for r in block))
        if counts != EVAL_COUNTS[w] or len(block) != (STOP-TEST).days:
            raise ValueError(f"Unexpected coverage {w}: {counts}")
        details[w].update(issued_model=counts[0], observed=counts[1], common=counts[2])
        for key in ("policy_source", "naive_source"):
            details[w][key] = {"issued": dict(Counter(r[key] for r in block)),
                               "scored": dict(Counter(r[key] for r in observed))}
        metrics.extend(evaluate(paired, w, lock["selection"][w]["winner"]))
    write_csv(out/"paired.csv", paired)
    write_csv(out/"metrics.csv", metrics)
    write_json(out/"holdout.json", {"issue_run_start": start, "finished": clock(),
               "fit_seconds": fit_seconds, "simulation_seconds": perf_counter()-t0,
               "coverage": details, "artifacts": {p: file_hash(out/p)
               for p in ("frozen.json", "issued.csv", "paired.csv", "metrics.csv")}})
    for r in metrics:
        if r["scope"] in ("common", "all_observed"):
            print(r)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("step", choices=["tune", "holdout"])
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--archive", type=Path, help="Optional local UCI ZIP")
    args = cli.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    data = get_archive(args.archive)
    ds = BikeWindowDataset()
    ds.add_interval(data, START, TEST)
    if args.step == "tune":
        freeze(ds, args.out)
    else:
        score_holdout(ds, data, args.out)


if __name__ == "__main__":
    main()
