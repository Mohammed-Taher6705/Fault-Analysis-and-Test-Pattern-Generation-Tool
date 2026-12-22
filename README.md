# FaTA-G

Fault Analysis and Test Pattern Generation: a Python tool for single
stuck-at fault simulation and D-algorithm ATPG on ISCAS'85 combinational
benchmark circuits. It reads a `.bench` netlist, builds the fault list,
generates (or simulates) test vectors and writes a text report plus a JSON
companion.

## Install

Python 3.11 or newer. From the repository root, in a virtual environment:

```bash
pip install -e .
```

(`pip install -e ".[dev]"` adds pytest and ruff; `".[bench]"` adds matplotlib
for the benchmark graphs.)

## Run

```bash
fata-g benchmarks/c17.bench
```

This runs ATPG with the default options and writes `benchmarks/c17.report.txt`
and `benchmarks/c17.report.json`. The text report is also printed.

## Usage examples

```bash
# ATPG on a larger circuit, 300 s CPU budget, seed 7
fata-g benchmarks/c1908.bench --time-limit 300 --seed 7

# Fault-simulate your own vectors instead of generating them
fata-g benchmarks/c17.bench --mode faultsim --vectors vectors/c17_example.vec

# Uncollapsed fault list, every detecting vector in the table, X -> 0
fata-g benchmarks/c17.bench --collapse none --no-drop --fill zero

# Choose where the reports go
fata-g benchmarks/c432.bench --out results/c432.txt --json results/c432.json
```

### Options

| Option | Default | Meaning |
| --- | --- | --- |
| `--mode atpg\|faultsim` | `atpg` | Generate tests, or only fault-simulate `--vectors` |
| `--vectors FILE` | none | Vector file (one vector per line, `0 1 x`, `#` comments). In ATPG mode they are simulated first as seeds |
| `--out FILE` | `<netlist>.report.txt` | Text report |
| `--json FILE` | `<netlist>.report.json` | JSON companion |
| `--collapse equiv\|none` | `equiv` | Evaluate the equivalence-collapsed or the full fault list |
| `--fill random\|zero` | `random` | How X bits of a test cube are filled |
| `--seed N` | `1` | Seed for every random choice; same seed, same report (except Date) |
| `--backtrack-limit N` | `1000` | Backtracks per fault before it is ABORTED |
| `--time-limit S` | `60` | CPU seconds for the whole run; faults left are ABORTED |
| `--no-drop` | off | Keep simulating detected faults; the table lists all detecting vectors |

### Exit codes

| Code | Meaning |
| --- | --- |
| 0 | Success (also when limits were hit; those faults are reported as aborted) |
| 1 | Usage or I/O error (bad option, unreadable or unwritable file, bad vector file) |
| 2 | Netlist syntax error (E01, E02, E03, E10) |
| 3 | Netlist semantic error (E04 to E09) |

On any non-zero exit exactly one line `ERROR <code> line <n>: <message>` goes to
stderr and no report file is written or changed.

## Output

The text report follows the course spec §8.2: circuit statistics, fault list
(uncollapsed and collapsed counts), test pattern generation (or fault
simulation), coverage (FC, TC, AE, SA0/SA1, by driver type, by level), the
detection table and Appendix A with every test vector. The JSON file holds the
same content under the keys `circuit`, `faults`, `atpg`, `coverage`,
`detection_table` and `vectors`.

Before anything is written, the tool re-reads the rendered report and checks
every §8.3 consistency rule (D + U + A = T, SA0 + SA1 = total, percentages
recompute, every listed vector exists, ...). Both files are written to
temporary names and renamed into place only when both are complete.

## How it works

1. **Parser** (`parser.py`): tokenizes the `.bench` file (comments, case
   rules, `BUF` alias), reports errors E01 to E10 with line numbers, and finds
   combinational loops (E07) with a topological sort.
2. **Circuit model** (`model.py`): nets, gates, primary inputs and outputs.
   Every net is a stem; a net with fanout > 1 also gets one branch line per
   connection (a PO tap counts as a branch). Gates are levelized (PIs are
   level 0) and kept in topological order.
3. **Simulation** (`sim2.py`, `sim3.py`, `logic5.py`): a 2-valued simulator
   that packs many vectors into one Python integer per net (bit-parallel),
   a 3-valued 0/1/X simulator, and the 5-valued 0/1/X/D/D' tables used by
   the D-algorithm.
4. **Fault list** (`faults.py`): stuck-at-0 and stuck-at-1 on every line, then
   equivalence collapsing (an input SA-c of AND/NAND/OR/NOR, c the
   controlling value, is equivalent to the output's corresponding fault).
5. **Fault simulation** (`faultsim.py`): parallel-pattern single-fault
   simulation. For each fault only its fan-out cone is re-simulated, 64
   vectors at a time; detected faults are dropped unless `--no-drop`.
6. **Random phase** (`random_phase.py`): seeded blocks of 64 random vectors
   until a block detects less than 1% of the faults, then a random tail with
   no gain rule (up to 16,384 vectors) for faults that are easy for random
   vectors but hard for the D-algorithm (XOR-heavy circuits such as c499).
   Only vectors that detect a new fault are kept.
7. **D-algorithm** (`dalg.py`), for every fault still open:
   - *activate*: set D (SA0) or D' (SA1) at the fault site;
   - *imply*: forward and backward implication with conflict detection;
   - *D-drive*: push D through a gate of the D-frontier by setting its other
     inputs to non-controlling values (all combinations for XOR/XNOR);
   - *justify*: satisfy every gate of the J-frontier back to the PIs;
   - *backtrack*: a decision stack undoes the last choice on a conflict.
   A fault is DETECTED when D/D' reaches a PO with an empty J-frontier,
   UNDETECTABLE when the whole search space is exhausted (a redundancy
   proof), and ABORTED when `--backtrack-limit` or `--time-limit` is hit.
   Each new test cube is X-filled (`--fill`) and fault-simulated against all
   open faults, so the extra faults it detects are dropped.
8. **Compaction** (`atpg.py`): reverse-order fault simulation; a vector is
   kept only if it is the first (from the end) to detect some fault.
9. **Coverage and reports** (`coverage.py`, `report.py`, `report_json.py`,
   `selfcheck.py`): FC = D/T, TC = D/(T-U), AE = (D+U)/T, rounded half-up to
   two decimals, N/A when the denominator is 0.

## Benchmarks and scripts

```bash
python scripts/run_benchmarks.py            # all ISCAS'85 circuits -> results/benchmarks.csv, .md
python scripts/compare_random.py            # coverage-vs-patterns graphs, random-only vs ATPG
python scripts/check_atpg.py benchmarks/c432.bench   # independent re-check of every verdict
```

## Tests

```bash
pip install -e ".[dev]"
pytest
```

The suite covers the c17 golden values, one mutated netlist per error code,
parser and vector-file fuzzing, every ISCAS'85 circuit, the ATPG coverage
targets, brute-force checks of redundancy proofs on small circuits, report
format and consistency, and same-seed determinism.

## Layout

| Path | Contents |
| --- | --- |
| `fatag/` | The package: parser, model, simulators, faults, fault sim, random phase, D-algorithm, ATPG, coverage, reports, CLI |
| `tests/` | pytest tests |
| `benchmarks/` | ISCAS'85 `.bench` netlists and SHA-256 checksums |
| `examples/`, `vectors/` | Small example netlists and vector files |
| `scripts/` | Benchmark, graph and checking scripts |
| `report/` | Written report source and figures |

## Authors

- **Mohammed:** parser, circuit model, CLI, D-algorithm, compaction,
  benchmarks
- **Mai:** simulators, fault list and collapsing, fault simulation, random
  phase, coverage, reports
