"""Run one balanced partition of all collected pytest files."""
from collections import Counter
from pathlib import Path
import subprocess
import sys


def partition(counts, total):
    if not 1 <= total <= len(counts):
        raise ValueError("invalid partition count")
    batches = [[] for _ in range(total)]
    for path in sorted(counts, key=lambda p: (-counts[p], p)):
        min(batches, key=lambda b: sum(counts[p] for p in b)).append(path)
    assert Counter(path for batch in batches for path in batch) == Counter(counts.keys())
    return batches


if __name__ == "__main__":
    index, total = map(int, sys.argv[1:])
    if not 0 <= index < total:
        raise ValueError("invalid partition index")
    cmd = [sys.executable, "-m", "pytest"]
    collect = subprocess.run([*cmd, "--collect-only", "-q"], capture_output=True, text=True)
    if collect.returncode:
        print(collect.stdout, collect.stderr)
        raise SystemExit(collect.returncode)
    files = Counter(line.partition("::")[0] for line in collect.stdout.splitlines()
                    if "::" in line and Path(line.partition("::")[0]).is_file())
    if f"{sum(files.values())} tests collected" not in collect.stdout:
        raise RuntimeError("pytest collection and partition totals do not match")
    chosen = partition(files, total)[index]
    print(f"Shard {index + 1}/{total}: {sum(files[p] for p in chosen)} of {sum(files.values())} items", flush=True)
    raise SystemExit(subprocess.call([*cmd, "-q", "-rs", *sorted(chosen)]))
