# PulseChain

**Emergency-aware weighted sharding for healthcare IoT blockchains.**

[![tests](https://github.com/Aneesh-Hegde/pulsechain/actions/workflows/tests.yml/badge.svg)](https://github.com/Aneesh-Hegde/pulsechain/actions/workflows/tests.yml)
![python](https://img.shields.io/badge/python-3.11-blue)
![license](https://img.shields.io/badge/license-MIT-green)

**[Watch the live demo](https://aneesh-hegde.github.io/pulsechain/)**: the architecture diagram animated on a simulated
hospital ward, REDC and PulseChain side by side.

Hospital IoT devices send a steady flow of patient vitals. Most of it is routine, but a small share signals an
emergency and must be on the ledger within 150 ms. A single-chain consensus like REDC treats every reading the
same, so emergencies queue behind routine data and the chain stops scaling past about 100 validators.

PulseChain scores every reading for urgency at the gateway (NEWS2-based score Wu), sends urgent readings to
dedicated emergency shards run by the fastest validators with tiny pipelined blocks, and keeps routine data on
energy-efficient standard shards. This repository is a discrete-event simulator (Python + SimPy) that
compares PulseChain with REDC and two ablations.

## Results at a glance

500 patients, 30-minute runs, 10 seeds, 10–200 validators ([full results](RESULTS.md)):

| | REDC (single chain) | Sharding only | **PulseChain** |
|---|---|---|---|
| Flagged emergencies missing 150 ms | 76–100% | 65–79% | **0%** |
| Throughput at 200 validators (of 500 tx/s) | 264 tx/s | 500 tx/s | **500 tx/s** |
| Energy per transaction vs REDC | 1× | 0.14–0.45× | **0.16–0.83×** |
| Recovery after 34% of validators crash | – | – | **~3 s** |

![scalability](results/figures/scalability.png)

All 9 requirements from the design report pass ([`results/goals.md`](results/goals.md)).

## Quick start

Needs Python 3.11 (3.10+ should work).

**Demo.** View it online at **https://aneesh-hegde.github.io/pulsechain/**, or open
[`demo/pulsechain.html`](demo/pulsechain.html) locally in any browser (download it first if you are on GitHub, which
shows the file's source instead of running it). No install is needed. To rebuild the page from the simulator, run:

```bash
scripts/demo.sh
```

The page is the project's architecture diagram brought to life: bedside sensors, the gateway scoring each reading, the router,
the shards with their validators and chains, and the audit chain. A 16-bed ward with 20 validators plays in slow
motion; switch between REDC and PulseChain to compare them on the same patients, or switch on a crash of a third of
the validators. A side panel narrates what is happening, and the bottom of the page shows the full experiment's
results. The page only replays simulator output; it changes no simulation logic.

**Reproduce the results** in `RESULTS.md`:

```bash
scripts/reproduce.sh            # full protocol: 10 seeds, 30-min runs (~25 min on 8 cores)
scripts/reproduce.sh --quick    # 3 seeds, short runs, writes to results-quick/ instead
```

This creates `.venv`, runs the tests, all experiments, the analysis and the requirement check, and writes
`results/goals.md`, `results/tables.md` and `results/figures/`.

**Individual steps:**

```bash
scripts/setup.sh                                      # create .venv and install requirements
.venv/bin/python -m pytest -q                         # unit, integration and failure tests
.venv/bin/python experiments/demo.py                  # text-only run of every scenario
.venv/bin/python experiments/run_experiments.py       # experiments only (see --help)
.venv/bin/python experiments/analyze.py               # tables and figures
.venv/bin/python experiments/check_goals.py           # grade each report requirement
```

Every run is reproducible from its `Config` (see `esim/config.py`, `configs/default.json`) and seed.

## Scenarios (report Table 4.2)

| Scenario | Chain | Queue | Validator weights |
|---|---|---|---|
| **B0** REDC | one chain, all K validators | FIFO | REDC (0.4, 0.4, 0.2) |
| **B1** sharding only | 6 shards (fewer when K is small) | FIFO, least-loaded routing | REDC everywhere |
| **B2** urgency only | one chain | priority Wu + aging; a block is cut at once when urgent data waits | REDC |
| **P** proposed | 2 emergency + 4 standard shards (compact mode below 12 validators; emergency lanes pipelined, see below) | emergency: priority, 1–5 tx blocks, no batching; standard: priority + aging | emergency (0.1, 0.8, 0.1), standard (0.4, 0.4, 0.2); fastest 30% of validators to emergency shards |

## How the report maps to code

| Report element | Code |
|---|---|
| Patients: 5 vitals × 5 sensors at 1 Hz, Gaussian noise, Poisson emergencies, 5–30% sensor faults | `esim/vitals.py` (`Population`) |
| Gateway: device register, sequence/replay check, ECDSA (optional real signing), 3-of-5 median, impossible-value filter, rate limit | `esim/gateway.py`, `esim/vitals.fuse`, `esim/chain.DeviceRegistry` |
| Urgency score Wu (Eq. 4.1) from NEWS2 deviation, trend, co-abnormal vitals, patient baseline; unsure → urgent | `esim/urgency.py` |
| Aging priority P = Wu + η·t_wait (Eq. 4.2) | `esim/queues.AgingPriorityQueue` |
| REI (Eq. 4.3), producer = argmax REI + R (Eq. 4.4), difficulty (Eq. 4.5), reward (Eq. 4.6) | `esim/network.rei`, `esim/shard.Shard.consensus` |
| Epoch election: top K by REI + fault reputation, fastest Ke to emergency shards | `esim/sim.Simulation.elect` |
| Commit at ⌈2\|A\|/3⌉ votes with \|A\| ≥ A_min (Eq. 4.7) | `esim/shard.Shard.consensus`, `esim/network.quorum` |
| Local chains, Merkle roots anchored to the audit chain, inclusion proofs | `esim/chain.py`, `esim/crypto.py` |
| Network: 10–100 ms links, 1 Gbps, 0–2% drop; energy E = e_cpu·c + e_tx·b_tx + e_rx·b_rx (Eq. 4.8) | `esim/network.Network` |
| Health monitor: heartbeat timeout, reserve replacement | `esim/sim.Monitor` |
| Metrics (Table 4.3): TPS, latency mean/p95/p99, 150 ms misses, EE % (Eq. 4.9), fairness, precision/recall, recovery | `esim/metrics.py`, `experiments/analyze.py` |

## Modelling choices made in Phase II

The Phase I report left these open, so they were fixed here and are stated openly:

- **Wu (Eq. 4.1) was missing from the report.** It is implemented as
  `Wu = 0.4·S + 0.2·T + 0.2·C + 0.2·B`, where S = max NEWS2 sub-score / 3, T = largest 10-second change
  scaled per vital, C = (number of abnormal vitals − 1) / 2, and B = largest deviation from the patient's own
  learned baseline (3 SD). Each term is clipped to [0, 1]. Missing (< 3 valid sensors) or conflicting
  (< 3 sensors agree with the median) data gets Wu = 1.
- **Consensus timing.** The producer broadcasts the block, and every validator validates it and broadcasts
  a vote to all others, as in REDC, where all nodes broadcast. A block commits when the ⌈2|A|/3⌉-th vote
  reaches the producer, plus the time for each node to verify the n − 1 votes it receives (0.3 ms each),
  plus upload time at 1 Gbps. A node's link latency is its own fixed value drawn from 10–100 ms, with ±20% jitter.
- **REDC's ε-greedy block-interval tuner** is replaced by one batching rule used in every scenario
  (50 tx or 100 ms), so the comparison isolates sharding and urgency.
- **Run length.** The main scalability experiment uses the report's 30-minute runs. The other sweeps use 120 s
  runs (10 s warm-up), because their effects settle within seconds.
- **Ground truth** for "emergency" is the injected episode (including its 8 s onset ramp), so recall is
  measured against when a patient's emergency actually starts, not when the vitals first cross a threshold.
- **Reward vs reputation (fix found in Phase II).** REDC's per-block reward r = −(Energy + Latency) (Eq. 4.6)
  rotates block producers, so busy fast nodes build up the most negative reward. Using it for the epoch
  election pushed the fastest nodes out of emergency shards at every re-election, and emergency latency rose
  after each 300 s epoch. The two are now separate. Producer rotation uses R (reset each epoch). Election uses
  a reputation score that drops only for faults (crashed, timed out or missing a vote), which is the
  behaviour the report describes for "non-performing, timed-out" nodes.
- **Compact mode for small networks (fix found in Phase II).** Below 3 × min_shard_size (12) validators there
  are too few nodes for separate emergency and standard shards: one 6-node standard shard cannot carry
  500 tx/s. P then gives the fastest half of the validators the 2 emergency lanes, and spreads all validators
  over ⌊K/4⌋ standard shards for routine data (a validator may serve both).
- **Pipelined emergency lanes (fix found in Phase II).** An emergency lane starts the next block's vote
  without waiting for the previous one to finish (up to `pipeline_depth` = 4 blocks in flight, as in
  pipelined BFT protocols such as HotStuff). Without this, on small networks with slow links a reading
  waited ~45 ms for the previous block, which pushed it past 150 ms. Each block still needs its own 2/3 quorum.
- **Threshold θ = 0.4.** The θ sweep (0.4–0.8) showed 0.4 catches emergencies about a second earlier than
  0.6 with the same precision, so 0.4 is the default; 0.6 is still in the sweep.
- **"Clinically abnormal" emergency readings.** Each reading records whether its true vitals have any NEWS2
  sub-score ≥ 2. Readings labelled emergency but taken in the onset ramp, while vitals are still normal,
  cannot be told apart from normal data by any score built on the vitals; results report them separately.
- **Energy constants** (1e-4 J per sign/verify op, 5e-8 J per byte) are used only relatively, as EE % vs B0 (Eq. 4.9).

## Layout

```
demo/          demo page (pulsechain.html) and the script that builds it from the simulator
scripts/       setup, reproduce and demo scripts
esim/          simulator package (config, vitals, urgency, gateway, queues, crypto, chain, network, shard, sim, metrics)
tests/         pytest suite: one file per build phase
experiments/   run_experiments.py, analyze.py, demo.py
results/       CSVs, tables.md, figures/
RESULTS.md     findings
```

## License

[MIT](LICENSE)
