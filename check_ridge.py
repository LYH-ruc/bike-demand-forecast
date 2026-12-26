"""Independent ridge check without BLAS matrix products or sklearn model APIs.

Reconstruct the closed-form solution for the fixed design. All training matrices
stop before 2012 Q4. The optional replay reads issued feature columns only.
"""
import argparse
import csv
import json
from datetime import date
from pathlib import Path

import numpy as np

from bike_data import (START, TEST, LAGS, BikeWindowDataset, get_archive,
                       training_sample)


def closed_form(training, query, alpha):
    # Every training fold spans a full calendar year, hence all 7 + 12 categories.
    x = np.asarray([row[1] for row in training], dtype=float)
    y = np.asarray([row[2] for row in training], dtype=float)
    avg, sd = x[:, 2:].mean(axis=0), x[:, 2:].std(axis=0)

    def encode(a):
        return np.column_stack([a[:, 0, None] == np.arange(7),
                                a[:, 1, None] == np.arange(1, 13), (a[:, 2:]-avg)/sd])

    train = encode(x)
    center = train.mean(axis=0)
    z = train-center
    gram = np.einsum("ij,ik->jk", z, z, optimize=False)
    rhs = np.einsum("ij,i->j", z, y-y.mean(), optimize=False)
    coef = np.linalg.solve(gram + alpha*np.eye(gram.shape[0]), rhs)
    predictions = np.einsum("ij,j->i", encode(np.asarray(query))-center, coef, optimize=False)
    return np.maximum(0, y.mean()+predictions)


def check(folder, archive):
    config = json.loads((folder/"frozen.json").read_text())
    ds = BikeWindowDataset()
    ds.add_interval(get_archive(archive), START, TEST)
    with (folder/"validation.csv").open() as f:
        val = list(csv.DictReader(f))
    issued = []
    if (folder/"holdout.json").exists():
        with (folder/"issued.csv").open() as f:
            issued = list(csv.DictReader(f))

    differences = {"validation": [], "issued": []}
    for w in ("AM", "PM"):
        sample = training_sample(ds, w, TEST)
        for q in range(1, 4):
            lo = date(2012, 3*q-2, 1)
            hi = date(2012, 3*q+1, 1)
            train = [r for r in sample if r[0] < lo]
            queries = [r[1] for r in sample if lo <= r[0] < hi]
            records = [r for r in val if r["window"] == w and int(r["fold"]) == q]
            for name, pars in config["grid"].items():
                if name.startswith("ridge"):
                    expected = closed_form(train, queries, pars["alpha"])
                    observed = [float(r[name]) for r in records]
                    differences["validation"].extend(abs(expected-observed))
        if issued:
            name = config["selection"][w]["candidates"]["ridge"]
            rows = [r for r in issued if r["window"] == w and r["ridge"]]
            inputs = []
            for r in rows:
                target = date.fromisoformat(r["date"])
                inputs.append([target.weekday(), target.month, *(int(r[f"lag_{k}"]) for k in LAGS)])
            expected = closed_form(sample, inputs, config["grid"][name]["alpha"])
            differences["issued"].extend(abs(expected-[float(r["ridge"]) for r in rows]))

    for name, values in differences.items():
        if not values and name == "issued" and not issued:
            continue
        if len(values) != {"validation": 3288, "issued": 169}[name]:
            raise ValueError("Unexpected prediction count")
        if not np.isfinite(values).all() or max(values) >= 1e-7:
            raise ValueError("Ridge cross-check failed")
        print(f"{name} n={len(values)} max_absolute_difference={max(values):.6g}")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("out", type=Path)
    cli.add_argument("--archive", type=Path)
    args = cli.parse_args()
    check(args.out, args.archive)
