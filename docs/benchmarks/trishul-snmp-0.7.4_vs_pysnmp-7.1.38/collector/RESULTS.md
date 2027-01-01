# Measured bounded-collector results

Two CPU-swapped placements; six fresh application processes per placement. Thirty seconds per measured phase; both modes keep the listener open. Values below are medians of three trial statistics per arm and placement, not a percentile of a pool of all samples.

| Placement / mode | Poll p50 T / E (µs) | Poll p95 T / E (µs) | Poll process CPU p95 T / E (µs) | Process CPU T / E (ms/30 s) | Trap delivery p95 T / E (µs) |
|---|---:|---:|---:|---:|---:|
| 1 isolated | 1001.3 / 3108.7 | 3625.0 / 6513.9 | 1810.2 / 6042.0 | 312.3 / 1147.0 | N/A |
| 1 mixed | 1081.8 / 2815.8 | 2788.9 / 7156.4 | 1664.6 / 6913.4 | 337.6 / 1147.8 | 2368.7 / 9129.7 |
| 2 isolated | 901.7 / 2268.9 | 2150.9 / 4548.8 | 1120.2 / 3811.1 | 253.6 / 834.9 | N/A |
| 2 mixed | 869.5 / 2591.4 | 2718.9 / 7142.7 | 1517.3 / 6136.1 | 338.2 / 1078.3 | 2370.9 / 8244.1 |

### Was the offered work delivered?

Across measured windows, 7,200 GETs scheduled, 7,200 received and replied to on the peer, 7,200 typed results verified; 1,440 trap datagrams sent, 1,440 typed public deliveries. Missing / duplicate / out-of-order: 0 / 0 / 0. Warm-ups are excluded. E exposes no T-equivalent application drop counter; this is actual end-to-end delivery at the offered rate, not proof of loss immunity.

| Arm / mode | GETs completed after next deadline | Dispatch lag p95 range (µs) | RSS sample max range (KiB) | Start→end RSS delta range (KiB) |
|---|---:|---:|---:|---:|
| T isolated | 0 / 1800 | 1324.2–2487.7 | 24324–24504 | 24–168 |
| T mixed | 1 / 1800 | 1454.2–2841.1 | 24440–24484 | 116–280 |
| E isolated | 0 / 1800 | 1904.8–2322.3 | 31196–31536 | 108–400 |
| E mixed | 0 / 1800 | 2219.7–2629.4 | 31308–31484 | 164–512 |

### Cross-build and same-build spread

Each interval below is the range of the three adjacent T/E trial ratios for poll p95; each control is the later/earlier ratio of adjacent same-build trials. Numbers below 1 mean a smaller measurement for the numerator. The controls reuse trials and are descriptive, not statistical bounds.

| Placement / mode | T/E paired p95 range | T/T control | E/E control |
|---|---:|---:|---:|
| 1 isolated | 0.282–0.788 | 0.633 | 1.416 |
| 1 mixed | 0.385–0.461 | 0.692 | 1.222 |
| 2 isolated | 0.394–0.473 | 0.889 | 1.517 |
| 2 mixed | 0.326–0.398 | 0.759 | 1.137 |

### Adding bursts to the same process

Within-worker mixed/isolated ratios below are the median of three ratios per arm and placement. Phase order reverses across placements. These ratios are not interchangeable with the interleaved T/E ratios.

| Placement / arm | Poll p95 mixed/isolated | Window CPU mixed/isolated | Delivery intervals overlapping a poll |
|---|---:|---:|---:|
| 1 T | 1.095 | 1.051 | 320 / 360 |
| 1 E | 1.343 | 1.155 | 342 / 360 |
| 2 T | 1.092 | 1.060 | 308 / 360 |
| 2 E | 1.441 | 1.268 | 324 / 360 |

Worker-core steal ranged 0.30–2.82%; peer-core steal 0.20–1.69%. Elapsed observed windows: 29993.6–30001.2 ms. Time-window RSS includes measurement buffers; a short trace cannot establish a leak or long-run steady-state memory. The loopback peer shares neither CPU nor address-space limit with the client. A 10 GET/s fixed ceiling is not throughput capacity.

See [method and reproduction](README.md), [raw evidence](full.json), [per-trial metrics](full.csv), and [paired summary](paired.csv).
