"""按 API 进程可见的容量建议站点档位。管理员决定是否采用。"""

import os
from pathlib import Path

WORKERS = {"A": 1, "B": 2, "C": 8}


def recommend(cores, memory_mib):
    profile = None
    if cores is not None and memory_mib is not None:
        for candidate, cpu, memory in (("C", 8, 16384), ("B", 2, 4096), ("A", 2, 2048)):
            if cores >= cpu and memory_mib >= memory:
                profile = candidate
                break
    return {
        "cpu_cores": cores,
        "memory_mib": memory_mib,
        "resource_profile": profile,
        "worker_limit": WORKERS.get(profile),
    }


def constrain(cores, memory_mib, root):
    def read(name):
        try:
            return (root / name).read_text(encoding="ascii").split()
        except (OSError, UnicodeError):
            return []

    quota = read("cpu.max")
    if not quota or quota[0] == "max":
        quota = read("cpu/cpu.cfs_quota_us") + read("cpu/cpu.cfs_period_us")
    if cores is not None and len(quota) == 2 and all(x.isdecimal() and int(x) for x in quota):
        cores = min(cores, int(quota[0]) // int(quota[1]))
    for name in ("memory.max", "memory/memory.limit_in_bytes"):
        value = read(name)
        if memory_mib is not None and len(value) == 1 and value[0].isdecimal():
            memory_mib = min(memory_mib, int(value[0]) // 1024**2)
    return cores, memory_mib


def detect():
    try:
        pages, size = os.sysconf("SC_PHYS_PAGES"), os.sysconf("SC_PAGE_SIZE")
        memory = pages * size // 1024**2 if min(pages, size) > 0 else None
    except (OSError, ValueError, AttributeError):
        memory = None
    return recommend(*constrain(os.process_cpu_count(), memory, Path("/sys/fs/cgroup")))
