"""Disposable, fixed work pressure. Samples only test-owned processes."""

import json, os, sys, subprocess as sp, time, threading, statistics
from pathlib import Path
import psutil

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.resources import Mode, bounded, flags

mode = sys.argv[1]
api = psutil.Process(int(sys.argv[2]))
policy = Mode(mode=mode, encode=3, inference=3, parallel=2) if mode != "baseline" else None
count = policy.effective()[2] if policy else 2
media = Path(__file__).resolve().parents[1] / "frontend/src/showcase/media/orbit0.mp4"
args = [
    "-nostdin",
    "-loglevel",
    "error",
    "-stream_loop",
    "-1",
    "-i",
    str(media),
    "-vf",
    "scale=1920:1080,eq=saturation=1.15",
    "-t",
    "120",
    "-an",
    "-c:v",
    "libx264",
    "-preset",
    "fast",
    "-crf",
    "20",
    "-f",
    "null",
    "-",
]
children = []
try:
    for _ in range(count):
        child = sp.Popen(
            [os.environ["FFMPEG"], *(bounded(args, policy) if policy else args)],
            stdout=sp.DEVNULL,
            creationflags=flags(policy) if policy else 0,
        )
        children.append(child)
    procs = [psutil.Process(c.pid) for c in children]
    time.sleep(0.45)
    for p in [*procs, api]:
        p.cpu_percent()
    psutil.cpu_percent()
    disk = psutil.disk_io_counters()
    samples = []
    start = time.perf_counter()
    print("ready", flush=True)
    while time.perf_counter() - start < 4:
        time.sleep(0.25)
        samples.append(
            dict(
                cpu=psutil.cpu_percent(),
                ffCpu=sum(p.cpu_percent() for p in procs),
                apiCpu=api.cpu_percent(),
                ffThreads=sum(p.num_threads() for p in procs),
                ffMiB=sum(p.memory_info().rss for p in procs) / 2**20,
                memory=psutil.virtual_memory().percent,
                apiThreads=api.num_threads(),
            )
        )
    report = {k: round(statistics.median(s[k] for s in samples), 2) for k in samples[0]}
    d = psutil.disk_io_counters()
    report.update(
        diskMBs=round(
            (d.read_bytes + d.write_bytes - disk.read_bytes - disk.write_bytes)
            / 1e6
            / (time.perf_counter() - start),
            2,
        ),
        encoders=count,
    )
    assert all(c.poll() is None for c in children)
    print(json.dumps(report), flush=True)
finally:
    for c in children:
        if c.poll() is None:
            c.terminate()
        c.wait()
