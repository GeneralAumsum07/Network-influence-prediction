# Pre-registration: the locality gap (Angle 5) and the archetype map (Angle 6)

**Registered:** 2026-11-23, before any cell of `probes/probe_angle5_6.py` was fitted. The
SHA-256 of this file is recorded in the LOG entry that launches the probe and in the
probe's `run_meta.json`; the probe refuses to start if the file's hash differs from the one
it was given.
**Code:** `influence/locality_gap.py` (b_r and g_r), `checks/verify_locality_gap.py`
(brute-force and cache checks; must print ALL CHECKS PASSED first),
`probes/probe_angle5_6.py` (fits), `analysis/analyse_angle5_6.py` (scoring).
**Outputs:** `results/angle5_6/`, `results/RESULTS_angle5_6.txt`.

## Why

Study §13 lists two analyses that were proposed and never run.

- **Angle 5, second half.** Can a node predict its own locality gap
  g_r(v) = 1 − b_r(v)/b(v), the share of its betweenness that serves pairs it cannot see
  from its r-ball? The study's hypothesis is that a node "cannot see past its boundary,
  but `boundary_porosity` and the growth ratios describe how leaky that boundary is".
- **Angle 6, the archetype map.** Nodes that rank very differently as a bridge
  (betweenness) and as a spreader (`spread_mean`). Is that disagreement predictable from
  local structure, and how far out does a node have to look to see it?

**Disclosure.** The author knows the published within-graph curves of both component
targets before registering: betweenness (log1p arm) is near its ceiling by r=1 on four of
five networks and needs r=2 on facebook_combined; `spread_mean` gains most between r=0 and
r=1. The predictions below were written with those curves known. The share of nodes with
b > 0 per network was read from the cache before writing (ca-GrQc 1,870 of 4,158;
ca-HepTh 4,446 of 8,638; email-Eu-core 837 of 986; facebook_combined 3,697 of 4,039;
p2p-Gnutella08 4,547 of 6,299). No b_r, g_r or Δ value had been computed on the corpus.

## Definitions

- **b_r(v)**: betweenness restricted to unordered pairs {s, t}, s ≠ v ≠ t, with
  d(v,s) ≤ r and d(v,t) ≤ r. Shortest paths and their counts are global.
  `influence/locality_gap.py`.
- **g_r(v) = 1 − b_r(v)/b(v)**, on nodes with b(v) > 0 only; r = 1, 2, 3.
- **pct_b, pct_s**: within-network percentile ranks (average-rank / n) of betweenness and
  `spread_mean`.
- **Δ(v) = pct_b(v) − pct_s(v)** ∈ (−1, 1), on all nodes. Δ > 0 is a bridge that
  spreads less than its brokerage suggests; Δ < 0 a spreader that brokers little.
- **Composed Δ̃**: pct(b̂) − pct(ŝ), the rank difference of the separately predicted
  components, using the out-of-fold predictions of the same seed and radius.

## Protocol

- **Corpus:** the five prepared networks.
- **Features:** the richest structural tier, `node+edge+subgraph`, hop ≤ r, from the
  cache registry, in registry order; the leakage guard runs on every cell.
- **Model:** `influence.estimators.make_rf(seed)`, the project's frozen forest, through
  `influence.experiment.out_of_fold_predictions` (5-fold).
- **Seeds:** 0–4. A seed fixes the fold split and the forest.
- **Score:** Kendall τ-b between the out-of-fold prediction and the target, on the rows the
  target is defined for.
- **Angle 5 arms**, for g_r at r = 1, 2, 3, features at hop ≤ r:
    - `full`: every column of the tier;
    - `leak`: only the leakiness columns available at hop ≤ r: `boundary_porosity`,
      `edges_leaving_ego` (hop 1), `local_conductance_2`, `growth_ratio_2` (hop 2),
      `growth_ratio_3` (hop 3);
    - `size`: `degree` alone.
- **Angle 6 targets**, at r = 0, 1, 2, 3: Δ, pct_b and pct_s, each fitted directly with
  the `full` columns; Δ̃ composed from the pct_b and pct_s fits.
- **Horizon:** r\*(ε) = the smallest r whose mean τ reaches (1 − ε) of the best mean τ
  over r = 0..3 (`influence.experiment.locality_horizon`'s rule), ε = 0.05.
- **Gate.** The probe recomputes b(v) on every network and refuses to fit if it differs
  from the cached betweenness by more than 1e-9 relative.

## Predictions

### Angle 5 — can a node read its own gap?

**P1 (the gap is locally readable).** At r = 2, the `full` arm's mean τ is at least 0.50
on at least four of five networks.
**C1 (it is not).** At r = 2, the `full` arm's mean τ is below 0.30 on at least three of
five networks.
Neither: UNRESOLVED.

**P2 (leakiness carries it — the study's hypothesis).** At r = 2, on at least three of five
networks, both hold: the `leak` arm reaches 0.9 × the `full` arm's mean τ, and the `leak`
arm beats the `size` arm by more than twice the larger of their two seed sds.
**C2 (size carries it — the competing mechanism).** At r = 2, the `size` arm's mean τ is at
least the `leak` arm's on at least three of five networks. The mechanism: a hub's
brokerage is mostly long-range because a hub sits on the geodesics of many far pairs, so
degree alone orders the gap and boundary leakiness adds nothing.
Neither: UNRESOLVED.

### Angle 6 — the archetype map

**P3 (the archetype needs a longer horizon).** r\*(Δ, ε = 0.05) ≥ 2 on at least three of
five networks. Reasoning (inference, written before the run): both components share a
large size factor that is readable at r = 1; Δ removes it, and what is left is the part of
spreading that comes from beyond the first shell.
**C3.** r\*(Δ, ε = 0.05) ≤ 1 on at least three of five networks. Exactly one of P3 and C3
holds.

**P4 (the archetype is harder than its parts).** At r = 3, mean τ(Δ) is below
min(mean τ(pct_b), mean τ(pct_s)) − 0.05 on at least four of five networks.
**C4.** At r = 3, mean τ(Δ) ≥ min(mean τ(pct_b), mean τ(pct_s)) on at least three of five
networks.
Neither: UNRESOLVED.

**P5 (the archetype is more than the difference of its parts).** At r = 3, the direct Δ fit
beats the composed Δ̃ by more than 0.02 and by more than twice the seed sd of the paired
difference, on at least three of five networks.
**C5.** At r = 3, composed Δ̃ ≥ direct Δ in mean τ on at least three of five networks.
Neither: UNRESOLVED.

## Unscored, reported

- τ by r for every arm and target. No horizon is reported for g_r: the target itself
  changes with r, so a curve over r is not one target's learning curve.
- The distribution of g_r (median, share at exactly 0, share above 0.9) per network.
- The archetype tails: the top and bottom 5% of Δ per network, with the median of
  `degree`, `clustering_coefficient`, `boundary_porosity` and `spread_mean` in each tail
  against the whole network, and the share of b = 0 nodes in each tail.

## Scoring rules

- Means and sds are over the five seeds. "Twice the sd" uses the sample sd (ddof = 1).
- A network whose cell set is incomplete is scored as failing every prediction and every
  counter that needs it; the verdict line says so.
- These predictions are final once the hash is recorded. Any later analysis goes in a
  dated addendum below and is labelled post hoc.

## Addendum, 2026-11-23 18:20 IST — a post-hoc check on P5 (not scored)

Written after the registered scoring, so it is post hoc and changes no verdict. P5 was
supported on ca-GrQc (+0.206), ca-HepTh (+0.247) and p2p-Gnutella08 (+0.046), and failed on
email-Eu-core and facebook_combined. The two largest margins are on the two networks with
the most b = 0 nodes (55% and 49%). Those nodes share one tied pct_b, which the true Δ keeps
and the composed Δ̃ cannot: Δ̃ ranks the predicted b̂, which is continuous. A tie-breaking
artefact would therefore favour the direct fit exactly where the margins are largest.

Check: refit pct_b, pct_s and Δ at r = 3 with seeds 0–4, the same protocol as the registered
cells, and score direct and composed against Δ **on b > 0 nodes only**, where pct_b has no
mass tie. Reading rule, fixed before the refit: if the paired direct − composed margin on
b > 0 is at most 0.02 on a network where P5 held, P5's support there is attributed to the
tie and the write-up says so. Code: `probes/probe_angle6_posthoc_b0.py`; output
`results/angle5_6_posthoc_b0/`.
