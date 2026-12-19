"""D-algorithm search with backtracking: detected / undetectable / aborted."""

from fatag.dalg import DAlgState
from fatag.faults import build_fault_list, evaluated_fault_list, fault_label
from fatag.faultsim import fault_simulate
from fatag.model import FaultList, FaultStatus, Vector
from fatag.parser import parse_bench
from tests.test_dalg_state import c17  # noqa: F401

# b fans out to both NORs. Driving only one path always conflicts:
# the other NOR then sees D on b and can never be 1 (the non-controlling
# value NAND g2 needs). The test needs both paths at once (b=1, a=c=0).
TWO_PATHS = """\
INPUT(a)
INPUT(b)
INPUT(c)
OUTPUT(g2)
g0 = NOR(c, b)
g1 = NOR(b, a)
g2 = NAND(g1, g0)
"""

# y = a AND (NOT a) is always 0, so y stuck-at-0 has no test.
REDUNDANT = """\
INPUT(a)
OUTPUT(y)
n = NOT(a)
y = AND(a, n)
"""


def fault_named(circuit, label):
    for fault in build_fault_list(circuit).faults:
        if fault_label(fault, circuit) == label:
            return fault
    raise KeyError(label)


def test_backtrack_finds_two_path_test():
    c = parse_bench(TWO_PATHS, "two_paths")
    s = DAlgState(c, fault_named(c, "b SA0"))
    assert s.search(backtrack_limit=1000) is FaultStatus.DETECTED
    assert s.backtracks == 1  # first try (one path) failed
    assert s.test_cube() == Vector("010")


def test_backtrack_limit_aborts():
    c = parse_bench(TWO_PATHS, "two_paths")
    s = DAlgState(c, fault_named(c, "b SA0"))
    assert s.search(backtrack_limit=0) is FaultStatus.ABORTED


def test_redundant_fault_is_undetectable():
    c = parse_bench(REDUNDANT, "redundant")
    s = DAlgState(c, fault_named(c, "y SA0"))
    assert s.search(backtrack_limit=1000) is FaultStatus.UNDETECTABLE


def test_every_c17_fault_detected_and_confirmed(c17):
    for fault in evaluated_fault_list(c17, "equiv").faults:
        s = DAlgState(c17, fault)
        assert s.search(backtrack_limit=1000) is FaultStatus.DETECTED, fault
        vec = Vector(s.test_cube().bits.replace("X", "1"))
        one = FaultList(faults=[fault], collapsed=False)
        assert fault_simulate(c17, one, [vec])[fault.id] == [0], fault