# 0.7.3 issue-closure microbenchmark study

## Issues #56–#65 A/B/C Microbenchmark Comparison

Measured on CPython 3.11.2 (Linux x86_64) in isolated processes comparing (A) pre-change `main` baseline, (B) PR branch (`#56`–`#65`), and (C) `pysnmp 7.1.32` where applicable.

| Workload | Baseline main (A) | PR branch (B) | pysnmp 7.1.32 (C) | Speedup (B vs A) |
|---|---:|---:|---:|---:|
| 50-peer shared-credential `Ku` setup | 31.27 ms | **0.75 ms** | N/A | **41.9×** |
| Display hint MAC (`1x:`) | 2.80 µs | **1.48 µs** | N/A | **1.89×** |
| BER encode (20 varbinds) | 28.76 µs | **28.45 µs** | 274.66 µs | **1.01×** |
| BER decode (20 varbinds) | 46.21 µs | 47.63 µs | 1239.48 µs | 0.97× |
| USM HMAC-SHA1 verify (1500 B, single-shot `<= 4096 B`) | 3.11 µs | 3.16 µs | N/A | 0.98× |

Notes:
- BER encode on the PR branch is 9.65× faster than `pysnmp 7.1.32`, and BER decode is 26.0× faster than `pysnmp 7.1.32`.
- On `bytes` inputs, `trishul_snmp/wire/pdu.py` uses `decode_tlv()` on its hot loop (recovering the prior `decode_tlv_view()` overhead), while `decode_tlv_view()` remains exported from `trishul_snmp/wire/ber.py` as a public zero-copy `memoryview` API.
- `verify_auth_tag()` uses single-shot `hmac.digest()` with precomputed zero-padding for packets ≤ 4096 B (3.16 µs vs 2.96 µs local `hmac.new` copy baseline, 0.94×; improved from 3.41 µs) and switches to 3-slice `memoryview` updates for packets > 4096 B to avoid copying large frames.

---
