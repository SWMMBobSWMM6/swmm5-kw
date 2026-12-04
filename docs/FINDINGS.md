# Four behaviours of stock EPA SWMM 5.2.4

A note on sign. SWMM reports the routing continuity error as (inflow − outflow) ÷ inflow, where
outflow includes flooding, losses and the change in storage. A **negative** error means the run
reports more water leaving than ever entered: water made, not lost. F1 to F3 make water; F4 loses
it (a positive error).

All four surfaced while building and gating the extension. None is caused by it: each appears
in unmodified 5.2.4 on a network with nothing to split and no loop. F1 and F2 were remeasured
on 29 October 2026 with the builds from `tools/build.sh` (the three September points match); F3
was found on 31 October.

## F1. Kinematic wave makes water when a pipe runs at or just above capacity

`models/chain30.inp`, `chain34.inp`, `chain40.inp`: three 3 ft circular pipes in series, full-flow
capacity 33.35 cfs, an inflow that ramps to 30, 34 or 40 cfs, holds for 2.5 hours and recedes.
Stock 5.2.4, routing continuity error:

| Inflow | glibc build | musl build (and wasm) |
|---|---|---|
| 30 cfs | 0.124% | 0.124% |
| 34 cfs | **−1.596%** | **−1.599%** |
| 40 cfs | −0.064% | −0.064% |

September measured those three. On 29 October `tools/figure_runs.py` swept the held inflow from
20 to 46 cfs in steps of 0.5 (`results/figdata.json`, `chain_sweep`) and found the three points
had missed the worst of it:

| Inflow (cfs) | 33.0 | 33.5 | 34 | 35 | 36 | 37 | **37.5** | 38 | 40 |
|---|---|---|---|---|---|---|---|---|---|
| Continuity, glibc (%) | 0.155 | −0.266 | −1.596 | −4.180 | −6.639 | −9.029 | **−10.180** | −0.479 | −0.064 |
| Continuity, musl (%) | 0.155 | −0.267 | −1.599 | −4.179 | −6.639 | −9.030 | **−10.181** | −0.481 | −0.064 |

Below capacity the error is a tenth of a percent. From 33.5 cfs it grows steadily to −10.2% at
37.5 cfs, four cfs above capacity, then falls back to half a percent at 38 cfs. A model whose
peak happens to sit in that band reports a tenth more water leaving than came in.

The corpus what-if pass (DYNWAVE models switched to KINWAVE) shows how large this gets on real
networks. `XPSWMM/UPWSH1.inp` switched to KINWAVE reports −10,066% under swmm5-kw. Made into a tree
so that stock 5.2.4 will route it (`tools/tree_variant.py`, one outlet removed at its single split
junction), stock reports −10,069%: conduit `DCH_HU`, at full capacity for all 4,320 steps, delivers
39.6 million ft³ more than it receives (`tools/conduit_balance.sh`). `NCIMM_ROUTING/river.inp`:
−62.3% under swmm5-kw, −63.4% from stock on the tree, nearly all of it in conduit `L15`, at capacity
for 850 steps (`results/tree_tests.md`). F1 accounts for 18 of the 30 largest what-if continuity errors
(`results/whatif_outliers.json`).

Likely cause, from reading `kinwave.c`: `kinwave_execute` sets a conduit's inlet area to full
when its inflow is at or above Qfull, and to the lower root of S(A) when the inflow is just
below. A circular pipe's S(A) passes Qfull at 82% depth and comes back to it at full, so a pipe
whose inflow hovers at capacity flips its inlet area by about 18% of the full area from one
step to the next, and `setNewLinkState` books the change in stored volume each time. The
per-link imbalance on `loop.inp` (below) sits in exactly such pipes. The sweep's sudden recovery
at 38 cfs is not explained yet.

The extension makes the regime easier to reach in one case: a loop recirculates flow into
pipes already near capacity. On `models/loop.inp` the routing continuity is −2.24%, and the
imbalance sits in the two equal pipes C1 and C2 that run at exactly full capacity (−4,902 and
−2,911 ft³ cumulative), while every node balances. It does not move with the 60-sweep cap
(tried 400) or the routing step (5, 2 and 1 s). The extension did not create the effect and
does not protect against it.

## F2. Kinematic wave results depend on the maths library

The same source compiled against glibc and against musl gives different KW results:

* gcc -O2, gcc -O0 and clang -O2 builds against glibc agree bit for bit.
* A musl build agrees with them for the first 241 of 360 one-minute report periods of
  `chain30.inp`, then differs on the recession: 1,844 of 20,160 stored values, by up to 1.9%
  (first difference measured in September: node 2 depth 0.3580 ft against 0.3548 ft, link 1
  flow 1.018 against 0.999 cfs).
* `chain34.inp` differs by up to 6.6%, `chain40.inp` by up to 1.8%.
* The wasm engines link wasi-libc, whose maths is musl's, and match the musl build byte for byte.
* Dynamic wave and steady flow gave identical results under both libraries on every model tried.

So a claim that two KW runs come from "the same engine" needs the libm named. That is why
this repository's wasm gate compares against native musl builds, and why
[VERIFICATION.md](VERIFICATION.md) says which build each number comes from.

## F3. Kinematic wave makes water in flat and nearly flat conduits

Found on 31 October 2026 while explaining the large continuity errors in the corpus what-if pass
(DYNWAVE models switched to KINWAVE, `docs/VERIFICATION.md`). One 1,000 ft trapezoidal channel
(5 ft deep, 2 ft base, 1:1 sides, n 0.014), a constant inflow for one day, stock 5.2.4 with
KINWAVE, musl build (`results/figdata.json`, `flat_channel`):

| Drop over 1,000 ft | 0.03 cfs | 0.3 cfs | 3.0 cfs |
|---|---|---|---|
| 0 ft (EPA's WARNING 04: minimum elevation drop used) | **−11.01%** | −5.57% | −3.10% |
| 0.1 ft | −2.48% | −1.08% | −0.54% |
| 1.0 ft | −1.21% | −0.50% | −0.22% |

The flatter the channel and the smaller the flow, the more water appears from nowhere. In the
what-if pass the same signature (conduits that never reach capacity delivering more than they
receive, in models where EPA writes WARNING 04) accounts for 11 of the 30 largest continuity
errors (`results/whatif_outliers.json`). On one of them, `XPSWMM/ATTEN.inp`,
it was shown directly: with its two forks removed, so that stock 5.2.4 will route it, stock
kinematic wave reports a continuity error of −21.86%, and swmm5-kw with the forks in place −20.96%
(`results/tree_tests.md`). `tools/conduit_balance.sh` builds the per-conduit accounting used to find this. The
mechanism inside `kinwave.c` has not been traced.

All three findings belong in a SWMM regression suite as invariants that stock 5.2.4 currently fails.

## F4. Kinematic wave loses water at a storage unit with a small plan area

Found on 4 December 2026 while running OWA's `user2.inp` under KINWAVE for v1.2. With its forks
and adverse conduits, user2 needs the extension to run at all, and then reports a routing
continuity error of **+15.4%**: water lost. The loss is not the extension's. Remove the six
junction forks (keeping the first conduit at each) and regrade the two adverse conduits, and
stock 5.2.4 routes the network under KINWAVE with **+19.45%**. The per-node balances put the loss
at user2's storage units (largest: `TW01350` 40.9%, `TW06010` 28.7%). 25 of its 28 storage units
have a plan area of 43.56 ft² (0.001 acre) over their lowest few feet (up to 20.2 ft) before they
widen; `TW06010` widens at 9.9 ft.

[`tests/findings/f4_small_storage.inp`](../tests/findings/f4_small_storage.inp) reduces it to
one such storage unit draining by one 4 ft pipe to an outfall, with an inflow held for two hours.
Stock 5.2.4, KINWAVE (`build/kw/stockseq`):

| Inflow held | Inflow (ac-ft) | Outflow (ac-ft) | Routing continuity |
|---|---|---|---|
| 50 cfs | 12.396 | 9.292 | **+25.04%** |
| 150 cfs | 37.189 | 30.737 | +17.35% |
| 300 cfs | 74.377 | 72.989 | +1.87% |

A diagnostic build at the end of `updateStorageState` shows where it goes: summed over the 50 cfs
run, the storage unit's new volume is 132,302 ft³ lower than the volume implied by the flows its
outlets then actually take, against 135,210 ft³ lost in the report (98%). The likely mechanism,
not yet traced line by line: the volume equation uses the outflow at the iteration's previous
depth estimate; the outlet then takes the flow at
the new depth, and on a 43.56 ft² unit the two differ every step. Raising the iteration limit
from 10 to 1,000 and tightening the tolerance from 0.005 ft to 1e-7 ft changed user2's tree from
+19.45% to +18.96%, so it is not a matter of too few iterations. The fix belongs in
`flowrout.c`'s storage update, which the extension does not touch.
