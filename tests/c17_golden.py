"""Golden reference values for c17 (spec §4.2, §4.3, §8.2).

Every module tests against these numbers. They are hand-checkable:
c17 has 5 PIs, 6 NAND gates and 2 POs. Do not change a value here unless
the spec changes.
"""

# The netlist exactly as printed in spec §5.1 (G...gat naming style).
C17_BENCH = """\
# c17.bench
INPUT(G1gat)
INPUT(G2gat)
INPUT(G3gat)
INPUT(G6gat)
INPUT(G7gat)
OUTPUT(G22gat)
OUTPUT(G23gat)
G10gat = NAND(G1gat, G3gat)
G11gat = NAND(G3gat, G6gat)
G16gat = NAND(G2gat, G11gat)
G19gat = NAND(G11gat, G7gat)
G22gat = NAND(G10gat, G16gat)
G23gat = NAND(G16gat, G19gat)
"""

PIS = ["G1gat", "G2gat", "G3gat", "G6gat", "G7gat"]  # declared order
POS = ["G22gat", "G23gat"]

# Circuit statistics (report section 1)
NUM_PIS = 5
NUM_POS = 2
NUM_GATES = 6
GATE_TYPES = {"NAND": 6}  # every other type is 0
NUM_NETS = 11  # = PIs + gates
NUM_BRANCHES = 6  # G3, G11, G16 each have fanout 2
NUM_LINES = 17  # = nets + branches
DEPTH = 3

# Fanout per net (gate input pins driven, +1 if PO)
FANOUT = {
    "G1gat": 1,
    "G2gat": 1,
    "G3gat": 2,
    "G6gat": 1,
    "G7gat": 1,
    "G10gat": 1,
    "G11gat": 2,
    "G16gat": 2,
    "G19gat": 1,
    "G22gat": 1,
    "G23gat": 1,
}
STEMS_WITH_BRANCHES = ["G3gat", "G11gat", "G16gat"]

LEVELS = {
    "G1gat": 0,
    "G2gat": 0,
    "G3gat": 0,
    "G6gat": 0,
    "G7gat": 0,
    "G10gat": 1,
    "G11gat": 1,
    "G16gat": 2,
    "G19gat": 2,
    "G22gat": 3,
    "G23gat": 3,
}

# Fault list (report section 2)
UNCOLLAPSED = 34
UNCOLLAPSED_SA0 = 17
UNCOLLAPSED_SA1 = 17
COLLAPSED = 22
COLLAPSED_SA0 = 11
COLLAPSED_SA1 = 11

# Two-valued simulation (FR2): PI bits in declared order -> "G22 G23" bits.
TRUTH_TABLE = {
    "00000": "00",
    "00001": "01",
    "00010": "00",
    "00011": "01",
    "00100": "00",
    "00101": "01",
    "00110": "00",
    "00111": "00",
    "01000": "11",
    "01001": "11",
    "01010": "11",
    "01011": "11",
    "01100": "11",
    "01101": "11",
    "01110": "00",
    "01111": "00",
    "10000": "00",
    "10001": "01",
    "10010": "00",
    "10011": "01",
    "10100": "10",
    "10101": "11",
    "10110": "10",
    "10111": "10",
    "11000": "11",
    "11001": "11",
    "11010": "11",
    "11011": "11",
    "11100": "11",
    "11101": "11",
    "11110": "10",
    "11111": "10",
}
