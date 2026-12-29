| Requirement (report §4.1) | Result | Evidence |
|---|---|---|
| Response time: emergencies final in ≤150 ms | **PASS** | P misses for data routed as emergency by validator count (10: 0.0%, 25: 0.0%, 50: 0.0%, 100: 0.0%, 150: 0.0%, 200: 0.0%); for readings whose vitals are clinically abnormal (NEWS2 sub-score ≥ 2): 0.0%–0.0%; all labelled emergency readings incl. the 8% taken in the onset ramp while vitals were still normal: 4.2%–5.3% (B0: 76%–100%) |
| Scalability: no deterioration 10→200 validators | **PASS** | P throughput 500–500 of 500 tx/s (below 95% at: none); emergency p95 128–175 ms; B0 throughput falls to 264 tx/s |
| Efficiency: standard data as power-efficient as REDC | **PASS** | P standard energy per tx is 0.10–0.46× B0's |
| Efficiency (total energy per tx vs B0) | **PASS** | P/B0 = 0.16–0.83 → EE 17–84% |
| Fairness: standard data not excessively delayed | **PASS** | P longest standard queue wait 321–370 ms; standard p95 is 1.08–1.15× sharding-only (B1) |
| Detection efficacy at default θ = 0.4 | **PASS** | precision 0.73, recall 0.92, share routed urgent 4.8% |
| Resilience: failed nodes detected and replaced | **PASS** | 10% crashed: recovers in 2.6 s avg (0/10 never); 20% crashed: recovers in 3.1 s avg (0/10 never); 34% crashed: recovers in 3.0 s avg (0/10 never) |
| Security + repeatability (fraud/replay/tamper rejected, <1/3 faulty tolerated, same seed = same result) | **PASS** | 37 passed in 2.15s |
| Transparency: decisions follow defined rules | **PASS** | Wu, REI, election and 2/3 commit are fixed formulas (no trained model) |
