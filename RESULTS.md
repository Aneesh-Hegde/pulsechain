# Phase II Results: Emergency-Aware Weighted Sharding vs REDC

All results come from `experiments/run_experiments.py` (1,090 simulations), 10 random seeds per setting,
reported as mean ± 95% confidence interval. Full tables are in `results/tables.md`, raw runs in `results/*.csv`,
plots in `results/figures/`, and the requirement check in `results/goals.md`. The main scalability experiment uses
the report's protocol: 500 patients (5 vitals × 5 sensors, 1 Hz), 30-minute runs, 10–200 validators.

## Did we meet the report's requirements? (`experiments/check_goals.py`)

| Requirement (report §4.1) | Result | Evidence |
|---|---|---|
| Response time: emergency data final in ≤ 150 ms | **PASS** | 0.0% of data routed as emergency misses 150 ms at every size from 10 to 200 validators; 0.0% of emergency readings whose vitals are clinically abnormal miss. REDC misses 76–100% |
| Scalability: no deterioration 10 → 200 validators | **PASS** | P carries the full 500 tx/s at every size; routed-emergency p95 62–81 ms. REDC falls to 264 tx/s at 200 validators |
| Efficiency: standard data as power-efficient as REDC | **PASS** | P's standard data uses 0.10–0.46× REDC's energy per tx |
| Fairness: standard data not excessively delayed | **PASS** | Longest standard wait 321–370 ms; standard p95 only 1.08–1.15× sharding-only (B1) |
| Detection efficacy | **PASS** | θ = 0.4: precision 0.73, recall 0.92 |
| Resilience: slow or failed nodes replaced | **PASS** | 10%, 20% and 34% of validators crashed: throughput back within about 3 s on average, every run recovered |
| Security | **PASS** | Forged, replayed, unregistered and tampered data rejected; no commit without ⌈2\|A\|/3⌉ votes or below A_min (tests) |
| Transparency, repeatability | **PASS** | Fixed formulas, no trained model; same config + seed gives identical results (43 tests) |

**What "emergency" means in the response-time row.** The simulator labels a whole episode as an emergency, including
its 8 s onset ramp. About 8% of those readings are taken while the vitals are still normal (every NEWS2 sub-score
below 2), so no score built from the vitals can flag them. Counting them too, 4.2–5.3% of all labelled emergency
readings miss 150 ms (REDC: 76–100%). Every reading that is clinically abnormal, or that the gateway flags, makes it.

## Main results (500 patients, 30-min runs)

| Validators | Scenario | Throughput (tx/s) | Emergency p95 (ms), all labelled | Routed-emergency p95 (ms) | Labelled emergencies missing 150 ms | Energy per tx (mJ) |
|---|---|---|---|---|---|---|
| 10 | B0 REDC | 463 | 126,444 | 126,444 | 76% | 0.56 |
| 10 | B1 sharding | 500 | 236 | 236 | 65% | 0.25 |
| 10 | **P** | **500** | **128** | **81** | **4.2%** | 0.46 |
| 100 | B0 REDC | 346 | 523,796 | 523,796 | 100% | 26.0 |
| 100 | B1 sharding | 500 | 252 | 252 | 70% | 3.7 |
| 100 | **P** | **500** | **159** | **65** | **5.1%** | 4.5 |
| 200 | B0 REDC | 264 | 806,873 | 806,873 | 100% | 96.2 |
| 200 | B1 sharding | 500 | 270 | 270 | 79% | 13.3 |
| 200 | **P** | **500** | **175** | **71** | **5.3%** | 15.5 |

![scalability](results/figures/scalability.png)

## Findings

1. **REDC (B0) cannot carry 500 patients on one chain.** Every validator takes part in every block, so work per block
   grows with n (n² messages). Throughput falls from 463 to 264 tx/s between 10 and 200 validators, and the backlog
   grows for the whole run, which reproduces REDC's ~100-node limit.
2. **Sharding alone (B1) fixes throughput and energy but not emergencies.** Parallel shards carry 100–1,000 patients
   and use ~85% less energy, yet 65–79% of emergencies still miss 150 ms, queued with routine data.
3. **Urgency alone (B2) does nothing on an overloaded chain.** With a sustained backlog the aging term (+0.5 per second
   waited) soon outweighs Wu (≤ 1), so the priority queue behaves like FIFO. The two ideas only pay off together.
4. **The combined system (P) meets both goals.** Emergency lanes on the fastest 30% of validators, with 1–5 tx blocks
   and pipelined voting, commit routed emergencies in 62–81 ms p95 at any size. Standard lanes take full load and are
   only 8–15% slower than pure sharding.
5. **Load independence.** From 100 to 1,000 patients, P's routed-emergency miss rate stays at 0% and throughput
   matches the offered load; REDC saturates at about 345 tx/s.
6. **Threshold.** Lowering θ from 0.6 to 0.4 raises recall from 0.89 to 0.92 at the same precision (0.73) and cuts
   labelled-emergency misses from 10% to 7% (120 s runs). θ = 0.8 misses 23% of even clinically abnormal readings.
7. **Fault tolerance.** After 34% of validators crash, throughput dips for about 3 s and returns. Up to 2% message
   loss changes nothing measurable.
8. **The cost of "unsure counts as urgent".** As sensor faults rise from 5% to 30%, the share routed urgent rises
   from 3.8% to 27% and precision falls from 0.92 to 0.12. The emergency lanes absorb it (still 0% routed misses).

## Problems found and fixed during Phase II

| Problem | Effect | Fix |
|---|---|---|
| Epoch election ranked nodes by REDC's negative per-block reward | Fastest validators left the emergency shards at each 300 s re-election; misses rose to 4–11% | Rotation reward (reset each epoch) separated from a fault-only reputation used for election |
| Fixed 2 + 4 shard layout at 10 validators | One 6-node standard shard saturated (381 of 500 tx/s) | Compact mode below 12 validators: fastest half run the emergency lanes, all validators share routine data |
| Emergency block waited for the previous block's vote | On slow small networks, 40% of routed emergencies missed 150 ms | Pipelined emergency lanes (up to 4 blocks voting at once, each with its own 2/3 quorum) |
| Score lagged the onset of an episode | 7–10% of emergencies missed while still unflagged | θ lowered to 0.4 after the sweep |
| Router counted only queued items, not the block being voted on | Urgent data sent to a busy lane | Load includes data in flight |
| Priority queue scanned the backlog for its oldest item | Overloaded runs took minutes each | O(log n) lazy-deletion heap |
| Conflict check flagged any two faulty sensors | Too many readings marked uncertain | Conflict only when fewer than 3 sensors agree with the median |

## Improvements still needed

1. **Earlier detection at onset.** The remaining 4–5% of labelled emergencies are readings from the first ~4 s of an
   episode. A trend-only early-warning rule (or a per-patient model of rising vitals) could flag them sooner;
   that needs clinical validation so it does not add false alarms.
2. **Cap uncertain readings.** At 20–30% sensor faults over a quarter of all data goes to the emergency lane
   (precision 0.12). Add a per-device budget for "uncertain" readings, or send them to a second check before
   they jump the queue.
3. **Faster recovery during crashes.** While crashed validators are being detected (3 heartbeats), 1.5–7% of routed
   emergencies miss 150 ms (at 10–34% crashed). A shorter heartbeat or a standby emergency lane would close this.
4. **Energy on very small networks.** At 10 validators, pipelining and the duplicate emergency lanes reduce the
   energy saving against REDC to 17% (49–84% elsewhere). Fewer lanes when urgent traffic is light would recover it.
5. **Priority abuse.** A compromised device can claim emergencies up to its rate limit. Reputation for devices and
   cross-checks against neighbouring readings are not modelled yet.
6. **Real deployment.** Everything here is simulated on one machine with synthetic patients and modelled link and
   energy costs. Next steps are a Hyperledger Fabric / Tendermint testbed across several machines and replay of a
   real vitals dataset (e.g. MIMIC-style waveforms), to confirm absolute ms and mJ figures.
7. **Report wording.** The security requirement says "even if **more** than a third are faulty". With 2/3 voting the
   system is correct only while fewer than one third are faulty; the report should be corrected.

## Limitations

- Absolute numbers (ms, mJ) depend on modelled link latencies, per-message costs and energy constants; the comparisons
  between scenarios are the meaningful result.
- REDC's ε-greedy block-interval tuner was replaced by the same batching rule in every scenario.
- Wu (Eq. 4.1) was not specified in the Phase I report; the version used is the Phase II definition in the README.
