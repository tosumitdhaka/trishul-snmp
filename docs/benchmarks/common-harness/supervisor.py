"""Bounded, nonblocking child supervision; never retain or print raw diagnostics."""

import json
import os
import select
import subprocess
import time
from collections import Counter

from contract import digest, need, pack


class Diagnostics:
    def __init__(self):
        self.size = 0
        self.count = Counter()
        self.tail = b""
        self.level = 0
        self.pending = False

    def feed(self, data):
        self.size += len(data)
        parts = data.split(b"\n")
        for i, part in enumerate(parts):
            lower = self.tail + part.lower()
            self.pending = self.pending or bool(part)
            if any(
                p in lower for p in (b"never retrieved", b"exception in callback", b"unhandled")
            ):
                self.level = 3
            elif b"traceback" in lower or b"error" in lower:
                self.level = max(self.level, 2)
            elif b"warning" in lower:
                self.level = max(self.level, 1)
            self.tail = lower[-32:]
            if i < len(parts) - 1:
                self.finish_line()

    def finish_line(self):
        category = (
            ("diagnostic", "warning", "error", "unhandled")[self.level] if self.pending else "blank"
        )
        self.count[category] += 1
        self.tail = b""
        self.pending = False
        self.level = 0

    def result(self):
        if self.pending:
            self.finish_line()
        counts = dict(self.count)
        return {
            "bytes": self.size,
            "lines": sum(counts.values()),
            "categories": counts,
            "category_sha256": digest(counts),
        }


def valid_diag(d):
    return (
        set(d) == {"bytes", "lines", "categories", "category_sha256"}
        and type(d["bytes"]) is int
        and type(d["lines"]) is int
        and 0 <= d["lines"] <= d["bytes"]
        and bool(d["bytes"]) == bool(d["lines"])
        and set(d["categories"]) <= {"diagnostic", "warning", "error", "unhandled", "blank"}
        and all(type(i) is int and i > 0 for i in d["categories"].values())
        and sum(d["categories"].values()) == d["lines"]
        and d["category_sha256"] == digest(d["categories"])
    )


class Pipes:
    def __init__(self):
        self.active = {}

    def register(self, p):
        for f in (p.stdin, p.stdout, p.stderr):
            os.set_blocking(f.fileno(), False)
        self.active[p] = [bytearray(), Diagnostics(), {p.stdout, p.stderr}]

    def pump(self, deadline, writable=()):
        remain = deadline - time.monotonic()
        if remain <= 0:
            raise TimeoutError("child deadline")
        lookup = {f: (p, s) for p, s in self.active.items() for f in s[2]}
        if not lookup and not writable:
            return []
        ready, free, _ = select.select(list(lookup), writable, [], remain)
        if not ready and not free:
            raise TimeoutError("child deadline")
        for f in ready:
            p, s = lookup[f]
            chunk = os.read(f.fileno(), 65536)
            if not chunk:
                s[2].discard(f)
            elif f is p.stderr:
                s[1].feed(chunk)
            else:
                s[0].extend(chunk)
                need(len(s[0]) <= 16 * (1 << 20), "oversized protocol record")
        return free

    def send(self, p, x):
        raw = memoryview((pack(x) + "\n").encode())
        deadline = time.monotonic() + 60
        while raw:
            if self.pump(deadline, [p.stdin]):
                raw = raw[os.write(p.stdin.fileno(), raw[:65536]) :]

    def read(self, p):
        deadline = time.monotonic() + 60
        buf, _, fds = self.active[p]
        while b"\n" not in buf:
            need(p.stdout in fds, "child exited")
            self.pump(deadline)
        idx = buf.index(10)
        line = bytes(buf[:idx])
        del buf[: idx + 1]
        return json.loads(line)

    def wait(self, p, seconds):
        deadline = time.monotonic() + seconds
        while self.active[p][2]:
            self.pump(deadline)
        return p.wait(timeout=max(0.001, deadline - time.monotonic()))

    def finish(self, p):
        p.stdin.close()
        try:
            self.wait(p, 2)
        except (TimeoutError, ValueError, subprocess.TimeoutExpired):
            p.kill()
            self.wait(p, 2)
        finally:
            s = self.active.pop(p)
            p.stdout.close()
            p.stderr.close()
        return s[1].result()
