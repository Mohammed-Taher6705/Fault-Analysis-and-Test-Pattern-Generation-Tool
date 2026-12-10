"""Five-valued algebra 0/1/X/D/D̄ for the D-algorithm (spec §2).

Every value is a (good circuit, faulty circuit) pair:

    value   good  faulty
      0      0      0
      1      1      1
      X      X      X
      D      1      0
      D̄      0      1

A gate is evaluated by running the three-valued gate on the good values
and on the faulty values separately, then naming the resulting pair.
Pairs with an X on either side (e.g. good X, faulty 0) become X, as in
the standard D-calculus. Unlike sim2/sim3 this works on one value at a
time, because the D-algorithm decides one line at a time.
"""

from __future__ import annotations

from fatag.model import GateType, Logic
from fatag.sim3 import eval_gate3

ZERO, ONE, X, D, DBAR = Logic.ZERO, Logic.ONE, Logic.X, Logic.D, Logic.DBAR

GOOD = {ZERO: ZERO, ONE: ONE, X: X, D: ONE, DBAR: ZERO}
FAULTY = {ZERO: ZERO, ONE: ONE, X: X, D: ZERO, DBAR: ONE}
PAIR_TO_VALUE = {(ZERO, ZERO): ZERO, (ONE, ONE): ONE, (ONE, ZERO): D, (ZERO, ONE): DBAR}

# A single 0/1/X value as one-pattern two-rail ints: (can be 0, can be 1)
_TO_RAILS = {ZERO: (1, 0), ONE: (0, 1), X: (1, 1)}
_FROM_RAILS = {rails: value for value, rails in _TO_RAILS.items()}


def eval_gate3_scalar(gate_type: GateType, inputs: list[Logic]) -> Logic:
    """One gate, one pattern, values 0/1/X only (reuses sim3)."""
    rails = eval_gate3(gate_type, [_TO_RAILS[v] for v in inputs])
    return _FROM_RAILS[rails]


def eval_gate5(gate_type: GateType, inputs: list[Logic]) -> Logic:
    """Output of one gate in the five-valued algebra."""
    good = eval_gate3_scalar(gate_type, [GOOD[v] for v in inputs])
    faulty = eval_gate3_scalar(gate_type, [FAULTY[v] for v in inputs])
    return PAIR_TO_VALUE.get((good, faulty), X)


SYMBOL = {ZERO: "0", ONE: "1", X: "X", D: "D", DBAR: "D'"}


def format_table(gate_type: GateType) -> str:
    """Two-input table as text, e.g. for the report or for checking by eye."""
    order = [ZERO, ONE, X, D, DBAR]
    rows = [f"{gate_type.value:>5} | " + " ".join(f"{SYMBOL[b]:>2}" for b in order)]
    rows.append("-" * len(rows[0]))
    for a in order:
        outs = " ".join(f"{SYMBOL[eval_gate5(gate_type, [a, b])]:>2}" for b in order)
        rows.append(f"{SYMBOL[a]:>5} | {outs}")
    return "\n".join(rows)
