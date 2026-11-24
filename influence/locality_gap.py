"""
Ball-restricted betweenness b_r(v) and the locality gap g_r(v) (study §13, Angle 5).

WHAT IS COMPUTED
----------------
The study defines the locality gap as

    g_r(v) = 1 - b_r(v) / b(v)        on nodes with b(v) > 0

where b(v) is ordinary betweenness and b_r(v) keeps only the source-target
pairs whose BOTH endpoints lie inside v's r-ball:

    b_r(v) = sum over unordered {s, t}, s != v != t,
             d(v, s) <= r and d(v, t) <= r,  of  sigma_st(v) / sigma_st

g_r(v) is the share of v's brokerage that serves pairs it cannot see from its
own r-ball - the part of its importance that "physically lies beyond r hops".

WHY THIS IS NOT `targets.truncated_betweenness`
-----------------------------------------------
That function restricts by the PAIR's distance, d(s, t) <= k. This one
restricts by each endpoint's distance FROM v. They differ: a pair at distance
4 with v in the middle is outside b_3 (truncated) but inside b_2 (ball). The
study's Angle 5 formula is the ball version, so the ball version is what this
module implements. The shortest paths themselves are GLOBAL: sigma_st counts
every s-t geodesic in the whole graph, including ones that leave the ball.

The existing module is hash-bound by earlier lanes and is not edited; this is
a new module (CLAUDE.md collaboration protocol, rule 7).

HOW
---
Brandes, vectorised over a batch of sources exactly as in
`truncated_betweenness`, with two changes:

1. The BFS runs to full depth, because sigma_st must be the global count.
2. The dependency recursion carries one extra array per radius, limited by
   depth RELATIVE TO v rather than absolute depth from the source:

       delta^(j)(v) = sum_{w in Succ(v)} (sigma_v / sigma_w) * (1 + delta^(j-1)(w))
       delta^(0)    = 0

   delta^(j)(v) counts exactly the targets t that v lies on a geodesic to and
   that sit at most j levels below v in the source's BFS DAG. Because v is on
   a shortest s-t path, "j levels below v" is d(v, t) <= j. So for a source s
   with 1 <= d(s, v) <= r, delta^(r)_s(v) is the sum of pair dependencies over
   targets inside v's r-ball. Summing over those sources counts each
   unordered pair twice (once from each end), hence the final halving -
   the same convention as `exact_betweenness`.

   delta^(inf) - the ordinary Brandes dependency - is carried alongside, so
   every call also returns b(v), which must equal the cached betweenness
   column. That is the end-to-end check of node ordering and of the
   recursion; `checks/verify_locality_gap.py` adds a brute-force comparison
   on small graphs.
"""

from __future__ import annotations

import numpy as np

from influence.preprocessing import Network


def ball_betweenness(net: Network, radii: tuple[int, ...] = (1, 2, 3),
                     batch: int = 128) -> dict:
    """
    Return {"b": b(v), r: b_r(v) for r in radii}, each an array of length net.n
    on the scale of `exact_betweenness` (endpoints excluded, each unordered
    pair counted once).
    """
    radii = tuple(sorted(set(int(r) for r in radii)))
    if not radii or radii[0] < 1:
        raise ValueError(f"radii must be positive integers, got {radii}")
    R = radii[-1]

    n = net.n
    A = net.adj.astype(np.float64)
    out = {"b": np.zeros(n)}
    for r in radii:
        out[r] = np.zeros(n)

    for start in range(0, n, batch):
        srcs = np.arange(start, min(start + batch, n))
        b = len(srcs)
        cols = np.arange(b)

        # --- forward: full-depth BFS, one level per sparse product -----------
        # level[v, j] = d(srcs[j], v), or -1 if unreached. sigma[v, j] is set
        # once, at the level where v is first reached, and never changes: every
        # shortest path to a depth-d node passes only through depth < d nodes.
        level = np.full((n, b), -1, dtype=np.int32)
        level[srcs, cols] = 0
        sigma = np.zeros((n, b))
        sigma[srcs, cols] = 1.0
        frontier = np.zeros((n, b))
        frontier[srcs, cols] = 1.0
        depth = 0
        while True:
            cand = A @ frontier
            new = (cand > 0) & (level < 0)
            if not new.any():
                break
            depth += 1
            level[new] = depth
            sigma[new] = cand[new]
            frontier = np.where(new, cand, 0.0)

        # --- backward: dependencies, deepest level first -----------------------
        # D[0] is the ordinary (unlimited) dependency; D[j] for j = 1..R is the
        # relative-depth-limited one. dl[0] stands for delta^(0) = 0.
        D_inf = np.zeros((n, b))
        D = [np.zeros((n, b)) for _ in range(R + 1)]   # D[0] stays all-zero
        for d in range(depth, 0, -1):
            child = level == d
            parent = level == d - 1
            # Coefficients read only level-d rows and assignments write only
            # level-(d-1) rows, so all radii can be updated in one sweep.
            coef_inf = np.divide(1.0 + D_inf, sigma, out=np.zeros((n, b)),
                                 where=child)
            D_inf = np.where(parent, sigma * (A @ coef_inf), D_inf)
            new_D = [D[0]]
            for j in range(1, R + 1):
                coef = np.divide(1.0 + D[j - 1], sigma, out=np.zeros((n, b)),
                                 where=child)
                new_D.append(np.where(parent, sigma * (A @ coef), D[j]))
            D = new_D

        # A source is not a target of its own pairs (Brandes' w != s).
        D_inf[srcs, cols] = 0.0
        out["b"] += D_inf.sum(axis=1)
        for r in radii:
            # Only sources inside v's r-ball contribute; level 0 is v == s.
            inside = (level >= 1) & (level <= r)
            out[r] += np.where(inside, D[r], 0.0).sum(axis=1)

    for key in out:
        out[key] = out[key] / 2.0
    return out


def locality_gap(b: np.ndarray, b_r: np.ndarray) -> np.ndarray:
    """
    g_r = 1 - b_r / b, NaN where b == 0 (the gap of a node that brokers
    nothing is undefined, not zero). Clipped to [0, 1] only against
    floating-point excursions of order 1e-12; b_r <= b holds exactly.
    """
    g = np.full(len(b), np.nan)
    pos = b > 0
    g[pos] = 1.0 - b_r[pos] / b[pos]
    return np.clip(g, 0.0, 1.0, where=pos, out=g)
