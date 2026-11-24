"""
probes/probe_angle5_6.py
========================
Fits for the pre-registered Angle 5 (locality gap) and Angle 6 (archetype map)
analyses. Registration: `docs/prereg/prereg_angle5_6.md`; scoring:
`analysis/analyse_angle5_6.py`. Outputs go to `results/angle5_6/` only.

WHAT IT DOES, PER NETWORK
-------------------------
1. Rebuilds the graph from `data/<tag>.txt` and computes b(v), b_1, b_2, b_3
   with `influence.locality_gap.ball_betweenness`. b(v) must reproduce the
   cached betweenness column to 1e-9 relative - this is the gate that the
   rebuilt node order is the cache's node order. Writes the derived targets to
   `targets_<tag>.csv` so the scorer and any later reader use the same values.
2. Angle 5: for r = 1, 2, 3 and arms full / leak / size, fits g_r on the
   b > 0 rows with 5-fold out-of-fold predictions.
3. Angle 6: for r = 0..3, fits Delta, pct_b and pct_s with the full columns,
   and forms the composed Delta~ from the two component predictions of the
   SAME seed and radius - which is why the three fits share one loop body.

PROVENANCE (the PR #1 review's findings 1, 2 and 6, applied here)
-----------------------------------------------------------------
- The prereg's SHA-256 must be passed on the command line and must match the
  file, so the run cannot start against an edited registration.
- `run_meta.json` records the probe's own hash, the module hash, the prereg
  hash and every input hash, and a resume is refused if ANY of them differs -
  including the probe hash, which the transfer lane's guard ignored.
- Each (network, radius, seed) group's rows are written as one string with a
  flush and fsync; on resume a torn or partial group is detected by its row
  count and refitted, rather than read back as done.
"""
import _bootstrap  # noqa: F401 - repo root and script folders onto sys.path
import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone

import numpy as np
import pandas as pd
from scipy.stats import kendalltau, rankdata

from influence.estimators import make_rf
from influence.experiment import out_of_fold_predictions
from influence.locality_gap import ball_betweenness, locality_gap
from influence.preprocessing import file_sha256, load_edgelist
from influence.targets import assert_no_leakage

TAGS = ("ca-GrQc", "ca-HepTh", "email-Eu-core", "facebook_combined", "p2p-Gnutella08")
TIERS = ("node", "edge", "subgraph")
PREREG = "docs/prereg/prereg_angle5_6.md"
MODULE = "influence/locality_gap.py"
OUT_DIR = os.path.join("results", "angle5_6")
CELLS = os.path.join(OUT_DIR, "cells.csv")
META = os.path.join(OUT_DIR, "run_meta.json")
FIELDS = ["analysis", "tag", "target", "arm", "r", "seed", "n_rows", "tau", "seconds"]

# The leakiness columns named in the registration, with the hop each is
# registered at; the arm at radius r takes those with hop <= r.
LEAK = ("boundary_porosity", "edges_leaving_ego", "local_conductance_2",
        "growth_ratio_2", "growth_ratio_3")
A5_RADII = (1, 2, 3)
A6_RADII = (0, 1, 2, 3)
# Rows per (tag, r, seed) group, used to tell a finished group from a torn one.
A5_ROWS = 3           # full, leak, size
A6_ROWS = 4           # delta direct, pct_b, pct_s, delta composed


def pct(x: np.ndarray) -> np.ndarray:
    """Within-network percentile rank, ties averaged - the prereg's pct_*."""
    return rankdata(x, method="average") / len(x)


def tau(y, p) -> float:
    return float(kendalltau(y, p).statistic)   # tau-b, the scipy default


def columns_at(reg: pd.DataFrame, X: pd.DataFrame, r: int) -> list[str]:
    sel = reg[(reg["hop"] <= r) & (reg["tier"].isin(TIERS))]
    return [c for c in sel["feature"] if c in X.columns]


def targets_for(tag: str) -> pd.DataFrame:
    """b, b_r, g_r, pct_b, pct_s, delta for one network, gated against the cache."""
    path = os.path.join(OUT_DIR, f"targets_{tag}.csv")
    Y = pd.read_csv(f"data/cache/cache_targets_{tag}.csv")
    net = load_edgelist(f"data/{tag}.txt", name=tag)
    t0 = time.time()
    res = ball_betweenness(net, radii=A5_RADII)
    cached = Y["betweenness"].to_numpy()
    rel = float(np.max(np.abs(res["b"] - cached)) / max(1.0, cached.max()))
    if len(cached) != net.n or rel > 1e-9:
        raise SystemExit(f"GATE FAILED on {tag}: recomputed b differs from the cache "
                         f"(max rel err {rel:.2e}); node order or graph build has drifted.")
    out = pd.DataFrame({"node": Y["node"], "b": res["b"]})
    for r in A5_RADII:
        out[f"b_{r}"] = res[r]
        out[f"g_{r}"] = locality_gap(res["b"], res[r])
    out["spread_mean"] = Y["spread_mean"]
    out["pct_b"] = pct(cached)
    out["pct_s"] = pct(Y["spread_mean"].to_numpy())
    out["delta"] = out["pct_b"] - out["pct_s"]
    out.to_csv(path, index=False)
    print(f"  {tag}: ball betweenness {time.time() - t0:.0f}s, gate max rel err {rel:.1e}",
          flush=True)
    return out


def bind_run(config: dict) -> None:
    inputs = {}
    for tag in TAGS:
        for kind in ("features", "targets", "registry"):
            p = f"data/cache/cache_{kind}_{tag}.csv"
            inputs[p] = file_sha256(p)
        inputs[f"data/{tag}.txt"] = file_sha256(f"data/{tag}.txt")
    current = {"config": config, "inputs": inputs,
               "probe_sha256": file_sha256(__file__),
               "module_sha256": file_sha256(MODULE),
               "prereg_sha256": file_sha256(PREREG)}
    if os.path.exists(META):
        with open(META, encoding="utf-8") as fh:
            recorded = json.load(fh)
        if {k: recorded.get(k) for k in current} != current:
            raise SystemExit(f"REFUSING: {META} records a different configuration, input, "
                             f"probe, module or prereg hash. Move {OUT_DIR} aside to start over.")
        return
    os.makedirs(OUT_DIR, exist_ok=True)
    current["created_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with open(META, "w", encoding="utf-8") as fh:
        json.dump(current, fh, indent=2)


def done_groups() -> set:
    """(analysis, tag, r, seed) groups whose every row is present and parsed."""
    if not os.path.exists(CELLS):
        return set()
    df = pd.read_csv(CELLS, on_bad_lines="skip")
    df = df.dropna(subset=["tau", "seconds"])
    need = {"A5": A5_ROWS, "A6": A6_ROWS}
    sizes = df.groupby(["analysis", "tag", "r", "seed"]).size()
    return {k for k, v in sizes.items() if v == need[k[0]]}


def write_group(rows: list[dict]) -> None:
    new = not os.path.exists(CELLS)
    text = "".join(",".join(str(row[f]) for f in FIELDS) + "\n" for row in rows)
    with open(CELLS, "a", encoding="utf-8", newline="\n") as fh:
        if new:
            fh.write(",".join(FIELDS) + "\n")
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())


def fit(X: np.ndarray, y: np.ndarray, seed: int) -> tuple[np.ndarray, float]:
    t0 = time.time()
    p = out_of_fold_predictions(X, y, n_splits=5, seed=seed, estimator=make_rf)
    return p, time.time() - t0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--prereg-sha", required=True,
                    help="SHA-256 of docs/prereg/prereg_angle5_6.md as recorded in the LOG")
    ap.add_argument("--seeds", type=int, nargs="+", default=[0, 1, 2, 3, 4])
    args = ap.parse_args()

    actual = file_sha256(PREREG)
    if actual != args.prereg_sha:
        raise SystemExit(f"REFUSING: {PREREG} hashes to {actual}, not the recorded "
                         f"{args.prereg_sha}. The registration has changed.")

    config = {"seeds": args.seeds, "a5_radii": list(A5_RADII), "a6_radii": list(A6_RADII),
              "leak": list(LEAK), "estimator": "make_rf", "n_splits": 5}
    bind_run(config)
    done = done_groups()
    t_start = time.time()

    for tag in TAGS:
        reg = pd.read_csv(f"data/cache/cache_registry_{tag}.csv")
        X = pd.read_csv(f"data/cache/cache_features_{tag}.csv")
        T = targets_for(tag)
        if not (X["node"].to_numpy() == T["node"].to_numpy()).all():
            raise SystemExit(f"{tag}: feature and target rows do not align")

        # ---- Angle 5: g_r on b > 0 rows --------------------------------------
        pos = T["b"].to_numpy() > 0
        for r in A5_RADII:
            full = columns_at(reg, X, r)
            assert_no_leakage(full)
            hop = dict(zip(reg["feature"], reg["hop"]))
            leak = [c for c in LEAK if c in X.columns and hop[c] <= r]
            arms = {"full": full, "leak": leak, "size": ["degree"]}
            y = T[f"g_{r}"].to_numpy()[pos]
            for seed in args.seeds:
                if ("A5", tag, r, seed) in done:
                    continue
                rows = []
                for arm, cols in arms.items():
                    p, sec = fit(X[cols].to_numpy()[pos], y, seed)
                    rows.append({"analysis": "A5", "tag": tag, "target": f"g_{r}",
                                 "arm": arm, "r": r, "seed": seed, "n_rows": int(pos.sum()),
                                 "tau": f"{tau(y, p):.10f}", "seconds": f"{sec:.1f}"})
                write_group(rows)
                print(f"  A5 {tag} r={r} seed={seed} " +
                      " ".join(f"{x['arm']}={float(x['tau']):.3f}" for x in rows) +
                      f"  [{(time.time() - t_start) / 60:.1f} min]", flush=True)

        # ---- Angle 6: Delta, its parts, and the composed Delta~ -------------
        for r in A6_RADII:
            cols = columns_at(reg, X, r)
            assert_no_leakage(cols)
            Xr = X[cols].to_numpy()
            for seed in args.seeds:
                if ("A6", tag, r, seed) in done:
                    continue
                rows, preds = [], {}
                for target in ("delta", "pct_b", "pct_s"):
                    y = T[target].to_numpy()
                    p, sec = fit(Xr, y, seed)
                    preds[target] = p
                    rows.append({"analysis": "A6", "tag": tag, "target": target,
                                 "arm": "direct", "r": r, "seed": seed, "n_rows": len(y),
                                 "tau": f"{tau(y, p):.10f}", "seconds": f"{sec:.1f}"})
                composed = pct(preds["pct_b"]) - pct(preds["pct_s"])
                rows.append({"analysis": "A6", "tag": tag, "target": "delta",
                             "arm": "composed", "r": r, "seed": seed, "n_rows": len(T),
                             "tau": f"{tau(T['delta'].to_numpy(), composed):.10f}",
                             "seconds": "0.0"})
                write_group(rows)
                print(f"  A6 {tag} r={r} seed={seed} " +
                      " ".join(f"{x['target']}/{x['arm']}={float(x['tau']):.3f}" for x in rows) +
                      f"  [{(time.time() - t_start) / 60:.1f} min]", flush=True)

    print(f"DONE in {(time.time() - t_start) / 60:.1f} min")
    return 0


if __name__ == "__main__":
    sys.exit(main())
