"""
analysis/analyse_angle5_6.py
============================
Scores `results/angle5_6/` against `docs/prereg/prereg_angle5_6.md` and writes
`results/RESULTS_angle5_6.txt` plus `results/angle5_6/verdict.json`.

Every threshold below is copied from the registration; nothing here is tuned
to the data. A network whose cell set is incomplete fails every prediction AND
every counter that needs it (registration, "Scoring rules"), so an incomplete
run can never produce a verdict in either direction by omission.
"""
import _bootstrap  # noqa: F401 - repo root and script folders onto sys.path
import json
import os
import sys

import numpy as np
import pandas as pd

TAGS = ("ca-GrQc", "ca-HepTh", "email-Eu-core", "facebook_combined", "p2p-Gnutella08")
DIR = os.path.join("results", "angle5_6")
OUT = os.path.join("results", "RESULTS_angle5_6.txt")
SEEDS = 5
EPS = 0.05

lines: list[str] = []


def say(s: str = "") -> None:
    print(s)
    lines.append(s)


def stats(df, **key) -> tuple[float, float, int]:
    sub = df
    for k, v in key.items():
        sub = sub[sub[k] == v]
    t = sub.sort_values("seed")["tau"].to_numpy()
    if len(t) != SEEDS:
        return np.nan, np.nan, len(t)
    return float(t.mean()), float(t.std(ddof=1)), len(t)


def paired(df, a: dict, b: dict) -> tuple[float, float]:
    """Mean and sd of the seed-paired difference a - b."""
    def series(key):
        sub = df
        for k, v in key.items():
            sub = sub[sub[k] == v]
        return sub.set_index("seed")["tau"].sort_index()
    d = (series(a) - series(b)).dropna()
    if len(d) != SEEDS:
        return np.nan, np.nan
    return float(d.mean()), float(d.std(ddof=1))


def verdict(n_pred: int, need_pred: int, n_counter: int, need_counter: int,
            exclusive: bool = False) -> str:
    p, c = n_pred >= need_pred, n_counter >= need_counter
    if exclusive:
        return "PREDICTION SUPPORTED" if p else "COUNTER SUPPORTED"
    if p and c:
        return "BOTH (contradictory)"
    if p:
        return "PREDICTION SUPPORTED"
    if c:
        return "COUNTER SUPPORTED"
    return "UNRESOLVED"


def main() -> int:
    cells = pd.read_csv(os.path.join(DIR, "cells.csv")).dropna(subset=["tau"])
    a5 = cells[cells["analysis"] == "A5"]
    a6 = cells[cells["analysis"] == "A6"]
    out: dict = {"networks": {}}

    say("=" * 78)
    say("Angle 5 (locality gap) and Angle 6 (archetype map) - scored against")
    say("docs/prereg/prereg_angle5_6.md. Kendall tau-b, mean (sd) over seeds 0-4.")
    say("=" * 78)

    # ---------------- descriptive: the targets --------------------------------
    say("\nTARGETS (descriptive). g_r on b > 0 nodes: median, share == 0, share > 0.9")
    for tag in TAGS:
        T = pd.read_csv(os.path.join(DIR, f"targets_{tag}.csv"))
        pos = T["b"] > 0
        parts = []
        for r in (1, 2, 3):
            g = T.loc[pos, f"g_{r}"]
            parts.append(f"g_{r} {g.median():.3f} / {(g == 0).mean():.2f} / {(g > 0.9).mean():.2f}")
        say(f"  {tag:18s} n_b>0={int(pos.sum()):5d}  " + "   ".join(parts))

    # ---------------- Angle 5 --------------------------------------------------
    say("\nANGLE 5 - g_r from the r-ball. Arms: full / leak / size")
    say(f"  {'network':18s} {'r':>2s} {'full':>16s} {'leak':>16s} {'size':>16s}")
    p1 = c1 = p2 = c2 = 0
    for tag in TAGS:
        rec = out["networks"].setdefault(tag, {})
        for r in (1, 2, 3):
            vals = {arm: stats(a5, tag=tag, r=r, arm=arm) for arm in ("full", "leak", "size")}
            say(f"  {tag:18s} {r:2d} " + " ".join(
                f"{m:8.4f} ({s:.4f})" for m, s, _ in vals.values()))
            rec[f"A5_r{r}"] = {k: {"mean": v[0], "sd": v[1], "n": v[2]} for k, v in vals.items()}
        full, fs, _ = stats(a5, tag=tag, r=2, arm="full")
        leak, ls, _ = stats(a5, tag=tag, r=2, arm="leak")
        size, ss, _ = stats(a5, tag=tag, r=2, arm="size")
        ok = not any(np.isnan(x) for x in (full, leak, size))
        if ok and full >= 0.50:
            p1 += 1
        if ok and full < 0.30:
            c1 += 1
        if ok and leak >= 0.9 * full and (leak - size) > 2 * max(ls, ss):
            p2 += 1
        if ok and size >= leak:
            c2 += 1
    v1 = verdict(p1, 4, c1, 3)
    v2 = verdict(p2, 3, c2, 3)
    say(f"\n  P1 full tau >= 0.50 at r=2 on >= 4/5: {p1}/5 | C1 < 0.30 on >= 3/5: {c1}/5 -> {v1}")
    say(f"  P2 leak >= 0.9 full AND leak - size > 2 sd on >= 3/5: {p2}/5 | "
        f"C2 size >= leak on >= 3/5: {c2}/5 -> {v2}")

    # ---------------- Angle 6 --------------------------------------------------
    say("\nANGLE 6 - Delta = pct_b - pct_s. Direct fits by r, and r*(eps=0.05)")
    say(f"  {'network':18s} {'target':10s} " + " ".join(f"{'r=' + str(r):>16s}" for r in range(4)) + "  r*")
    p3 = c3 = p4 = c4 = p5 = c5 = 0
    for tag in TAGS:
        rec = out["networks"].setdefault(tag, {})
        rstar = {}
        for target, arm in (("delta", "direct"), ("pct_b", "direct"), ("pct_s", "direct"),
                            ("delta", "composed")):
            ms = [stats(a6, tag=tag, r=r, target=target, arm=arm) for r in range(4)]
            means = np.array([m for m, _, _ in ms])
            rs = None
            if not np.isnan(means).any() and means.max() > 0:
                rs = int(np.argmax(means >= (1 - EPS) * means.max()))
            rstar[(target, arm)] = rs
            label = target if arm == "direct" else "delta~"
            say(f"  {tag:18s} {label:10s} " + " ".join(f"{m:8.4f} ({s:.4f})" for m, s, _ in ms)
                + f"  {rs}")
            rec[f"A6_{label}"] = {"curve": [m for m, _, _ in ms], "sd": [s for _, s, _ in ms],
                                  "rstar_0.05": rs}
        rd = rstar[("delta", "direct")]
        if rd is not None and rd >= 2:
            p3 += 1
        if rd is not None and rd <= 1:
            c3 += 1
        d3, _, _ = stats(a6, tag=tag, r=3, target="delta", arm="direct")
        b3, _, _ = stats(a6, tag=tag, r=3, target="pct_b", arm="direct")
        s3, _, _ = stats(a6, tag=tag, r=3, target="pct_s", arm="direct")
        ok = not any(np.isnan(x) for x in (d3, b3, s3))
        if ok and d3 < min(b3, s3) - 0.05:
            p4 += 1
        if ok and d3 >= min(b3, s3):
            c4 += 1
        dm, dsd = paired(a6, dict(tag=tag, r=3, target="delta", arm="direct"),
                         dict(tag=tag, r=3, target="delta", arm="composed"))
        rec["A6_direct_minus_composed_r3"] = {"mean": dm, "sd": dsd}
        if not np.isnan(dm) and dm > 0.02 and dm > 2 * dsd:
            p5 += 1
        if not np.isnan(dm) and dm <= 0:
            c5 += 1
        say(f"  {'':18s} r=3: min(parts) - delta = {min(b3, s3) - d3:+.4f};  "
            f"direct - composed = {dm:+.4f} (sd {dsd:.4f})")
    # P3/C3 are exclusive only when every network produced an r*; otherwise a
    # missing network fails both, and the plain rule applies.
    v3 = verdict(p3, 3, c3, 3, exclusive=(p3 + c3 == 5))
    v4 = verdict(p4, 4, c4, 3)
    v5 = verdict(p5, 3, c5, 3)
    say(f"\n  P3 r*(Delta) >= 2 on >= 3/5: {p3}/5 | C3 r* <= 1: {c3}/5 -> {v3}")
    say(f"  P4 tau(Delta) < min(parts) - 0.05 at r=3 on >= 4/5: {p4}/5 | "
        f"C4 tau(Delta) >= min on >= 3/5: {c4}/5 -> {v4}")
    say(f"  P5 direct - composed > 0.02 and > 2 sd at r=3 on >= 3/5: {p5}/5 | "
        f"C5 composed >= direct on >= 3/5: {c5}/5 -> {v5}")

    # ---------------- descriptive: archetype tails -----------------------------
    say("\nARCHETYPE TAILS (descriptive). Medians in the top 5% of Delta (bridges that")
    say("spread little), the bottom 5% (spreaders that broker little), and all nodes.")
    cols = ("degree", "clustering_coefficient", "boundary_porosity")
    for tag in TAGS:
        T = pd.read_csv(os.path.join(DIR, f"targets_{tag}.csv"))
        X = pd.read_csv(f"data/cache/cache_features_{tag}.csv", usecols=["node", *cols])
        D = T.merge(X, on="node")
        hi = D["delta"] >= D["delta"].quantile(0.95)
        lo = D["delta"] <= D["delta"].quantile(0.05)
        say(f"  {tag}")
        tails = {}
        for name, m in (("top 5%", hi), ("bottom 5%", lo), ("all", D["delta"].notna())):
            s = D[m]
            row = {c: float(s[c].median()) for c in cols}
            row["spread_mean"] = float(s["spread_mean"].median())
            row["share_b0"] = float((s["b"] == 0).mean())
            row["n"] = int(m.sum())
            tails[name] = row
            say(f"    {name:10s} n={row['n']:5d}  deg {row['degree']:7.1f}  "
                f"clust {row['clustering_coefficient']:.3f}  poros {row['boundary_porosity']:.3f}  "
                f"spread {row['spread_mean']:8.2f}  b=0 {row['share_b0']:.2f}")
        out["networks"][tag]["tails"] = tails

    out["verdicts"] = {"P1": v1, "P2": v2, "P3": v3, "P4": v4, "P5": v5,
                       "counts": {"p1": p1, "c1": c1, "p2": p2, "c2": c2, "p3": p3, "c3": c3,
                                  "p4": p4, "c4": c4, "p5": p5, "c5": c5}}
    with open(os.path.join(DIR, "verdict.json"), "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=2)
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
