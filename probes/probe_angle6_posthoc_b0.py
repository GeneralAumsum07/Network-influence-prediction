"""
probes/probe_angle6_posthoc_b0.py
=================================
POST-HOC check on Angle 6's P5, declared in the 2026-11-23 18:20 addendum of
`docs/prereg/prereg_angle5_6.md`. Changes no registered verdict.

WHY
---
P5 asked whether a forest fitted directly on Delta = pct_b - pct_s beats the
composed Delta~ = pct(b_hat) - pct(s_hat). On graphs where half the nodes have
b = 0, those nodes share ONE tied pct_b. The true Delta keeps the tie; Delta~
cannot, because b_hat is continuous and its ranks break the tie arbitrarily.
That alone would favour the direct fit. Scoring both on b > 0 nodes only
removes the mass tie and leaves the question P5 was meant to ask.

The fits are the registered ones (r = 3, seeds 0-4, make_rf, 5-fold, full
tier, ALL nodes - training is unchanged); only the scoring rows differ. The
derived targets are read from the registered run's `targets_<tag>.csv`, so
both scorings use identical values.
"""
import _bootstrap  # noqa: F401 - repo root and script folders onto sys.path
import os
import sys

import numpy as np
import pandas as pd
from scipy.stats import kendalltau, rankdata

from influence.estimators import make_rf
from influence.experiment import out_of_fold_predictions
from influence.targets import assert_no_leakage

TAGS = ("ca-GrQc", "ca-HepTh", "email-Eu-core", "facebook_combined", "p2p-Gnutella08")
SRC = os.path.join("results", "angle5_6")
OUT = os.path.join("results", "angle5_6_posthoc_b0")
R = 3


def pct(x):
    return rankdata(x, method="average") / len(x)


def main() -> int:
    os.makedirs(OUT, exist_ok=True)
    rows = []
    for tag in TAGS:
        reg = pd.read_csv(f"data/cache/cache_registry_{tag}.csv")
        X = pd.read_csv(f"data/cache/cache_features_{tag}.csv")
        T = pd.read_csv(os.path.join(SRC, f"targets_{tag}.csv"))
        sel = reg[(reg["hop"] <= R) & (reg["tier"].isin(("node", "edge", "subgraph")))]
        cols = [c for c in sel["feature"] if c in X.columns]
        assert_no_leakage(cols)
        Xr = X[cols].to_numpy()
        pos = T["b"].to_numpy() > 0
        delta = T["delta"].to_numpy()
        for seed in range(5):
            p = {t: out_of_fold_predictions(Xr, T[t].to_numpy(), seed=seed, estimator=make_rf)
                 for t in ("delta", "pct_b", "pct_s")}
            composed = pct(p["pct_b"]) - pct(p["pct_s"])
            rec = {"tag": tag, "seed": seed, "n_pos": int(pos.sum())}
            for scope, m in (("all", np.ones(len(pos), bool)), ("b_pos", pos)):
                rec[f"direct_{scope}"] = kendalltau(delta[m], p["delta"][m]).statistic
                rec[f"composed_{scope}"] = kendalltau(delta[m], composed[m]).statistic
            rows.append(rec)
            print(f"  {tag} seed={seed} all: {rec['direct_all']:.4f} vs {rec['composed_all']:.4f}"
                  f"   b>0: {rec['direct_b_pos']:.4f} vs {rec['composed_b_pos']:.4f}", flush=True)
    df = pd.DataFrame(rows)
    df.to_csv(os.path.join(OUT, "cells.csv"), index=False)
    print("\nr=3, mean over seeds 0-4; margin = direct - composed (sd of the paired difference)")
    for tag, g in df.groupby("tag", sort=False):
        for scope in ("all", "b_pos"):
            d = g[f"direct_{scope}"] - g[f"composed_{scope}"]
            print(f"  {tag:18s} {scope:6s} direct {g[f'direct_{scope}'].mean():.4f}  "
                  f"composed {g[f'composed_{scope}'].mean():.4f}  margin {d.mean():+.4f} ({d.std(ddof=1):.4f})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
