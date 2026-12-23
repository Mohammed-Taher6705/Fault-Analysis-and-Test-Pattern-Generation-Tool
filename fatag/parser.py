"""ISCAS .bench netlist parser (spec §5.1, §6).

Part 1, the tokenizer: cuts each line of a .bench file into tokens.
It knows nothing about gates or circuits; the grammar layer below it
(added in later steps) checks the token order and builds the Circuit.
"""

from __future__ import annotations

import re
from collections import deque
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from fatag.model import Circuit, Gate, GateType, Line, LineKind, Net, NetlistError

# ---------------------------------------------------------------------------
# Tokenizer
# ---------------------------------------------------------------------------

# One regex, three alternatives, tried left to right at the current position:
#   \s+                  whitespace: matched so we can skip it, never a token
#   (?P<name>...)        a NAME: net names and keywords, charset from §5.1
#   (?P<punct>[()=,])    one punctuation character
_TOKEN_RE = re.compile(r"\s+|(?P<name>[A-Za-z0-9_.\[\]$]+)|(?P<punct>[()=,])")

NAME = "NAME"  # token kind for words; punctuation uses its own character


@dataclass(frozen=True, slots=True)
class Token:
    kind: str  # "NAME", "(", ")", "=" or ","
    text: str  # exactly as written: net names are case-sensitive
    col: int  # 1-based column, for error messages


def logical_lines(text: str) -> Iterator[tuple[int, str]]:
    """Yield (line number, text) for each line that holds a statement.

    Line numbers count every physical line from 1, so they match what the
    user sees in an editor. Comments ('#' to end of line) are cut off and
    lines left blank are skipped.
    """
    for line_no, raw in enumerate(text.splitlines(), start=1):
        line = raw.split("#", 1)[0]
        if line.strip():
            yield line_no, line


def tokenize(line: str, line_no: int) -> list[Token]:
    """Cut one line into tokens. A character outside the charset is E02."""
    tokens = []
    pos = 0
    while pos < len(line):
        match = _TOKEN_RE.match(line, pos)
        if match is None:
            bad = line[pos]
            raise NetlistError(
                "E02", line_no, f"unexpected character {bad!r} at column {pos + 1}"
            )
        if match.lastgroup == "name":
            tokens.append(Token(NAME, match.group(), pos + 1))
        elif match.lastgroup == "punct":
            tokens.append(Token(match.group(), match.group(), pos + 1))
        # otherwise it was whitespace: skip it
        pos = match.end()
    return tokens


# ---------------------------------------------------------------------------
# Keywords (case-insensitive, §5.1)
# ---------------------------------------------------------------------------

# Gate keywords allowed after '='. BUF is an alias for BUFF.
# GateType.INPUT is left out on purpose: 'x = INPUT(y)' is not a gate.
_GATE_KEYWORDS: dict[str, GateType] = {
    t.value: t for t in GateType if t is not GateType.INPUT
}
_GATE_KEYWORDS["BUF"] = GateType.BUFF


def gate_type(word: str) -> GateType | None:
    """Gate type for a keyword in any case ('nand', 'Buf'), or None if unknown."""
    return _GATE_KEYWORDS.get(word.upper())


def is_keyword(word: str, keyword: str) -> bool:
    """Case-insensitive keyword test, e.g. is_keyword('input', 'INPUT')."""
    return word.upper() == keyword


# ---------------------------------------------------------------------------
# Grammar: one statement per line (syntax errors E01, E02, E03, E10)
# ---------------------------------------------------------------------------
#
#   INPUT  ( NAME )
#   OUTPUT ( NAME )
#   NAME = GATE ( NAME , NAME , ... )
#
# The first problem from the left is the one reported.

INPUT = "INPUT"
OUTPUT = "OUTPUT"
GATE = "GATE"


@dataclass(frozen=True, slots=True)
class Statement:
    """One parsed line. The Circuit is built from these in a later step."""

    kind: str  # INPUT, OUTPUT or GATE
    line_no: int
    net: str  # the declared net, or the gate's output net
    gate: GateType | None = None  # GATE only
    inputs: tuple[str, ...] = ()  # GATE only, in netlist order


class _Cursor:
    """Walks the tokens of one line from left to right."""

    def __init__(self, tokens: list[Token], line_no: int) -> None:
        self.tokens = tokens
        self.line_no = line_no
        self.pos = 0

    def peek(self) -> Token | None:
        """The next token, or None at the end of the line."""
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def error(self, code: str, message: str) -> NetlistError:
        return NetlistError(code, self.line_no, message)

    def expect(self, kind: str, what: str) -> Token:
        """Take the next token if it has this kind, otherwise raise E02."""
        token = self.peek()
        if token is None:
            raise self.error("E02", f"expected {what}, but the line ended")
        if token.kind != kind:
            raise self.error(
                "E02", f"expected {what}, found {token.text!r} at column {token.col}"
            )
        self.pos += 1
        return token

    def accept(self, kind: str) -> bool:
        """Take the next token if it has this kind; say whether it did."""
        token = self.peek()
        if token is not None and token.kind == kind:
            self.pos += 1
            return True
        return False

    def expect_end(self) -> None:
        token = self.peek()
        if token is not None:
            raise self.error("E02", f"unexpected {token.text!r} at column {token.col}")


def parse_statement(tokens: list[Token], line_no: int) -> Statement:
    """Check the token order of one line and return it as a Statement."""
    cur = _Cursor(tokens, line_no)
    first = cur.expect(NAME, "a net name or INPUT/OUTPUT")

    # INPUT(a) / OUTPUT(a). Looking at the second token keeps a net that
    # happens to be called 'input' usable as a gate output: input = NOT(a).
    second = cur.peek()
    if second is not None and second.kind == "(":
        for keyword in (INPUT, OUTPUT):
            if is_keyword(first.text, keyword):
                cur.expect("(", "'('")
                net = cur.expect(NAME, "a net name")
                cur.expect(")", "')'")
                cur.expect_end()
                return Statement(keyword, line_no, net.text)

    # NAME = GATE(inputs)
    cur.expect("=", "'='")
    word = cur.expect(NAME, "a gate type")
    if is_keyword(word.text, "DFF"):
        raise cur.error("E10", "DFF is not supported (no scan mode)")
    gtype = gate_type(word.text)
    if gtype is None:
        raise cur.error("E01", f"unknown gate type {word.text!r}")
    cur.expect("(", "'('")
    inputs: list[str] = []
    if not cur.accept(")"):  # '()' gives an empty list, caught as E03 below
        inputs.append(cur.expect(NAME, "a net name").text)
        while cur.accept(","):
            inputs.append(cur.expect(NAME, "a net name").text)
        cur.expect(")", "',' or ')'")
    cur.expect_end()

    _check_input_count(gtype, len(inputs), cur)
    return Statement(GATE, line_no, first.text, gtype, tuple(inputs))


def _check_input_count(gtype: GateType, n: int, cur: _Cursor) -> None:
    """§5.1: NOT/BUFF take exactly 1 input, the other gates 2 or more."""
    if gtype in (GateType.NOT, GateType.BUFF):
        if n != 1:
            raise cur.error("E03", f"{gtype.value} needs exactly 1 input, got {n}")
    elif n < 2:
        raise cur.error("E03", f"{gtype.value} needs at least 2 inputs, got {n}")


def parse_statements(text: str) -> list[Statement]:
    """Every statement of a .bench file, in file order."""
    return [
        parse_statement(tokenize(line, line_no), line_no)
        for line_no, line in logical_lines(text)
    ]


# ---------------------------------------------------------------------------
# Semantic checks on the whole file (E04, E05, E06, E08, E09)
# ---------------------------------------------------------------------------

WHOLE_FILE = 0  # line number for errors that belong to no single line (E09)


def check_semantics(statements: list[Statement]) -> None:
    """Raise the semantic error with the smallest line number, if any."""
    inputs = [s for s in statements if s.kind == INPUT]
    outputs = [s for s in statements if s.kind == OUTPUT]
    if not inputs:
        raise NetlistError("E09", WHOLE_FILE, "no INPUT declared")
    if not outputs:
        raise NetlistError("E09", WHOLE_FILE, "no OUTPUT declared")

    errors: list[NetlistError] = []

    # Pass 1, in file order: who drives each net, and which nets are POs.
    driver: dict[str, Statement] = {}  # net -> its INPUT or GATE statement
    output_line: dict[str, int] = {}  # net -> line of its OUTPUT
    for s in statements:
        if s.kind == OUTPUT:
            if s.net in output_line:
                errors.append(_again("E08", s, "OUTPUT", output_line[s.net]))
            else:
                output_line[s.net] = s.line_no
        elif s.net in driver:  # a second INPUT or GATE for the same net
            first = driver[s.net]
            code = "E08" if s.kind == first.kind == INPUT else "E04"
            what = "INPUT" if code == "E08" else "driver"
            errors.append(_again(code, s, what, first.line_no))
        else:
            driver[s.net] = s

    # Pass 2, now that every driver is known (forward references are legal).
    for s in statements:
        if s.kind == GATE:
            for name in s.inputs:
                if name not in driver:
                    errors.append(
                        NetlistError("E05", s.line_no, f"net {name!r} is never driven")
                    )
        elif s.kind == OUTPUT and s.net not in driver:
            errors.append(
                NetlistError("E06", s.line_no, f"OUTPUT net {s.net!r} does not exist")
            )

    if errors:
        raise min(errors, key=lambda e: e.line_no)


def _again(code: str, s: Statement, what: str, first_line: int) -> NetlistError:
    """Error for a net declared or driven a second time."""
    return NetlistError(
        code,
        s.line_no,
        f"duplicate {what} for net {s.net!r} (first on line {first_line})",
    )


# ---------------------------------------------------------------------------
# Topological order and combinational loops (E07)
# ---------------------------------------------------------------------------


def topological_order(statements: list[Statement]) -> list[Statement]:
    """Gate statements ordered so each gate comes after the gates feeding it.

    Kahn's algorithm. Run it after check_semantics, so every input is driven.
    Gates that never become ready are waiting on each other: a loop, E07.
    """
    gates = [s for s in statements if s.kind == GATE]
    driver = {g.net: i for i, g in enumerate(gates)}  # net -> index of its gate
    fanout: list[list[int]] = [[] for _ in gates]  # gate -> gates reading it
    waiting = [0] * len(gates)  # inputs still to come from other gates
    for i, g in enumerate(gates):
        for name in g.inputs:
            if name in driver:  # PIs are not in driver: known from the start
                fanout[driver[name]].append(i)
                waiting[i] += 1

    ready = deque(i for i in range(len(gates)) if waiting[i] == 0)
    order = []
    while ready:
        i = ready.popleft()
        order.append(i)
        for j in fanout[i]:
            waiting[j] -= 1
            if waiting[j] == 0:
                ready.append(j)

    if len(order) < len(gates):
        raise _loop_error(gates, driver, waiting)
    return [gates[i] for i in order]


def _loop_error(
    gates: list[Statement], driver: dict[str, int], waiting: list[int]
) -> NetlistError:
    """E07 at a gate that is really on a loop, not just behind one.

    Every stuck gate has a stuck input, so walking backwards from stuck
    input to stuck input must eventually revisit a gate: that is a loop.
    """
    stuck = [i for i, w in enumerate(waiting) if w > 0]
    i = min(stuck, key=lambda k: gates[k].line_no)
    path: list[int] = []
    seen: dict[int, int] = {}  # gate -> its position in path
    while i not in seen:
        seen[i] = len(path)
        path.append(i)
        i = next(
            driver[n] for n in gates[i].inputs if n in driver and waiting[driver[n]] > 0
        )
    loop = path[seen[i] :][::-1]  # reversed: each gate now feeds the next
    first = loop.index(min(loop, key=lambda k: gates[k].line_no))
    loop = loop[first:] + loop[:first]  # start at the smallest line
    names = " -> ".join(gates[k].net for k in [*loop, loop[0]])
    return NetlistError("E07", gates[loop[0]].line_no, f"combinational loop: {names}")


# ---------------------------------------------------------------------------
# Circuit graph: ids, fan-in, fan-out, PO flags
# ---------------------------------------------------------------------------


def build_circuit(
    name: str, statements: list[Statement], order: list[Statement]
) -> Circuit:
    """Turn checked statements into a Circuit that uses integer ids.

    Net ids: PIs first in declared INPUT order, then gate outputs in file
    order. Gate ids: file order. `order` is the result of topological_order.
    """
    pi_stmts = [s for s in statements if s.kind == INPUT]
    gate_stmts = [s for s in statements if s.kind == GATE]

    # Pass 1: give every net an id (forward references need all ids first).
    nets = [
        Net(id=i, name=s.net, driver=None, is_pi=True) for i, s in enumerate(pi_stmts)
    ]
    for gate_id, s in enumerate(gate_stmts):
        nets.append(Net(id=len(nets), name=s.net, driver=gate_id))
    net_by_name = {net.name: net.id for net in nets}

    # Pass 2: wire the gates. Fan-in is Gate.inputs; fan-out is Net.sinks.
    gates = []
    for gate_id, s in enumerate(gate_stmts):
        inputs = [net_by_name[n] for n in s.inputs]
        for pin, net_id in enumerate(inputs):
            nets[net_id].sinks.append((gate_id, pin))
        gates.append(Gate(gate_id, s.gate, inputs, net_by_name[s.net], s.line_no))

    # PO flags, in declared OUTPUT order.
    pos = []
    for s in statements:
        if s.kind == OUTPUT:
            net = nets[net_by_name[s.net]]
            net.is_po = True
            pos.append(net.id)

    return Circuit(
        name=name,
        nets=nets,
        gates=gates,
        pis=list(range(len(pi_stmts))),
        pos=pos,
        net_by_name=net_by_name,
        topo_order=[nets[net_by_name[s.net]].driver for s in order],
    )


def parse_bench(text: str, name: str = "circuit") -> Circuit:
    """Parse the text of a .bench file. Raises NetlistError (E01-E10)."""
    return build_from_statements(parse_statements(text), name)


def build_from_statements(statements: list[Statement], name: str) -> Circuit:
    """Check the statements and build the finished circuit from them."""
    check_semantics(statements)
    order = topological_order(statements)
    circuit = build_circuit(name, statements, order)
    build_lines(circuit)
    levelize(circuit)
    return circuit


def read_bench(path: Path) -> Circuit:
    """Parse a .bench file from disk; the circuit is named after the file."""
    # utf-8-sig also accepts files that start with a byte-order mark (Notepad).
    return parse_bench(path.read_text(encoding="utf-8-sig"), Path(path).stem)


# ---------------------------------------------------------------------------
# Lines: stems and branches (§4.1, §4.2)
# ---------------------------------------------------------------------------


def build_lines(circuit: Circuit) -> None:
    """Fill circuit.lines and circuit.stem_line.

    Every net is a stem. A net with fanout > 1 also gets one branch per
    gate pin it drives (in sinks order), plus a PO_BRANCH if it is a PO.
    Line ids go net by net: each stem is followed by its own branches.
    """
    lines: list[Line] = []
    stem_line: list[int] = []
    for net in circuit.nets:
        stem_line.append(len(lines))
        lines.append(Line(len(lines), LineKind.STEM, net.id))
        if net.fanout > 1:
            for sink in net.sinks:
                lines.append(Line(len(lines), LineKind.BRANCH, net.id, sink))
            if net.is_po:
                lines.append(Line(len(lines), LineKind.PO_BRANCH, net.id))
    circuit.lines = lines
    circuit.stem_line = stem_line


# ---------------------------------------------------------------------------
# Levelization (§4.1): PIs are level 0, a gate is 1 + its highest input
# ---------------------------------------------------------------------------


def levelize(circuit: Circuit) -> None:
    """Set Net.level for every net and sort topo_order by level.

    Walking the gates in topological order guarantees that every input's
    level is final before the gate that reads it is visited.
    """
    nets = circuit.nets
    for gate_id in circuit.topo_order:
        gate = circuit.gates[gate_id]
        nets[gate.output].level = 1 + max(nets[i].level for i in gate.inputs)
    # Same level: lower gate id first, so the order is deterministic.
    circuit.topo_order.sort(key=lambda g: (nets[circuit.gates[g].output].level, g))
