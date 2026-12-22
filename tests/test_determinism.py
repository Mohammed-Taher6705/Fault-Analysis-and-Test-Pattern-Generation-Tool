"""Same seed twice -> identical results (checklist Step 4, spec §8).

Each run is its own process with a different PYTHONHASHSEED: Python
randomises str hashing per process, so a set or dict of names iterated in
hash order would make two runs differ. Runs inside one process can't see that.

Only faults decided by the backtrack limit are repeatable; a fault aborted
because the CPU --time-limit ran out depends on machine speed. These circuits
finish well inside the budget, so nothing is cut off by time.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

# Prints everything a report is built from, one item per line.
SNIPPET = """
import sys
from pathlib import Path
from fatag.atpg import RANDOM_PATTERNS, run_atpg
from fatag.model import Config
from fatag.parser import read_bench
path = Path(sys.argv[1])
config = Config(netlist=path, seed=int(sys.argv[2]))
r = run_atpg(config, read_bench(path), [], RANDOM_PATTERNS)
print(r.patterns_before_compaction)
for v in r.vectors:
    print(v.bits)
for fid in sorted(r.status):
    print(fid, r.status[fid].name, r.detected_by.get(fid))
"""


def run(name: str, seed: int, hash_seed: int) -> str:
    env = {**os.environ, "PYTHONHASHSEED": str(hash_seed)}
    netlist = ROOT / "benchmarks" / f"{name}.bench"
    done = subprocess.run(
        [sys.executable, "-c", SNIPPET, str(netlist), str(seed)],
        cwd=ROOT, env=env, check=True, capture_output=True, text=True,
    )
    return done.stdout


@pytest.mark.parametrize("name", ["c17", "c432", "c880"])
def test_same_seed_gives_identical_result(name):
    assert run(name, seed=1, hash_seed=1) == run(name, seed=1, hash_seed=2)


def test_other_seed_gives_other_vectors():
    assert run("c432", seed=1, hash_seed=1) != run("c432", seed=2, hash_seed=1)