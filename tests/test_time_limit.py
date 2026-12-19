"""--time-limit: one CPU budget for the whole ATPG run (spec §5.3, §9.3)."""

import itertools
import time
from pathlib import Path

from fatag.atpg import run_atpg
from fatag.dalg import DAlgState
from fatag.model import Config, FaultStatus
from fatag.parser import parse_bench
from tests.test_dalg_state import c17  # noqa: F401
from tests.test_search import TWO_PATHS, fault_named


def test_search_past_deadline_aborts():
    c = parse_bench(TWO_PATHS, "two_paths")
    s = DAlgState(c, fault_named(c, "b SA0"))
    # plenty of backtracks allowed, but the CPU deadline is already past
    assert s.search(backtrack_limit=1000, deadline=0.0) is FaultStatus.ABORTED


def test_spent_budget_aborts_every_open_fault(c17, monkeypatch):
    # A fake CPU clock that moves 1 s per reading. The real one is too coarse
    # on Windows (about 15.6 ms ticks), so c17 can finish before it moves.
    clock = itertools.count()
    monkeypatch.setattr(time, "process_time", lambda: float(next(clock)))
    r = run_atpg(Config(netlist=Path("c17.bench"), time_limit=0.5), c17, [])
    assert r.count(FaultStatus.ABORTED) == len(r.status) == 22
    assert r.vectors == []


def test_normal_budget_unchanged(c17):
    r = run_atpg(Config(netlist=Path("c17.bench")), c17, [])
    assert r.count(FaultStatus.DETECTED) == 22
    assert r.cpu_time < r.config.time_limit
