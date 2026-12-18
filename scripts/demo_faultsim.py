"""Demo: fault-simulate 4 vectors on c17 and print who detects what.

Run from the repo root:  python scripts/demo_faultsim.py
(c17.bench uses N1, N2, ... names; N1 is G1gat in the spec.)
"""

from pathlib import Path

from fatag.faults import evaluated_fault_list, fault_label
from fatag.faultsim import fault_simulate
from fatag.model import Vector
from fatag.parser import read_bench

circuit = read_bench(Path("benchmarks") / "c17.bench")
faults = evaluated_fault_list(circuit, "equiv")
vectors = [Vector(v) for v in ["00111", "10100", "01000", "00000"]]

# drop=False (--no-drop): list every detecting vector, not just the first
detections = fault_simulate(circuit, faults, vectors, drop=False)

for fault in faults.faults:
    hits = [vectors[i].bits for i in detections[fault.id]]
    print(f"{fault_label(fault, circuit):14} detected by {hits}")
found = sum(1 for d in detections.values() if d)
print(f"{found} of {len(faults.faults)} faults detected")
