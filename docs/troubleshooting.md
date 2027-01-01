# Troubleshooting

Start with the [one-process localhost GET](../README.md#1-zero-setup-local-loopback-demo-copy--run). It uses a numeric OID and a read-only SNMPv2c responder on an OS-assigned UDP port. If it prints `trishul-sim`, the installed manager and simulator can exchange packets without a MIB, elevated privileges or a real device.

| Symptom | What to check |
|---|---|
| The CLI shows the wrong version or different commands | Run `python -m trishul_snmp version` in the intended virtual environment and compare with `trishul-snmp version`. A separate Rust executable can also be named `tsnmp`. A source build marked 0.7.4 is not evidence of a published release. |
| GET times out | Start with one numeric OID; verify the configured host, UDP port, protocol and credentials for an agent you control. A timeout means **no matching response before the deadline**, not proof that the host is down. The built-in responder answers v2c only; open it **and** run its serve loop. |
| A response arrives but the value is missing | Inspect `response.error_status`, `error_index` and the varbind's `value_type`. For the built-in responder a recognized object with an absent instance gives `noSuchInstance`; an unknown object gives `noSuchObject`. For a scalar, check the instance suffix (usually `.0`). These are replies, not timeouts. |
| Numeric queries work; symbolic names fail | Load compiled module JSON, not raw MIB source. Check `MODULE::symbol` and its numeric suffix using `trishul-snmp translate --bundle PATH TARGET` offline. If a lazy lookup fails to read a module, correct the artifact and retry. An unknown module can require checking the entire directory. |
| A trap seems to have disappeared | Trap send is not an acknowledgment. For local diagnosis restrict the listener to loopback, select the correct protocol, port and community allowlist or configured USM user. On either Python listener, `udp_queue_drops` counts application-queue overflow; `drop_counts` breaks down rejected dequeued datagrams. Neither measures network loss. Only v2c/v3 informs receive acknowledgments. |
| Privacy support is missing | Install `python -m pip install "trishul-snmp[v3]"` in the same environment (for a checkout, `python -m pip install ".[v3]"`). Authentication without privacy works in the base package. Single-DES is unsupported even with the extra. |

The [CLI reference](cli.md) covers flags and exit codes. The [configuration reference](configuration.md) distinguishes pool defaults, per-request options, listener allowlists and timeout/retry settings. For a report, include the installed version, operation, numeric OID and error class; redact communities, passphrases and captured payloads.
