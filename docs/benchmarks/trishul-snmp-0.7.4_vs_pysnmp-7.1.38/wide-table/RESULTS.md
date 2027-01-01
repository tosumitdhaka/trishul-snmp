# Wide sparse table results

54 complete subtree traversals returned 441,648 validated mixed-type bindings in 30,420 requests. Every traversal matched its fixed typed digest, column totals, request cursors and outside-root stop sentinel. Warm GETs are excluded.

Times are per complete streamed subtree, including the identical type/value/digest consumer. Each arm/case has six observations (three per CPU-swapped placement). T = Trishul, D = PySNMP dispatcher, E = PySNMP engine; all use SNMPv2c with the same fixed responder.

| Operation | Arm | Bindings / requests | Median wall s | Wall min–max s | Median client CPU s | Median valid bindings/s | Max client RSS MiB |
|---|:---:|---:|---:|---:|---:|---:|---:|
| small-walk | T | 736 / 737 | 0.275 | 0.243–0.383 | 0.162 | 2,675 | 23.9 |
| small-walk | D | 736 / 737 | 0.835 | 0.643–0.930 | 0.671 | 881 | 30.2 |
| small-walk | E | 736 / 737 | 1.027 | 0.878–2.209 | 0.872 | 717 | 30.9 |
| small-bulkwalk | T | 736 / 30 | 0.033 | 0.027–0.035 | 0.021 | 22,231 | 23.9 |
| small-bulkwalk | D | 736 / 30 | 0.151 | 0.125–0.212 | 0.133 | 4,885 | 30.2 |
| small-bulkwalk | E | 736 / 30 | 0.137 | 0.117–0.187 | 0.124 | 5,372 | 30.9 |
| wide-bulkwalk | T | 23,064 / 923 | 0.996 | 0.853–1.107 | 0.623 | 23,175 | 23.9 |
| wide-bulkwalk | D | 23,064 / 923 | 4.229 | 3.441–4.793 | 3.739 | 5,455 | 30.2 |
| wide-bulkwalk | E | 23,064 / 923 | 4.181 | 3.797–4.920 | 3.783 | 5,516 | 31.0 |

## Controls and limits

Within-placement same-build wall-time ranges had a median max/min of 1.264× (maximum 2.242×). Sample-window guest CPU steal ranged 0.0–36.7%. These are local comparisons against one fixed instrumented responder, not WAN, parallel-column, or uninstrumented client performance. There is no large-table GETNEXT observation; six samples do not establish a tail-latency distribution.

See [manifest.json](manifest.json) for the independent row/type/count/termination contract, [summary.csv](summary.csv) for each observation, and [README.md](README.md) for the setup.
