"""Shared Linux process enclosure for public-API responder and sparse-walk studies."""

import gzip
import hashlib
import json
import math
import os
import platform
import selectors
import subprocess
import sys
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.append(str(BASE))
import protocol as p  # noqa: E402


def mem():
    lines = Path("/proc/self/status").read_text().splitlines()
    wanted = {"VmRSS", "VmSize", "VmHWM"}
    return {k: int(v.split()[0]) for s in lines for k, _, v in [s.partition(":")] if k in wanted}


def clocks():
    return [time.perf_counter_ns(), time.process_time_ns()]


def delta(t):
    return [a - b for a, b in zip(clocks(), t, strict=True)]


def identity(arm):
    role = "local" if arm == "T" else "runtime"
    lock = json.loads((BASE / "wheels.lock").read_bytes())
    expected = {x["package"]: [x["version"], *x["payload"]] for x in lock if x["role"] == role}
    actual = p.installed("T" if arm == "T" else "E")
    p.need(expected == actual, "wrong installed payload")
    return actual


def header(cpu, arm):
    return {
        "cpu": cpu,
        "guard": p.proof(cpu),
        "negative_cap": p.negative_cap(),
        "packages": identity(arm),
        "memory_kib": mem(),
        "usage": p.usage(),
    }


def provenance(files):
    paths = [BASE / "protocol.py", BASE / "wheels.lock", Path(__file__), *files]
    return {
        str(path.relative_to(BASE)): hashlib.sha256(path.read_bytes()).hexdigest() for path in paths
    }


def host():
    return {
        "guest_core_map": topology(),
        "kernel": platform.release(),
        "python": platform.python_version(),
        "machine": platform.machine(),
        "tick_hz": os.sysconf("SC_CLK_TCK"),
        "cpu_model": next(
            (
                s.split(":", 1)[1].strip()
                for s in Path("/proc/cpuinfo").read_text().splitlines()
                if s.startswith("model name")
            ),
            None,
        ),
        "perf_counter_resolution_s": time.get_clock_info("perf_counter").resolution,
        "cgroup_cpu_max": (
            Path("/sys/fs/cgroup/cpu.max").read_text().strip()
            if Path("/sys/fs/cgroup/cpu.max").is_file()
            else None
        ),
    }


class Child:
    def __init__(self, exe, script, cpu, args, home):
        home.mkdir()
        self.proc = subprocess.Popen(  # noqa: S603 - explicit local venv, no shell
            [str(Path(exe).absolute()), "-s", str(script), str(cpu), *map(str, args)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            cwd=home,
            env={
                "HOME": str(home),
                "TMPDIR": str(home),
                "PATH": os.defpath,
                "LANG": "C.UTF-8",
                "PYTHONNOUSERSITE": "1",
                "PYTHONDONTWRITEBYTECODE": "1",
                "PYTHONHASHSEED": "0",
            },
            preexec_fn=lambda: p.limit(cpu),
        )

    def read(self, timeout=90):
        # Children emit exactly one line per command; no queued buffered second line.
        with selectors.DefaultSelector() as sel:
            sel.register(self.proc.stdout, selectors.EVENT_READ)
            p.need(sel.select(timeout), "worker phase exceeded watchdog")
        return p.line(self.proc.stdout)

    def cmd(self, obj, timeout=90):
        self.proc.stdin.write(p.pack(obj) + "\n")
        self.proc.stdin.flush()
        return self.read(timeout)

    def clean(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=4)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        self.proc.stdin.close()
        self.proc.stdout.close()

    def stop(self):
        out = self.cmd("stop")
        p.need(self.proc.wait(timeout=8) == 0, "worker exit")
        return out


def topology():
    result = {}
    for block in Path("/proc/cpuinfo").read_text().split("\n\n"):
        v = {
            k.strip(): x.strip()
            for row in block.splitlines()
            for k, sep, x in [row.partition(":")]
            if sep
        }
        if all(key in v for key in ("processor", "physical id", "core id")):
            result[int(v["processor"])] = (int(v["physical id"]), int(v["core id"]))
    return result


def cpu_args(args):
    allowed = sorted(os.sched_getaffinity(0))
    top = topology()
    uniq = {}
    for cpu in allowed:
        if cpu in top:
            uniq.setdefault(top[cpu], cpu)
    selected = list(map(int, args.cpus.split(","))) if args.cpus else list(uniq.values())[:3]
    p.need(
        all(cpu in top for cpu in selected) and len({top[cpu] for cpu in selected}) == 3,
        "three distinct guest-reported cores required",
    )
    p.need(
        len(set(selected)) == len(selected) == 3 and set(selected) <= set(allowed),
        "three distinct allowed CPUs",
    )
    p.limit(selected[2])
    return selected


def ticks2(cpus):
    return [p.ticks(c) for c in cpus]


def tick_delta(before, after):
    return [[b - a for a, b in zip(x, y, strict=True)] for x, y in zip(before, after, strict=True)]


def write_raw(path, obj):
    if Path(path).suffix == ".json":
        with Path(path).open("x") as f:
            json.dump(obj, f, sort_keys=True, indent=1)
            f.write("\n")
        return
    with (
        Path(path).open("xb") as f,
        gzip.GzipFile(fileobj=f, filename="", mode="wb", mtime=0, compresslevel=1) as g,
    ):
        g.write((p.pack(obj) + "\n").encode())


def load_raw(path):
    if Path(path).suffix == ".json":
        return json.loads(Path(path).read_bytes())
    with gzip.open(path, "rt") as f:
        return json.load(f)


def quantile(values, q=0.95):
    return sorted(values)[math.ceil(q * len(values)) - 1] if values else None


def guard(g, cpu):
    p.need(
        g["cpu"] == cpu and g["threads"] >= 1 and g["as_bytes"] == [p.CAP, p.CAP],
        "constraint evidence",
    )


def header_check(h, cpu, arm):
    guard(h["guard"], cpu)
    role = "local" if arm == "T" else "runtime"
    lock = json.loads((BASE / "wheels.lock").read_bytes())
    want = {x["package"]: [x["version"], *x["payload"]] for x in lock if x["role"] == role}
    p.need(
        h["negative_cap"] == "ENOMEM" and h["packages"] == want, "negative cap / package identity"
    )


class ResourceSeries:
    """Bound every observation and check each cumulative source against itself."""

    def __init__(self):
        self.last = (0, 0, 0)

    def observe(self, snap, memory="kib", usage="usage"):
        k = snap[memory]
        u = snap[usage]
        cap_kib = p.CAP // 1024
        p.need(
            set(k) == {"VmRSS", "VmSize", "VmHWM"}
            and all(type(x) is int and 0 < x <= cap_kib for x in k.values()),
            "invalid resident/virtual/high-water observation",
        )
        p.need(
            len(u) == 2 and type(u[0]) is type(u[1]) is int and u[0] > 0 and 0 < u[1] <= cap_kib,
            "invalid cumulative CPU/peak",
        )
        now = (k["VmHWM"], u[0], u[1])
        p.need(
            all(b >= a for a, b in zip(self.last, now, strict=True)),
            "nonmonotone per-process HWM/CPU/peak",
        )
        self.last = now


def check_common_resources(data):
    cpus = data["cpus"]
    top = {int(k): tuple(v) for k, v in data["host"]["guest_core_map"].items()}
    p.need(len({top[c] for c in cpus}) == 3, "overlapping cores")
    series = ResourceSeries()
    series.observe(data["controller_start"])
    series.observe(data["controller_end"])
