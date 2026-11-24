"""
checks/verify_locality_gap.py
=============================
Independent checks for `influence/locality_gap.py` (ball-restricted betweenness).

The module computes b_r(v) with a relative-depth-limited Brandes recursion.
The recursion is the part most likely to be subtly wrong (an off-by-one in
"j levels below v", or a source counted that sits outside the ball), so the
reference here does NOT use a recursion at all. It uses the textbook identity

    sigma_st(v) = sigma_sv * sigma_vt   if d(s,v) + d(v,t) == d(s,t), else 0

evaluated pair by pair from plain BFS distances and path counts, and it
selects pairs by the literal definition (both endpoints within r of v).

Checks:
  1. b_r(v) equals the brute-force sum on small graphs of four shapes
     (clustered, hub-dominated, lattice-like, sparse with long paths), r = 1..4.
  2. b(v) equals networkx's unnormalised betweenness on the same graphs.
  3. b_r(v) == b(v) once r reaches the graph's diameter (no pair is left out).
  4. b_r is non-decreasing in r, and b_r <= b, node by node.
  5. On email-Eu-core, b(v) reproduces the cached betweenness column - the
     end-to-end check that the rebuilt graph's node order matches the cache.
  6. The Proposition of study §24.1 seen through the 1-ball: b_1(v) > 0 iff
     b(v) > 0 (a node brokers anything iff two of its neighbours are
     non-adjacent, and that pair sits in its 1-ball).
"""
import _bootstrap  # noqa: F401 - repo root and script folders onto sys.path
import sys
from collections import deque

import networkx as nx
import numpy as np
import pandas as pd

from influence.locality_gap import ball_betweenness, locality_gap
from influence.preprocessing import build_network, load_edgelist

TOL = 1e-9          # relative; both sides are exact sums of a few hundred terms
FAILED = []


def check(ok: bool, msg: str) -> None:
    print(("PASS  " if ok else "FAIL  ") + msg)
    if not ok:
        FAILED.append(msg)


def bfs_counts(nbrs, s):
    """Distances and shortest-path counts from s by plain BFS."""
    dist = {s: 0}
    sig = {s: 1}
    q = deque([s])
    while q:
        u = q.popleft()
        for w in nbrs[u]:
            if w not in dist:
                dist[w] = dist[u] + 1
                sig[w] = 0
                q.append(w)
            if dist[w] == dist[u] + 1:
                sig[w] += sig[u]
    return dist, sig


def brute(net, r):
    nbrs = [x.tolist() for x in net.nbrs]
    n = net.n
    D, S = [], []
    for s in range(n):
        d, g = bfs_counts(nbrs, s)
        D.append(d)
        S.append(g)
    out = np.zeros(n)
    for v in range(n):
        ball = [u for u, du in D[v].items() if du <= r and u != v]
        for i, s in enumerate(ball):
            for t in ball[i + 1:]:
                if t not in D[s]:
                    continue
                if D[s][v] + D[v][t] == D[s][t]:
                    out[v] += S[s][v] * S[v][t] / S[s][t]
    return out


def close(a, b):
    return np.allclose(a, b, rtol=TOL, atol=1e-9)


def fixtures():
    rng = np.random.default_rng(20261123)
    gs = {
        "clustered (powerlaw-cluster)": nx.powerlaw_cluster_graph(60, 3, 0.6, seed=1),
        "hubs (BA)": nx.barabasi_albert_graph(60, 2, seed=2),
        "lattice (WS p=0.05)": nx.connected_watts_strogatz_graph(60, 4, 0.05, seed=3),
        "sparse tree-like (ER)": nx.gnm_random_graph(60, 75, seed=4),
    }
    for name, g in gs.items():
        edges = [(int(a), int(b)) for a, b in g.edges()]
        rng.shuffle(edges)
        yield name, build_network(edges, name=name)


def main() -> int:
    print("=" * 78)
    print("verify_locality_gap - ball-restricted betweenness b_r(v)")
    print("=" * 78)

    for name, net in fixtures():
        # Small batch on purpose, so the batch boundary is crossed several times.
        res = ball_betweenness(net, radii=(1, 2, 3, 4), batch=16)
        g = nx.Graph()
        g.add_nodes_from(range(net.n))
        coo = net.adj.tocoo()
        g.add_edges_from((int(a), int(b)) for a, b in zip(coo.row, coo.col) if a < b)
        diam = nx.diameter(g)
        ref_b = np.array([nx.betweenness_centrality(g, normalized=False)[v]
                          for v in range(net.n)])
        check(close(res["b"], ref_b), f"{name}: b(v) equals networkx (n={net.n}, diam={diam})")
        for r in (1, 2, 3, 4):
            check(close(res[r], brute(net, r)), f"{name}: b_{r}(v) equals the pair-by-pair brute force")
        mono = all((res[r] <= res[r + 1] + 1e-9).all() for r in (1, 2, 3)) and \
            (res[4] <= res["b"] + 1e-9).all()
        check(mono, f"{name}: b_1 <= b_2 <= b_3 <= b_4 <= b node by node")
        check(((res[1] > 0) == (res["b"] > 0)).all(), f"{name}: b_1 > 0 iff b > 0 (study 24.1)")
        # r at the diameter must recover b exactly.
        full = ball_betweenness(net, radii=(diam,), batch=64)
        check(close(full[diam], full["b"]), f"{name}: b_r == b at r = diameter ({diam})")
        g1 = locality_gap(res["b"], res[1])
        check(bool(np.all((g1[res["b"] > 0] >= 0) & (g1[res["b"] > 0] <= 1)))
              and bool(np.isnan(g1[res["b"] == 0]).all()),
              f"{name}: g_1 in [0,1] where b > 0 and NaN where b == 0")

    # --- end-to-end against the cache ------------------------------------------
    tag = "email-Eu-core"
    net = load_edgelist(f"data/{tag}.txt", name=tag)
    res = ball_betweenness(net, radii=(1,))
    cached = pd.read_csv(f"data/cache/cache_targets_{tag}.csv")["betweenness"].to_numpy()
    rel = np.max(np.abs(res["b"] - cached)) / max(1.0, cached.max())
    check(len(cached) == net.n and rel < 1e-9,
          f"{tag}: b(v) reproduces the cached betweenness column (max rel err {rel:.1e})")
    check(((res[1] > 0) == (res["b"] > 0)).all(), f"{tag}: b_1 > 0 iff b > 0 (study 24.1)")

    print("=" * 78)
    if FAILED:
        print(f"{len(FAILED)} CHECK(S) FAILED")
        return 1
    print("ALL CHECKS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
