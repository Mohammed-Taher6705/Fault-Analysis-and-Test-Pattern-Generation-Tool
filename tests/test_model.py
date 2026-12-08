import pytest

from fatag.model import (
    Circuit,
    Fault,
    FaultStatus,
    GateType,
    Logic,
    Net,
    NetlistError,
    Vector,
)


def test_net_fanout_counts_po_tap():
    net = Net(id=0, name="G3gat", driver=None, sinks=[(0, 1), (1, 0)], is_po=True)
    assert net.fanout == 3


def test_fault_rejects_bad_value():
    with pytest.raises(ValueError):
        Fault(id=0, line=0, stuck_at=2)


def test_vector_validation():
    assert Vector("10X01").is_complete is False
    assert str(Vector("10101")) == "10101"
    with pytest.raises(ValueError):
        Vector("10a01")


def test_circuit_depth():
    nets = [
        Net(id=0, name="a", driver=None, is_pi=True),
        Net(id=1, name="b", driver=0, level=1, is_po=True),
    ]
    c = Circuit(name="t", nets=nets, gates=[], pis=[0], pos=[1])
    assert c.depth == 1


def test_enums_and_errors():
    assert GateType("NAND") is GateType.NAND
    assert Logic.D != Logic.DBAR
    assert FaultStatus.ABORTED.value == "aborted"
    assert NetlistError("E02", 7, "missing '='").exit_code == 2
    assert NetlistError("E07", None, "loop").exit_code == 3
