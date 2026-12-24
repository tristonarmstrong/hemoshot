"""Runs the cases of a check, and keeps their memory small.

The memory limit of a systemd slice counts the file cache too. For normal memory, Linux frees some cache first. The GPU
driver does not wait for that: at the limit it refuses, and a window cannot open. That is no error of the program.
"""
import os, subprocess, time
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# The list of the GStreamer plugins. Without it, each case starts gst-plugin-scan, which needs 150 MB for a moment.
REGISTRY = os.path.join(ROOT, "build", "gst-registry.bin")
GB = 1024 ** 3


def no_gpu_memory(errors):
    """The words of wgpu for a window that got no GPU memory."""
    return "wgpuSurfaceConfigure" in errors and "Not enough memory left" in errors


def room():
    """The bytes that this program can use before a memory limit, with 4 GB of the computer left for the other programs."""
    with open("/proc/meminfo") as f: least = int(next(l for l in f if l.startswith("MemAvailable")).split()[1]) * 1024 - 4 * GB
    with open("/proc/self/cgroup") as f: group = "/sys/fs/cgroup" + f.read().strip().partition("::")[2]
    while group.startswith("/sys/fs/cgroup/"):
        try: limit, used = (open(f"{group}/memory.{n}").read().strip() for n in ("max", "current"))
        except OSError: limit = "max"
        if limit != "max": least = min(least, int(limit) - int(used))
        group = os.path.dirname(group)
    return least


def run_cases(names, run):
    """`run` gives True, False, or None for a case without GPU memory. Such a case gets three more tries, alone. Gives the exit status."""
    os.environ["GST_REGISTRY"] = REGISTRY
    subprocess.run(["gst-inspect-1.0", "fakesink"], capture_output=True)
    names = list(names)
    # One case needs 0.5 GB.
    with ThreadPoolExecutor(2 if room() >= 1.5 * GB else 1) as pool: results = dict(zip(names, pool.map(run, names)))
    for name in names:
        for _ in range(3):
            if results[name] is None: time.sleep(2); results[name] = run(name)
    good, missing = sum(r is True for r in results.values()), sum(r is None for r in results.values())
    print(f"{good} of {len(names)} checks passed" + (f", {missing} not run: no GPU memory" if missing else ""))
    return 0 if good == len(names) else 1
