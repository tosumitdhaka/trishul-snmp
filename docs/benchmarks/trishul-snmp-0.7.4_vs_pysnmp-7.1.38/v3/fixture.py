"""Net-SNMP is the authority. Count only message-level categories; do not store packets."""

import contextlib
import os
import socket
import subprocess
import time
from pathlib import Path

from design import AUTH, CAP, HOST, LOCK, PRIV, USER, VALUE, inherited_guard, need, sha


def udp():
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind((HOST, 0))
    return sock


def outer_level(blob):
    # Minimal envelope reader for our normal local v3 exchanges only. Never opens a scoped PDU.
    def field(pos, tag):
        need(blob[pos] == tag, "v3 header tag")
        n = blob[pos + 1]
        start = pos + 2
        if n >= 128:
            nbytes = n - 128
            need(1 <= nbytes <= 3, "unexpected header length")
            n = int.from_bytes(blob[start : start + nbytes], "big")
            start += nbytes
        need(start + n <= len(blob), "short outer message")
        return start, start + n

    start, end = field(0, 48)
    need(end == len(blob), "outer message")
    v, p = field(start, 2)
    need(blob[v:p] == b"\x03", "not SNMPv3")
    h, _ = field(p, 48)
    _, h = field(h, 2)
    _, h = field(h, 2)
    a, b = field(h, 4)
    need(b - a == 1 and blob[a] in (0, 1, 3, 4, 5, 7), "normal message flags")
    return blob[a] & 3


def proc_status(pid, cpu):
    base = Path("/proc") / str(pid)
    lines = (base / "status").read_text().splitlines()
    rss = int(next(x for x in lines if x.startswith("VmHWM:")).split()[1])
    limit = next(
        s for s in (base / "limits").read_text().splitlines() if s.startswith("Max address space")
    ).split()[-3:-1]
    threads = list((base / "task").iterdir())
    need(
        [int(x) for x in limit] == [CAP, CAP]
        and all(os.sched_getaffinity(int(x.name)) == {cpu} for x in threads),
        "fixture bounds",
    )
    return {"cpu": cpu, "as_bytes": [CAP, CAP], "threads": len(threads), "rss_hwm_kib": rss}


def held_udp(pid, port):
    target = f"0100007F:{port:04X}"
    fds = set()
    for path in Path(f"/proc/{pid}/fd").iterdir():
        try:
            fds.add(os.readlink(path))
        except FileNotFoundError:
            continue
    return any(
        row[1] == target and f"socket:[{row[9]}]" in fds
        for row in [x.split() for x in Path("/proc/net/udp").read_text().splitlines()[1:]]
    )


def check_files(root):
    for row in LOCK["fixture"]:
        need(sha(root / row["path"]) == row["sha256"], "Net-SNMP fixture digest")


@contextlib.contextmanager
def authority(root, home, mode, cpu):
    with udp() as sock:
        port = sock.getsockname()[1]
    need(1024 <= port <= 65535, "ephemeral port")
    engine = "loopbackv3"
    engine_id = "0x80001f8804" + engine.encode().hex()
    pdir = home / "persist"
    pdir.mkdir(mode=0o700)
    cfg = home / "snmpd.conf"
    level = "priv" if mode == "authPriv" else "auth"
    private = f' AES-128 "{PRIV}"' if mode == "authPriv" else ""
    cfg.write_text(
        f"agentaddress udp:{HOST}:{port}\nengineID {engine}\n"
        f'createUser -e {engine_id} {USER} SHA-256 "{AUTH}"{private}\n'
        f"rouser {USER} {level} .1.3.6.1.2.1.1.6\n"
        f"sysLocation {VALUE.decode()}\n"
    )
    cfg.chmod(0o600)
    env = {
        "PATH": "/usr/bin:/bin",
        "HOME": str(home),
        "LC_ALL": "C",
        "MIBS": "",
        "SNMP_PERSISTENT_DIR": str(pdir),
        "SNMPCONFPATH": str(home),
        "LD_LIBRARY_PATH": str(root / "usr/lib/x86_64-linux-gnu"),
    }
    with subprocess.Popen(
        [root / "usr/sbin/snmpd", "-f", "-C", "-c", cfg, "-p", home / "pid", "-Ln"],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        cwd=home,
        env=env,
        preexec_fn=lambda: inherited_guard(cpu),
    ) as proc:
        try:
            end = time.monotonic() + 6
            while time.monotonic() < end:
                need(proc.poll() is None, "snmpd exited during setup")
                if held_udp(proc.pid, port):
                    break
                time.sleep(0.025)
            else:
                raise ValueError("snmpd did not own loopback socket")
            guard = proc_status(proc.pid, cpu)
            loaded = {
                s.split()[-1]
                for s in Path(f"/proc/{proc.pid}/maps").read_text().splitlines()
                if "/" in s
            }
            expected = [
                r["path"]
                for r in LOCK["fixture"]
                if "libnetsnmp" in r["path"]
                and any(n in r["path"] for n in ("agent.", "mibs.", "libnetsnmp."))
            ]
            for name in expected:
                need(str(root / name) in loaded, "fixture shared library provenance")
            yield proc, port, guard
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
