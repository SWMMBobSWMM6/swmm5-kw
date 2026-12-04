# Design and code map

Base: EPA SWMM 5.2.4, tag `v5.2.4`, commit 7952ca8 (this repository's first commit, `4cbd1eb`).
The extension is the diff from `4cbd1eb` to `5c6c060`, also kept as
[`patch/swmm524-kw.patch`](../patch/swmm524-kw.patch), which is now v1.2 against pristine 5.2.4: nine files,
880 lines added, 7 removed. v1 was seven files, 622 lines added and 4 removed;
[`patch/kw-v1-to-v1.1.patch`](../patch/kw-v1-to-v1.1.patch) and
[`patch/kw-v1.1-to-v1.2.patch`](../patch/kw-v1.1-to-v1.2.patch) are the two later changes on their own.

## Why stock SWMM needs a tree

Kinematic wave and steady flow route a step in one pass, upstream to downstream. Each link takes
its inflow from its upstream node, routes it, and hands its outflow to its downstream node. For
that pass to exist, every node must know its whole inflow before any of its outlets are routed,
and a node must have only one place to send its water. So `flowrout.c` checks the layout first:

* a junction with two or more outlets stops the run with **ERROR 133**;
* a directed cycle (the water can come back to where it started) stops the sort in `toposort.c`
  with **ERROR 131**.

Dynamic wave solves heads at every node together, so it has neither restriction and this
extension never touches it.

## Files touched

| File | What changed | Where to look |
|---|---|---|
| `kwmod.c` (new) | globals `KwSplitMode`, `KwLoopMode`, `KwReverseMode`, `KwBackEdge[]`, `KwBackEdgeCount`, `KwSplitNodeCount`, `KwRegNodeCount`, `KwReversedCount`, `KwStamp`; CSR outlet lists; allocators; adverse-conduit reversal; run statistics | `allocate()`, `allocateLevel()`, `kwmod_getOutflow()`, `kwmod_reverseAdverse()` |
| `flowrout.c` | `validateTreeLayout` marks split junctions instead of raising ERROR 133, and lets a weir, orifice or outlet leave a marked junction instead of raising ERROR 139; `getLinkInflow` hands such a regulator its allocated share; `flowrout_execute` bumps `KwStamp` and branches to `kwLoopExecute` when loops exist; report block in `flowrout_init`; loop summary line in `flowrout_close`; `kwListIDs` | end of file |
| `routing.c` (v1.2) | `routing_open` calls `kwmod_reverseAdverse()` before the links are sorted, KW/SF only | one line |
| `link.c` (v1.2) | `link_reverseConduit(j)`, a public wrapper around the static `conduit_reverse` that dynamic wave already uses | after `conduit_reverse` |
| `toposort.c` | `toposort_sortLinks` calls `kwmod_init`; `topoSort` breaks cycles and flags loop-closing links when `KwLoopMode` is on | `topoSort()` |
| `node.c` | `node_getOutflow`, default branch: `if ( kwmod_isSplitNode(j) ) return kwmod_getOutflow(j, k);` | one line |
| `swmm5.c`, `include/swmm5.h` | `swmm_setKwOptions`, `swmm_setKwReverse` (v1.2), `swmm_getKwStats` | end of `swmm5.c` |
| `funcs.h` | declarations for everything in `kwmod.c` | before "Flow/Quality Routing Methods" |

`kwmod_init` runs from `toposort_sortLinks` on the KW/SF path only, so dynamic wave never
allocates or touches any of it. `kwmod_close` runs from `flowrout_close`. EPA's CMake globs
`src/solver/*.c`, so `kwmod.c` is built with no CMake change.

## API

```c
int swmm_setKwOptions(int splitMode, int loopMode);  // before swmm_start
    // splitMode: 0 stock (ERROR 133, 139), 1 HEAD, 2 CAPACITY, 3 AREA
    // loopMode:  0 stock (ERROR 131), 1 iterate
int swmm_setKwReverse(int reverseMode);              // v1.2, before swmm_start
    // reverseMode: 0 stock (ERROR 115), 1 reverse adverse conduits as dynamic wave does
int swmm_getKwStats(double v[10]);                    // after swmm_end
    // v[0] split junctions      v[1] loop-closing links   v[2] allocations
    // v[3] max allocation imbalance (cfs)                 v[4] steps iterated
    // v[5] mean sweeps          v[6] max sweeps           v[7] steps at the 60-sweep cap
    // v[8] max final loop residual (cfs)                  v[9] mean HEAD bisection iterations
```

Both are exported with EPA's `DLLEXPORT` macro, like the rest of `swmm5.h`. EPA's optional
`BUILD_DEF=ON` build (the legacy 32-bit `bindings/swmm5.def`) does not list them; nobody has
built that variant with the extension.

## Which junctions split

`kwmod_canSplit(node)`: split mode on, node is not STORAGE, DIVIDER or OUTFALL, and every
outlet (links with `node1 == node`, counted as SWMM's directed adjacency counts them) is a
CONDUIT whose cross-section is not DUMMY, or (from v1.2) a WEIR, ORIFICE or OUTLET. A pump
among the outlets still raises ERROR 133 exactly as stock. A junction is considered when it has
two or more outlets, or one outlet that is a weir, orifice or outlet (stock's ERROR 139 case).
Relaxing 133 does not relax 131, 115 (adverse slope; see reversal below), 135 or 141.

## Allocation (`allocate(node)`)

- Target `qT = Node.inflow + Node.overflow`: the quantity stock hands a single outlet.
- `cap_k = Qfull·barrels`, reduced to `qLimit` when set, 0 when the conduit's setting is 0
  (conduit settings are binary under KW/SF in SWMM5).
- `qT ≥ Σcap`: every outlet gets exactly its cap; the excess stays at the node and becomes
  ponding or flooding through the stock node update, as it does for one full pipe.
- **HEAD** (mode 1): bisection on y ∈ [0, max(offset_k + yFull_k)] for
  `Σ min(cap_k, barrels·β·S(A(y − offset_k))) = qT`, stopping at |f| ≤ 1e-10·Σcap or
  80 iterations (22 to 31 is typical). The cap keeps the sum monotone: for a circular pipe
  S(A)/S_full passes 1 at y/D = 0.820 and peaks at 1.076 at y/D = 0.938. The last residual is
  spread only over outlets **below** their cap.
- **CAPACITY** (mode 2): in proportion to `cap_k`, water-filled (an outlet that reaches its cap
  is removed and the rest redistributed).
- **AREA** (mode 3): in proportion to `barrels·Conduit.a1` from the previous step, water-filled;
  falls back to CAPACITY when every weight is zero (the cold start).
- All outlets of a node are computed together at the first request in a sweep and cached under
  `KwStamp`. The stamp moves every sweep, so a loop's re-sweep sees new inflows, and the result
  never depends on which outlet asks first.
- A permanent check keeps the largest `|Σ alloc − min(qT, Σcap)|` (statistic v[3]).

HEAD is an allocation rule at normal depth, not a water surface: it carries no backwater and
no surcharge.

## Junctions with weirs, orifices and outlets (`allocateLevel(node)`, v1.2)

A junction with a regulator among its outlets is allocated by one common water level in every
split mode, because a weir or an orifice has neither a full-flow capacity nor a kinematic-wave
flow area for CAPACITY or AREA to use.

- Each outlet's flow at level y (ft above the junction invert): a conduit at normal flow, capped
  at its capacity, exactly as in HEAD; a weir, orifice or outlet from SWMM5's own equation for it.
  `outletQ` sets the node's `newDepth` to y, calls `link_getInflow` (which reaches
  `weir_getInflow`, `orifice_getInflow` or `outlet_getInflow`), and restores the depth. Under
  KW/SF those functions take the downstream head as the upstream invert, so the discharge is
  free, which is how the stock engine already treats a regulator leaving a storage unit. All
  weir types, end contractions, surcharge, flap gates, closed or partly open settings from
  control rules, and outlet rating curves come with them.
- The level cannot rise above the node's full depth plus its surcharge depth. At that level each
  outlet takes what it can and the rest stays at the node, as for a conduit junction whose
  outlets are all full. SWMM already raises a junction's full depth to the crown of every link
  leaving it, so a conduit can always reach its cap.
- Bisection on y in [0, ceiling] until the bracket is 1e-10 of the ceiling; the outlets' flows at
  the upper end (together at least the inflow) are scaled down on the outlets below a cap, so the
  allocation equals the inflow exactly. A conduit at its cap keeps exactly its cap.
- `getLinkInflow` hands a regulator leaving such a junction its allocated share
  (`kwmod_getOutflow`); stock gives it zero and refuses the layout with ERROR 139.
- A conduit-only junction still goes through `allocate()` unchanged, so every network v1.1 routed
  gives the same bytes in v1.2.

## Adverse conduits (`kwmod_reverseAdverse()`, v1.2, opt-in)

Stock 5.2.4 refuses a conduit whose outlet end is higher than its inlet under KW/SF
(ERROR 115). Dynamic wave never refuses it: `conduit_validate` reverses it first. With
`swmm_setKwReverse(1)` (driver: `KWREVERSE=1`) the extension does the same for KW/SF, before the
links are sorted: `link_reverseConduit` swaps the end nodes, offsets and loss coefficients, makes
the slope positive and sets `Link.direction = -1`. SWMM's output multiplies a link's flow by its
direction, so a reversed conduit's flow is reported negative in the direction it was drawn, as
dynamic wave reports it. The reversal can add outlets to a node (a split) or close a loop; it does
not change what the conduit can do, which under kinematic wave is carry water only from its new
upstream end. Off by default; ERROR 115 stands as in stock.

## Loops

**Sort (`topoSort`).** Stock Kahn's algorithm until the stack empties with links left. Then
force the unfinished node with outlets that has the fewest unsorted inflow links; ties go to the
node with the most inflow links already sorted (the cycle's entry), then to the smallest ID by
`strcmp`, so file order never decides. After sorting, a link is loop-closing when its downstream
node was popped no later than its upstream node and is not an outfall. With `KwLoopMode` 0 the
sort is stock and a cycle still raises ERROR 131.

**Step (`kwLoopExecute`).**
1. Snapshot node `inflow, outflow, overflow, newVolume, newDepth, updated`, the whole
   `Conduit[]` array (`Nlinks[CONDUIT]` entries) and every `Link.newFlow`.
2. Guess each loop-closing link's outflow as `max(Link.newFlow, 0)` from the previous step and
   add the guess to its downstream node's inflow.
3. Stock sweep in sorted order (`updateStorageState`, `getLinkInflow`, kinwave or steady flow),
   except that a loop-closing link's routed outflow is recorded instead of added to its node.
4. Converged when every |routed − guess| ≤ FLOW_TOL (1e-5 cfs) + 1e-6·(largest loop-link flow).
   Otherwise restore the snapshot, take routed as the new guess (blended 0.5 from sweep 20) and
   sweep again, at most 60 times (`KW_MAXSWEEP`).
5. Book `routed − guess` to each receiving node, then stock `setNewNodeState` and
   `setNewLinkState`. Continuity is exact whether or not the iteration converged.

The snapshot is what makes kinematic wave sound here: a KW conduit carries the step's starting
`q1, q2, a1, a2`, and every trial sweep must start from them. Steady flow has no memory.

## Report additions

Only when the run has split junctions, loop links or reversed conduits, so every other run's
report is byte-identical to stock (v1.2 shown; the two v1.2 lines appear only when they apply):

```
  *******************************************
  KW/SF extension v1.2 (modified engine, kwmod.c)
  *******************************************
  Multi-outlet junctions ... 63  (allocation HEAD)
    0.10_UP  102  10SB1 ...
  Junctions with weir, orifice or outlet links ... 1  (common level, SWMM5 regulator equations, every split mode)
    1127
  Loop-closing links ....... 1  (iterated each step)
    704chan
  Adverse conduits reversed ... 1  (as dynamic wave reverses them; flows reported in the drawn direction)
    704chan

  Loop iteration: 4320 steps, mean 2.28 sweeps, max 60, 73 steps at the 60-sweep cap, max residual 0.3628 CFS
```

The report header still says Build 5.2.4 (see [DECISIONS.md](DECISIONS.md)).

## Defects fixed in v1.1 (31 October 2026)

v1 (commit `5c6c060`) had two allocation defects. v1.1 fixes both; `patch/kw-v1-to-v1.1.patch` is
the whole change. On the 13 shipped networks v1 and v1.1 write byte-identical `.out` files in every
mode (78 runs). `tools/version_check.py` runs v1 and v1.1 side by side, in all three rules, on every
corpus network that swmm5-kw routes once switched to KINWAVE (`results/version_check.json`).

### 1. CAPACITY and AREA lost track of capped outlets past the 64th

Found by an outside review of the app on 31 October 2026. The water-filling loop shared by
CAPACITY and AREA kept its "this outlet is capped" flags in a fixed array:

```c
char done[64];
...
if ( idx < 64 && done[idx] ) continue;
...
if ( AllocQ[L] > cap ) { AllocQ[L] = cap; if ( idx < 64 ) done[idx] = 1; capped = 1; }
...
if ( idx < 64 && done[idx] ) remaining -= AllocQ[OutList[m]];
```

An outlet at position 65 or later that hit its cap was clipped but never marked done, so its
share was never taken out of `remaining` and the other outlets were never topped up: part of the
junction's inflow stayed at the junction, and under kinematic wave that is flooding. One junction
with 65 one-foot outlets and the 65th limited to 0.1 cfs (`tools/many_outlets.py 65 65`) left
0.040 cfs behind under AREA and flooded for 2.67 hours; with the limited outlet first, nothing.
The allocation depended on file order, breaking promise 3. HEAD does not use this loop.

v1.1 keeps one flag per outlet in a buffer sized to the network's links at `kwmod_init`
(`Done`, indexed by the junction's slot in the outlet list), so there is no limit on outlets.
The new gate in `tools/gates.py` ("Outlet count and position") runs 63, 64, 65, 66 and 130
outlets with the limited outlet first, 64th, 65th and last, under all three rules: it fails 16
cases on v1 and passes all 90 runs on v1.1 (largest gap 1.1e-13 cfs, no flooding, the same
outflow volume wherever the limited outlet sits). A second gate from the parallel review branch,
`tools/fanout_check.py`, keeps every outlet's name fixed and moves the capped one through the list:
12 failures on v1, none on v1.1, every outlet peak unchanged by position. No corpus network reached
the defect: in the 3,759-model gate set one node has more than 64 outlets (`XPSWMM/CTIA_EXI.inp`,
65 conduits from a node to itself, which stops before routing; `tools/outlet_census.py`,
`results/outlet_census.json`), and across all 4,540 `.inp` files in the corpus repository the one
such model that routes (`XPSWMM/AREA91.inp`, 166 outlets) gives byte-identical output under v1
and v1.1 in every rule.

### 2. HEAD could hand out slightly more than arrived

Found on 31 October 2026 by the corpus what-if pass (`docs/VERIFICATION.md`), on
`XPSWMM/EXTUT17.inp` switched to KINWAVE. Junction `inflow` has two outlets: conduit `37`, a 1 ft
pipe with a full-flow capacity of 0.1126658 cfs, and `supernever`, a trapezoidal overflow channel
whose invert is 100 ft up, with 14,812 cfs of capacity. At one step 0.1126642 cfs arrived, just
under pipe 37's capacity. The bisection stopped when

```c
if ( fabs(f) <= 1.0e-10 * capSum ) break;
```

and with `capSum` = 14,812 cfs that tolerance is 1.48e-6 cfs, coarser than the gap between the
inflow and pipe 37's capacity. The bisection stopped just past that capacity, pipe 37 was capped
at 0.1126658 cfs, and the correction that followed only rescaled outlets below their caps:

```c
if ( AllocQ[L] >= cap ) sumCapped += AllocQ[L];
else sumFree += AllocQ[L];
...
if ( sumFree > 0.0 && qT > sumCapped )
```

Here `sumCapped` > `qT`, so no branch ran and the junction handed out 1.48e-6 cfs more than it
had. In v1 it happened in 20 of the 234 corpus networks swmm5-kw routed in the what-if pass, all
of them XPSWMM tutorial decks (19 `EXTUT*` and `EXIST`), from 2.25e-11 to 1.48e-6 cfs. None of the
shipped test networks reaches it (largest gap 7.1e-15 cfs).

v1.1 adds one branch after that test: when the capped outlets alone exceed what arrived, every
outlet is scaled down to it, which can never break a cap. The evidence it was right before it was
applied is `results/v1/head_fix_check.json` (closes the gap to at most 2.2e-16 cfs in those 20,
changes output in those 20 only); `results/version_check.json` repeats the comparison for v1.1.
Bob decided on 31 October 2026 to ship it with fix 1, since both change the wasm.

## Bugs caught while building (keep them fixed in any port)

The HEAD residual used to be spread over every outlet:

```c
if ( sum > 0.0 )
    for ( m = OutStart[node]; m < OutStart[node + 1]; m++ )
        AllocQ[OutList[m]] *= qT / sum;
```

That nudged a capped outlet to 0.9999999·Qfull, which flips KW's inlet area from full to the
lower root of S(A), about 18% of full area. Now only outlets below their cap take the correction.

The loop snapshot was first written as

```c
memcpy(sCond, Conduit, Nobjects[CONDUIT] * sizeof(TConduit))
```

`Nobjects` is indexed by object type, not link subtype, so it would have copied the rain gage
count. It must be `Nlinks[CONDUIT]`. Caught before it ran.

The cycle tie-break first used node index, so the forced node depended on file order and the
loop models' continuity moved with it (0.122% against 0.125%). It now uses inflow counts, then
`strcmp` on IDs.

The first JavaScript driver skipped `swmm_end` after a failed `swmm_start`:

```js
try { if (started) { ex.swmm_end(); ...
```

That left a truncated `.out` on ERROR 133 and 131 runs (390 bytes against 414).
`wasm/kwengine.js` now mirrors `swmm_run`: end and report whenever open succeeded.

## v1.2: weirs, orifices and outlets leaving a junction, and adverse conduits (4 December 2026)

Asked for by Bob after OWA's `user2.inp` and `user5.inp` were refused under KINWAVE. Every
refusal came from the KW/SF layout check in `flowrout.c`. In v1.1 it read:

```c
          default:
            if ( Node[j].degree > 1 )
            {
                if ( kwmod_canSplit(j) ) kwmod_markSplitNode(j);
                else report_writeErrorMsg(ERR_MULTI_OUTLET, Node[j].ID);
            }
...
          case CONDUIT:
              if ( Conduit[Link[j].subIndex].slope < 0.0 &&
                   Link[j].xsect.type != DUMMY )
              {
                  report_writeErrorMsg(ERR_SLOPE, Link[j].ID);
              }
              break;
          case ORIFICE:
          case WEIR:
          case OUTLET:
            if ( Node[Link[j].node1].type != STORAGE )
            {
                report_writeErrorMsg(ERR_REGULATOR, Link[j].ID);
            }
```

and `kwmod_canSplit` turned down any junction with a regulator outlet:

```c
        if ( Link[L].type != CONDUIT ) return 0;
```

while `getLinkInflow` gave a regulator leaving a junction nothing:

```c
    if ( Link[j].type == CONDUIT ||
         Link[j].type == PUMP ||
         Node[n1].type == STORAGE ) q = link_getInflow(j);
    else q = 0.0;
```

* **ERROR 133** at `TW07010` (user2) and `1127` (user5): `kwmod_canSplit` said no because an
  outlet was a weir.
* **ERROR 139** for `WEIR11@TW07010-TW01250` (user2) and `WEIR1`, `WEIR2`, `WEIR3` (user5):
  stock's rule that a weir, orifice or outlet must leave a storage unit.
* **ERROR 115** for `TW01210` and `TW01230` (user2) and `704chan` (user5): adverse slope.

v1.2 lets a junction split among conduits, weirs, orifices and outlets (above), lets a regulator
leave an allocated junction, and, only when asked, reverses adverse conduits the way dynamic wave
does. With split and loops on and reversal off, both models stop only on ERROR 115; with reversal
on, both run to the end. The gates are in [VERIFICATION.md](VERIFICATION.md).
