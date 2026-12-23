"""Gate-level Verilog reader: the same Circuit as a .bench file gives.

It accepts one combinational module made of
- input / output / wire declarations, also in the module header, also as
  buses: input [3:0] a; declares the nets a[3] a[2] a[1] a[0];
- the primitives and, or, nand, nor, xor, xnor, not, buf;
- assign with one gate per statement: y = a & b, y = ~(a | b), y = ~a, y = a.

A larger expression is refused, not split up: the split would invent nets that
are not in the file, and the fault list depends on every net. Behavioural code
(always, reg), submodules and constants are refused too. Errors use the same
codes as for .bench files (spec §6).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from fatag.model import Circuit, GateType, NetlistError
from fatag.parser import GATE, INPUT, OUTPUT, Statement, build_from_statements

PRIMITIVES = {
    "and": GateType.AND,
    "or": GateType.OR,
    "nand": GateType.NAND,
    "nor": GateType.NOR,
    "xor": GateType.XOR,
    "xnor": GateType.XNOR,
    "not": GateType.NOT,
    "buf": GateType.BUFF,
}
# operator -> (gate, gate when the whole expression is inverted)
OPERATORS = {
    "&": (GateType.AND, GateType.NAND),
    "|": (GateType.OR, GateType.NOR),
    "^": (GateType.XOR, GateType.XNOR),
    "~^": (GateType.XNOR, GateType.XOR),
    "^~": (GateType.XNOR, GateType.XOR),
}
# Real Verilog that this tool does not handle: E10, not a spelling mistake.
UNSUPPORTED = set(
    "always always_comb always_ff always_latch initial reg logic inout parameter "
    "localparam generate function task supply0 supply1 tri integer genvar "
    "bufif0 bufif1 notif0 notif1 nmos pmos cmos specify primitive dff".split()
)

_TOKEN = re.compile(
    r"(?P<skip>\s+|//[^\n]*|/\*.*?\*/|`[^\n]*)"
    r"|(?P<number>\d*\s*'\s*[sS]?[bodhBODH]\s*\w+|\d+)"
    r"|(?P<name>[A-Za-z_][A-Za-z0-9_$]*)"
    r"|(?P<range>\[\s*\d+\s*:\s*\d+\s*\])"
    r"|(?P<bit>\[\s*\d+\s*\])"
    r"|(?P<punct>~\^|\^~|[()=,;#~&|^.])"
    r"|(?P<other>.)",  # refused by the grammar, which knows what was expected
    re.S,
)


@dataclass(frozen=True, slots=True)
class Token:
    kind: str  # "name", "number", "range", "bit", "punct", "other" or "end"
    text: str
    line_no: int


def tokenize(text: str) -> list[Token]:
    """Cut the file into tokens; comments and `directives are left out."""
    tokens = []
    pos, line_no = 0, 1
    while pos < len(text):
        match = _TOKEN.match(text, pos)
        if match.lastgroup != "skip":
            tokens.append(Token(match.lastgroup, match.group(), line_no))
        line_no += match.group().count("\n")
        pos = match.end()
    tokens.append(Token("end", "end of file", line_no))
    return tokens


class _Reader:
    """Walks the tokens and collects the statements of the module."""

    def __init__(self, tokens: list[Token]) -> None:
        self.tokens = tokens
        self.pos = 0
        self.statements: list[Statement] = []

    # -- token helpers -----------------------------------------------------

    @property
    def next(self) -> Token:
        return self.tokens[self.pos]

    def after_next(self) -> str:
        return self.tokens[min(self.pos + 1, len(self.tokens) - 1)].text

    def take(self) -> Token:
        token = self.next
        if token.kind != "end":
            self.pos += 1
        return token

    def accept(self, text: str) -> bool:
        if self.next.text == text and self.next.kind != "end":
            self.pos += 1
            return True
        return False

    def expect(self, text: str) -> None:
        if not self.accept(text):
            raise self.syntax(f"expected {text!r}")

    def syntax(self, message: str) -> NetlistError:
        """E02 at the next token. A missing ';' shows up on the line after it,
        so the error names the line of the token before."""
        line_no = self.tokens[max(self.pos - 1, 0)].line_no
        return NetlistError("E02", line_no, f"{message}, found {self.next.text!r}")

    def net(self) -> str:
        """A net name, with its bit number if it has one: a or a[3]."""
        token = self.next
        if token.kind == "number":
            raise NetlistError(
                "E10", token.line_no, f"constant {token.text!r} is not supported"
            )
        if token.kind != "name":
            raise self.syntax("expected a net name")
        self.take()
        if self.next.kind == "bit":
            return token.text + "".join(self.take().text.split())
        return token.text

    # -- the module ----------------------------------------------------------

    def module(self) -> None:
        self.refuse_unsupported()
        self.expect("module")
        self.net()  # the module name
        if self.accept("("):
            self.header()
        self.expect(";")
        while not self.accept("endmodule"):
            if self.next.kind == "end":
                raise self.syntax("expected 'endmodule'")
            self.item()
        if self.next.text == "module":
            raise NetlistError(
                "E10", self.next.line_no, "only one module per file is supported"
            )
        if self.next.kind != "end":
            raise self.syntax("expected the end of the file")

    def refuse_unsupported(self) -> None:
        token = self.next
        if token.text.lower() in UNSUPPORTED:
            raise NetlistError("E10", token.line_no, f"{token.text!r} is not supported")

    def header(self) -> None:
        """(a, b, y) or (input a, b, output y): only the second declares."""
        kind, width = None, None
        while not self.accept(")"):
            self.refuse_unsupported()
            if self.next.text in ("input", "output"):
                kind = self.take().text
                self.accept("wire")
                self.refuse_unsupported()
                width = self.bus()
            line_no = self.next.line_no
            self.declare(kind, self.net(), width, line_no)
            if not self.accept(",") and self.next.text != ")":
                raise self.syntax("expected ',' or ')'")

    def bus(self) -> list[int] | None:
        """[3:0] -> [3, 2, 1, 0]; None when there is no range."""
        if self.next.kind != "range":
            return None
        first, last = map(int, re.findall(r"\d+", self.take().text))
        step = 1 if last >= first else -1
        return list(range(first, last + step, step))

    def declare(
        self, kind: str | None, name: str, width: list[int] | None, line_no: int
    ) -> None:
        """Wires need no statement: a net exists once something drives it."""
        if kind not in ("input", "output"):
            return
        names = [name] if width is None else [f"{name}[{i}]" for i in width]
        for net in names:
            statement = INPUT if kind == "input" else OUTPUT
            self.statements.append(Statement(statement, line_no, net))

    def item(self) -> None:
        """One statement of the module body, up to its ';'."""
        self.refuse_unsupported()
        if self.accept(";"):
            return
        token = self.next
        if token.kind != "name":
            raise self.syntax("expected a declaration or a gate")
        if token.text in ("input", "output", "wire"):
            self.declaration()
        elif token.text == "assign":
            self.take()
            self.assign()
            while self.accept(","):
                self.assign()
        elif token.text in PRIMITIVES:
            self.gates()
        else:
            raise NetlistError(
                "E01", token.line_no, f"unknown gate type {token.text!r}"
            )
        self.expect(";")

    def declaration(self) -> None:
        kind = self.take().text
        self.accept("wire")
        self.refuse_unsupported()
        width = self.bus()
        while True:
            if kind == "wire" and self.after_next() == "=":
                self.assign()  # wire y = a & b;
            else:
                line_no = self.next.line_no
                self.declare(kind, self.net(), width, line_no)
            if not self.accept(","):
                return

    def gates(self) -> None:
        """nand #1 g1 (y, a, b), g2 (z, a, c);  delay and names are optional."""
        gate = PRIMITIVES[self.take().text]
        if self.accept("#"):
            if self.accept("("):
                while not self.accept(")"):
                    if self.next.kind == "end":
                        raise self.syntax("expected ')'")
                    self.take()
            else:
                self.take()
        while True:
            line_no = self.next.line_no
            if self.next.kind == "name":
                self.net()  # the instance name
            self.expect("(")
            pins = [self.net()]
            while self.accept(","):
                pins.append(self.net())
            self.expect(")")
            if gate in (GateType.NOT, GateType.BUFF):
                # not (y1, y2, a): the last pin is the input, the rest outputs
                if len(pins) < 2:
                    raise NetlistError(
                        "E03", line_no, f"{gate.value} needs exactly 1 input, got 0"
                    )
                for output in pins[:-1]:
                    self.add(gate, output, pins[-1:], line_no)
            else:
                self.add(gate, pins[0], pins[1:], line_no)
            if not self.accept(","):
                return

    def add(self, gate: GateType, output: str, inputs: list[str], line_no: int) -> None:
        if gate not in (GateType.NOT, GateType.BUFF) and len(inputs) < 2:
            raise NetlistError(
                "E03",
                line_no,
                f"{gate.value} needs at least 2 inputs, got {len(inputs)}",
            )
        self.statements.append(Statement(GATE, line_no, output, gate, tuple(inputs)))

    def assign(self) -> None:
        """y = a;  y = ~a;  y = a & b & c;  y = ~(a & b);"""
        line_no = self.next.line_no
        output = self.net()
        self.expect("=")
        inverted = self.accept("~")
        brackets = self.accept("(")
        inputs = [self.net()]
        operators = set()
        while self.next.text in OPERATORS:
            operators.add(self.take().text)
            if self.next.text in ("~", "("):
                raise self.one_gate_only(line_no)
            inputs.append(self.net())
        if brackets:
            self.expect(")")
        if self.next.text not in (",", ";"):
            if self.next.text in OPERATORS or self.next.text in ("~", "("):
                raise self.one_gate_only(line_no)
            raise self.syntax("expected ';'")
        if not operators:
            gate = GateType.NOT if inverted else GateType.BUFF
        elif len(operators) > 1 or (inverted and not brackets):
            raise self.one_gate_only(line_no)  # a & b | c, or ~a & b
        else:
            operator = operators.pop()
            if len(inputs) > 2 and operator in ("~^", "^~"):
                raise self.one_gate_only(line_no)  # (a ~^ b) ~^ c is not XNOR3
            gate = OPERATORS[operator][inverted]
        self.add(gate, output, inputs, line_no)

    def one_gate_only(self, line_no: int) -> NetlistError:
        return NetlistError(
            "E10", line_no, "assign with more than one gate; use one assign per gate"
        )


def parse_verilog(text: str, name: str = "circuit") -> Circuit:
    """Parse one gate-level module. Raises NetlistError (E01-E10)."""
    reader = _Reader(tokenize(text))
    reader.module()
    return build_from_statements(reader.statements, name)
