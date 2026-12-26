"""Paired evaluation. In CSV output, blank means unknown or not issued."""
from math import fsum, sqrt
from statistics import median

from bike_data import START, LAGS, days


def error_metrics(truth, predictions):
    errors = [p-y for y, p in zip(truth, predictions, strict=True)]
    n = len(errors)
    if n == 0:
        raise ValueError("Cannot evaluate an empty sample")
    return {"n": n, "mae": fsum(map(abs, errors))/n,
            "rmse": sqrt(fsum(e*e for e in errors)/n)}


def training_medians(ds, window, stop):
    values = {i: [] for i in range(7)}
    for d in days(START, stop):
        y = ds.total(d, window)
        if y is not None:
            values[d.weekday()].append(y)
    return {k: median(v) for k, v in values.items()}


def policies(selected, weekly, fallback):
    common_rule = ("week", weekly) if weekly is not None else ("median", fallback)
    rule = ("model", selected) if selected is not None else common_rule
    return {"policy_source": rule[0], "policy": rule[1],
            "naive_source": common_rule[0], "naive": common_rule[1]}


def connect(predictions, labels):
    keys = [(row["window"], row["date"]) for row in predictions]
    if len(set(keys)) != len(keys) or set(keys) != set(labels):
        raise ValueError("Duplicate or unmatched forecast/target keys")
    paired = []
    for k, p in zip(keys, predictions, strict=True):
        y, working = labels[k]
        ready = all(p[f"lag_{lag}"] is not None for lag in LAGS)
        if any((p[name] is not None) != ready for name in ("ridge", "forest")):
            raise ValueError(f"Unexpected forecast availability for {k}")
        paired.append({**p, "target": y, "workingday": working,
                       "common": int(ready and y is not None)})
    return paired


def evaluate(rows, window, selected):
    rows = [r for r in rows if r["window"] == window]
    valid = [r for r in rows if r["target"] is not None]
    shared = [r for r in valid if r["common"]]
    metrics = []

    def add(group, data, names, reference):
        if not data:
            return
        y = [r["target"] for r in data]
        ref = error_metrics(y, [r[reference] for r in data])["mae"]
        for model in names:
            s = error_metrics(y, [r[model] for r in data])
            metrics.append({"window": window, "scope": group, "method": model,
                            "validation_winner": selected, **s, "reference": reference,
                            "delta_mae": s["mae"]-ref})

    methods = ["week", "ridge", "forest"]
    add("common", shared, methods, "week")
    for month in sorted({r["date"].month for r in shared}):
        add(f"month_{month}", [r for r in shared if r["date"].month == month],
            methods, "week")
    for flag in (0, 1):
        add(f"workingday_{flag}", [r for r in shared if r["workingday"] == flag],
            methods, "week")
    add("all_observed", valid, ["naive", "policy"], "naive")
    return metrics
