# FaTA-G

Fault Analysis and Test Pattern Generation: a Python tool for stuck-at fault
simulation and D-algorithm ATPG on ISCAS'85 benchmark circuits.

## Layout

| Path | Contents |
| --- | --- |
| `fatag/` | Python package: parser, circuit model, simulators, fault list, fault sim, D-algorithm, compaction, coverage, reports, CLI |
| `tests/` | pytest tests |
| `benchmarks/` | ISCAS'85 `.bench` netlists |
| `scripts/` | Helper scripts (batch runs, timing, plots) |
| `report/` | Written report source and figures |

## Module owners

- **Mohammed:** parser, circuit model, CLI, D-algorithm, compaction
- **Mai:** simulators, fault list and collapsing, fault simulation, random phase, coverage, reports

## Setup

```bash
python -m venv .venv
.venv\Scripts\activate        # Windows (macOS/Linux: source .venv/bin/activate)
pip install -e ".[dev]"
pytest
```