"""Sanity checks on the golden values themselves (spec §8.3 rules).

These pass today. Parser, simulator and fault-list tests compare their
results against the same values as those modules are written.
"""

from tests import c17_golden as g


def nand(a: int, b: int) -> int:
    return 1 - (a & b)


def test_counts_are_consistent():
    assert g.NUM_NETS == g.NUM_PIS + g.NUM_GATES
    assert sum(g.GATE_TYPES.values()) == g.NUM_GATES
    assert g.NUM_LINES == g.NUM_NETS + g.NUM_BRANCHES
    assert g.UNCOLLAPSED == 2 * g.NUM_LINES
    assert g.UNCOLLAPSED_SA0 + g.UNCOLLAPSED_SA1 == g.UNCOLLAPSED
    assert g.COLLAPSED_SA0 + g.COLLAPSED_SA1 == g.COLLAPSED


def test_fanout_and_branches_agree():
    assert len(g.FANOUT) == g.NUM_NETS
    stems = [n for n, f in g.FANOUT.items() if f > 1]
    assert stems == g.STEMS_WITH_BRANCHES
    assert sum(f for f in g.FANOUT.values() if f > 1) == g.NUM_BRANCHES


def test_depth_matches_levels():
    assert max(g.LEVELS.values()) == g.DEPTH
    assert all(g.LEVELS[pi] == 0 for pi in g.PIS)


def test_bench_text_matches_numbers():
    lines = [ln for ln in g.C17_BENCH.splitlines() if ln and not ln.startswith("#")]
    assert sum(ln.startswith("INPUT(") for ln in lines) == g.NUM_PIS
    assert sum(ln.startswith("OUTPUT(") for ln in lines) == g.NUM_POS
    assert sum("= NAND(" in ln for ln in lines) == g.NUM_GATES


def test_truth_table_is_complete_and_correct():
    assert len(g.TRUTH_TABLE) == 2**g.NUM_PIS
    for bits, out in g.TRUTH_TABLE.items():
        g1, g2, g3, g6, g7 = map(int, bits)
        g10, g11 = nand(g1, g3), nand(g3, g6)
        g16, g19 = nand(g2, g11), nand(g11, g7)
        assert out == f"{nand(g10, g16)}{nand(g16, g19)}", bits


def test_c17_path_fixture(c17_path, c17_golden_values):
    assert c17_path.read_text() == c17_golden_values.C17_BENCH
