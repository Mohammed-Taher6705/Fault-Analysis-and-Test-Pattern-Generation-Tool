"""A small window for FaTA-G: choose a netlist, click Run, see the results.

    python -m fatag.gui

It runs the same ATPG, report and self-check as the command line, shows the
coverage graph and the faults, and saves the report next to the netlist as
<netlist>.report.pdf. The run is a separate process, so the window stays
usable and Stop can end it at any moment.
"""

from __future__ import annotations

import math
import multiprocessing
import os
import webbrowser
from datetime import datetime
from pathlib import Path

from fatag.atpg import RANDOM_PATTERNS, run_atpg
from fatag.cli import (
    UsageError,
    build_arg_parser,
    load_netlist,
    load_vectors,
    make_config,
)
from fatag.coverage import compute_coverage
from fatag.faultsim import run_fault_simulation
from fatag.model import Fault, FaultStatus, GateType, LineKind, NetlistError, Result
from fatag.pdf import summary_text, text_to_pdf
from fatag.report import NO_VECTOR, fault_name, render, vector_name
from fatag.selfcheck import check_report
from fatag.view import BUBBLE, TIP, coverage_curve, fault_effect, gate_shape, layout

try:
    import tkinter as tk
    from tkinter import filedialog, ttk
except ImportError:  # no Tk here: everything except the window still works
    tk = None

TIME_LIMIT = "300"  # CPU seconds: the 60 s budget x 5 for Python (spec §9.3)
DRAW_GATES = 40  # a larger circuit is shown as the fault's path only
COLUMN, ROW = 125, 66  # pixels between two gates in the drawing
REACH = 34  # wires end this far left and right of the middle of a gate

INK, MUTED, GRID, PAPER = "#191919", "#666666", "#e7e7e7", "#ffffff"
WIRE = "#8a8a8a"
BLUE, RED = "#257de0", "#dc3c3d"  # the coverage line; the fault effect


# -- the work, without a window ------------------------------------------------


def analyse(
    netlist: Path, vectors: Path | None = None, only_vectors: bool = False
) -> tuple[Result, str]:
    """Run the tool and return the result and the checked text report.

    vectors: the user's own vector file. only_vectors: just simulate those;
    otherwise they are the first patterns and ATPG adds what is missing.
    """
    options = ["--time-limit", TIME_LIMIT]
    if vectors is not None:
        options += [f"--vectors={vectors}"]
        if only_vectors:
            options += ["--mode", "faultsim"]
    # "--" keeps a file name that starts with "-" from being read as an option.
    config = make_config(build_arg_parser().parse_args([*options, "--", str(netlist)]))
    circuit = load_netlist(config)
    own = load_vectors(config, circuit)
    if config.mode == "faultsim":
        result = run_fault_simulation(config, circuit, own)
    else:
        result = run_atpg(config, circuit, own, RANDOM_PATTERNS)
    text = render(result, datetime.now())
    problems = check_report(result, text)
    if problems:
        raise RuntimeError("report self-check failed: " + "; ".join(problems))
    return result, text


def save_pdf(result: Result, text: str, summary_only: bool = False) -> Path:
    """Write <netlist>.report.pdf next to the netlist and return its path."""
    out = result.config.netlist.with_suffix(".report.pdf")
    tmp = out.with_name(out.name + ".tmp")
    body = summary_text(text) if summary_only else text
    total = len(result.evaluated.faults)
    try:
        tmp.write_bytes(text_to_pdf(body, coverage_curve(result), total))
        os.replace(tmp, out)  # an old PDF stays intact until the new one is ready
    except OSError as e:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(
            f"cannot save {out.name}. If it is open, close it and try again. ({e})"
        ) from e
    return out


def error_text(error: Exception) -> str:
    """The same wording as the command line for netlist and file errors."""
    if isinstance(error, (NetlistError, UsageError)):
        return f"ERROR {error.code} line {error.line_no or 0}: {error.message}"
    return f"ERROR: {error}"


def tiles(result: Result) -> list[tuple[str, str]]:
    """The (label, value) pairs above the graph."""
    cov = compute_coverage(result)
    pairs = [("Fault coverage", cov.fault_coverage)]
    if result.config.mode == "faultsim":
        pairs += [
            ("Detected", str(cov.detected)),
            ("Not detected", str(cov.total - cov.detected)),
        ]
    else:
        pairs += [
            ("Test coverage", cov.test_coverage),
            ("Detected", str(cov.detected)),
            ("Undetectable", str(cov.undetectable)),
            ("Aborted", str(cov.aborted)),
        ]
    return [*pairs, ("Vectors", str(len(result.vectors)))]


def status_word(result: Result, fault: Fault) -> str:
    status = result.status[fault.id]
    return NO_VECTOR.get(status, status.value)


def describe(result: Result, fault: Fault) -> str:
    """The text shown for a clicked fault."""
    circuit = result.circuit
    line = circuit.lines[fault.line]
    title = f"{line.label(circuit)} stuck-at-{fault.stuck_at}: "
    status = result.status[fault.id]
    if status is not FaultStatus.DETECTED:
        why = {
            FaultStatus.UNDETECTABLE: "undetectable. The search proved that no "
            "input vector can show this fault.",
            FaultStatus.ABORTED: "aborted. The search reached its limit, so it is "
            "not known whether a test exists.",
            FaultStatus.UNTESTED: "not detected by any of your vectors.",
        }
        return title + why[status]
    first = result.detected_by[fault.id][0]
    vector = result.vectors[first]
    effect = fault_effect(circuit, fault, vector)
    names = " -> ".join(circuit.nets[net].name for net in effect.path)
    good = effect.good[line.net]
    return (
        f"{title}first detected by {vector_name(first)}\n"
        f"Inputs: {vector.bits}\n"
        f"The line should be {good} but is stuck at {fault.stuck_at}. "
        f"The wrong value reaches an output through: {names}"
    )


def _child(connection, *args) -> None:
    """Runs in the second process and sends back a result or an error text."""
    try:
        answer = analyse(*args)
    except Exception as e:  # shown in the window instead of being lost
        answer = error_text(e)
    connection.send(answer)


# -- the window ------------------------------------------------------------------


class App:
    def __init__(self, window: tk.Tk) -> None:
        self.window = window
        window.title("FaTA-G")
        self.netlist: Path | None = None
        self.vectors: Path | None = None
        self.process = None
        self.answer = None  # our end of the pipe from the process
        self.result: Result | None = None
        self.text = ""
        self.pdf: Path | None = None

        self.netlist_text = tk.StringVar(value="No netlist chosen")
        self.vector_text = tk.StringVar(value="Optional: your own test vectors")
        self.status = tk.StringVar(
            value="Choose a .bench or .v netlist, then click Run."
        )
        self.only = tk.BooleanVar(value=True)
        self.summary = tk.BooleanVar(value=False)

        frame = ttk.Frame(window, padding=12)
        frame.pack(fill="both", expand=True)
        self._build_controls(frame)
        self.tabs = ttk.Notebook(frame)  # shown after the first run
        self._build_results_tab()
        self._build_faults_tab()
        self._set_buttons()

    def _build_controls(self, frame: ttk.Frame) -> None:
        top = ttk.Frame(frame)
        top.pack(fill="x")

        def button(text: str, command, row: int, column: int) -> ttk.Button:
            b = ttk.Button(top, text=text, command=command, width=15)
            b.grid(row=row, column=column, sticky="w", padx=(0, 8), pady=3)
            return b

        self.netlist_button = button("Choose netlist", self.choose_netlist, 0, 0)
        ttk.Label(top, textvariable=self.netlist_text).grid(row=0, column=1, sticky="w")
        self.vector_button = button("Choose vectors", self.choose_vectors, 1, 0)
        ttk.Label(top, textvariable=self.vector_text).grid(row=1, column=1, sticky="w")
        self.clear_button = button("Clear vectors", self.clear_vectors, 1, 2)
        self.only_box = ttk.Checkbutton(
            top, text="Test only my vectors", variable=self.only
        )
        self.only_box.grid(row=1, column=3, sticky="w")
        top.columnconfigure(1, minsize=280)

        row = ttk.Frame(frame)
        row.pack(fill="x", pady=(6, 0))
        self.run_button = ttk.Button(row, text="Run", command=self.run)
        self.stop_button = ttk.Button(row, text="Stop", command=self.stop)
        self.open_button = ttk.Button(row, text="Open PDF", command=self.open_pdf)
        self.summary_box = ttk.Checkbutton(
            row,
            text="Summary-only PDF",
            variable=self.summary,
            command=self.summary_changed,
        )
        for widget in (
            self.run_button,
            self.stop_button,
            self.open_button,
            self.summary_box,
        ):
            widget.pack(side="left", padx=(0, 8))
        self.bar = ttk.Progressbar(row, mode="indeterminate", length=160)
        self.bar.pack(side="left")
        ttk.Label(frame, textvariable=self.status, wraplength=940).pack(
            fill="x", pady=8
        )

    def _build_results_tab(self) -> None:
        tab = ttk.Frame(self.tabs, padding=8)
        self.tabs.add(tab, text="Results")
        self.tile_row = ttk.Frame(tab)
        self.tile_row.pack(fill="x")
        self.graph = tk.Canvas(
            tab, width=940, height=360, background=PAPER, highlightthickness=0
        )
        self.graph.pack(fill="both", expand=True, pady=(8, 0))
        self.graph.bind("<Motion>", self.graph_hover)
        self.graph.bind("<Leave>", lambda _event: self.graph.delete("hover"))
        self.graph.bind("<Configure>", lambda _event: self.draw_graph())

    def _build_faults_tab(self) -> None:
        tab = ttk.Frame(self.tabs, padding=8)
        self.tabs.add(tab, text="Faults")
        left = ttk.Frame(tab)
        left.pack(side="left", fill="y")
        self.filter = ttk.Combobox(left, state="readonly")
        self.filter.pack(fill="x", pady=(0, 4))
        self.filter.bind("<<ComboboxSelected>>", lambda _event: self.fill_faults())
        columns = {"id": 55, "line": 130, "type": 45, "result": 95}
        self.table = ttk.Treeview(left, columns=list(columns), show="headings")
        for name, width in columns.items():
            self.table.heading(name, text=name.capitalize())
            self.table.column(name, width=width, stretch=False)
        scroll = ttk.Scrollbar(left, command=self.table.yview)
        self.table.configure(yscrollcommand=scroll.set)
        self.table.pack(side="left", fill="y", expand=True)
        scroll.pack(side="left", fill="y")
        self.table.bind("<<TreeviewSelect>>", lambda _event: self.show_fault())

        right = ttk.Frame(tab, padding=(10, 0, 0, 0))
        right.pack(side="left", fill="both", expand=True)
        self.detail = tk.StringVar()
        ttk.Label(right, textvariable=self.detail, wraplength=600).pack(fill="x")
        across = ttk.Scrollbar(right, orient="horizontal")
        down = ttk.Scrollbar(right)
        self.drawing = tk.Canvas(
            right,
            width=600,
            height=375,
            background=PAPER,
            highlightthickness=0,
            xscrollcommand=across.set,
            yscrollcommand=down.set,
        )
        across.configure(command=self.drawing.xview)
        down.configure(command=self.drawing.yview)
        across.pack(side="bottom", fill="x")
        down.pack(side="right", fill="y")
        self.drawing.pack(fill="both", expand=True, pady=(8, 0))

    # -- buttons -----------------------------------------------------------------

    def _set_buttons(self) -> None:
        """Enable exactly what makes sense now."""
        running = self.process is not None

        def allow(widget, yes: bool) -> None:
            widget.state(["!disabled" if yes else "disabled"])

        allow(self.netlist_button, not running)
        allow(self.vector_button, not running)
        allow(self.clear_button, not running and self.vectors is not None)
        allow(self.only_box, not running and self.vectors is not None)
        allow(self.run_button, not running and self.netlist is not None)
        allow(self.stop_button, running)
        allow(self.summary_box, not running)
        allow(self.open_button, not running and self.pdf is not None)

    def choose_netlist(self) -> None:
        name = filedialog.askopenfilename(
            title="Choose a netlist",
            filetypes=[("Netlist", "*.bench *.v"), ("All files", "*.*")],
        )
        if name:
            self.netlist = Path(name)
            self.netlist_text.set(self.netlist.name)
            self.status.set("Ready. Click Run.")
            self.forget_result()
            self._set_buttons()

    def choose_vectors(self) -> None:
        name = filedialog.askopenfilename(
            title="Choose a vector file",
            filetypes=[("Vectors", "*.vec *.txt"), ("All files", "*.*")],
        )
        if name:
            self.vectors = Path(name)
            self.vector_text.set(self.vectors.name)
            self._set_buttons()

    def clear_vectors(self) -> None:
        self.vectors = None
        self.vector_text.set("Optional: your own test vectors")
        self._set_buttons()

    def forget_result(self) -> None:
        """Hide the last results, so they are never shown for another file."""
        self.result = None
        self.pdf = None
        self.tabs.pack_forget()

    def run(self) -> None:
        self.forget_result()
        self.answer, theirs = multiprocessing.Pipe(duplex=False)
        self.process = multiprocessing.Process(
            target=_child,
            args=(theirs, self.netlist, self.vectors, self.only.get()),
            daemon=True,  # closing the window also ends the run
        )
        self.process.start()
        theirs.close()  # only the process holds it now, so we notice if it dies
        self.status.set("Running... a large circuit can take a few minutes.")
        self.bar.start()
        self._set_buttons()
        self.window.after(100, self.wait)

    def wait(self) -> None:
        """Look for the answer every 0.1 s until it comes or Stop is clicked."""
        if self.process is None:
            return
        if not self.answer.poll():
            self.window.after(100, self.wait)
            return
        try:
            answer = self.answer.recv()
        except EOFError:
            answer = "ERROR: the run ended without a result"
        self._finish()
        if isinstance(answer, str):
            self.status.set(answer)
            return
        self.result, self.text = answer
        self.show_result()
        self.save()

    def stop(self) -> None:
        self.process.terminate()
        self._finish()
        self.status.set("Stopped. No report was saved.")

    def _finish(self) -> None:
        self.process.join()
        self.answer.close()
        self.process = None
        self.bar.stop()
        self._set_buttons()

    def save(self) -> None:
        try:
            self.pdf = save_pdf(self.result, self.text, self.summary.get())
            self.status.set(f"Saved: {self.pdf}")
        except RuntimeError as e:
            self.pdf = None
            self.status.set(error_text(e))
        self._set_buttons()

    def summary_changed(self) -> None:
        """Save the PDF again in the other form; no new run is needed."""
        if self.result is not None:
            self.save()

    def open_pdf(self) -> None:
        webbrowser.open(self.pdf.resolve().as_uri())

    # -- results tab ---------------------------------------------------------------

    def show_result(self) -> None:
        for child in self.tile_row.winfo_children():
            child.destroy()
        for label, value in tiles(self.result):
            tile = ttk.Frame(self.tile_row, padding=(0, 0, 28, 0))
            tile.pack(side="left")
            ttk.Label(tile, text=label, foreground=MUTED).pack(anchor="w")
            ttk.Label(tile, text=value, font=("", 15, "bold")).pack(anchor="w")
        self.curve = coverage_curve(self.result)
        words = {status_word(self.result, f) for f in self.result.evaluated.faults}
        self.filter["values"] = ["all faults", *sorted(words)]
        self.filter.current(0)
        self.fill_faults()
        self.tabs.pack(fill="both", expand=True)
        self.tabs.select(0)
        self.draw_graph()

    def _graph_area(self) -> tuple[int, int, int, int]:
        width = max(self.graph.winfo_width(), 300)
        height = max(self.graph.winfo_height(), 200)
        return 50, 40, width - 60, height - 45  # left, top, right, bottom

    def draw_graph(self) -> None:
        """Fault coverage after each vector, as a step line."""
        c = self.graph
        c.delete("all")
        if self.result is None:
            return
        left, top, right, bottom = self._graph_area()
        total = len(self.result.evaluated.faults)
        last = len(self.curve) - 1
        c.create_text(
            left,
            16,
            text="Fault coverage after each test vector",
            anchor="w",
            fill=INK,
            font=("", 10, "bold"),
        )
        for percent in (0, 25, 50, 75, 100):
            y = bottom - (bottom - top) * percent / 100
            c.create_line(left, y, right, y, fill=GRID)
            c.create_text(left - 6, y, text=f"{percent}%", anchor="e", fill=MUTED)
        c.create_text(
            (left + right) / 2, bottom + 32, text="Vectors applied", fill=MUTED
        )
        if last == 0:
            c.create_text((left + right) / 2, (top + bottom) / 2, text="No vectors")
            return
        for k in sorted({0, last // 2, last}):
            c.create_text(self._graph_x(k), bottom + 13, text=str(k), fill=MUTED)
        points = []
        for k, found in enumerate(self.curve):
            y = bottom - (bottom - top) * found / total
            if points:
                points += [self._graph_x(k), points[-1]]
            points += [self._graph_x(k), y]
        c.create_line(*points, fill=BLUE, width=2)
        c.create_text(
            right + 6,
            points[-1],
            text=f"{100 * self.curve[-1] / total:.1f}%",
            anchor="w",
            fill=INK,
        )

    def _graph_x(self, k: int) -> float:
        left, _top, right, _bottom = self._graph_area()
        return left + (right - left) * k / (len(self.curve) - 1)

    def graph_hover(self, event) -> None:
        """Show the numbers for the vector nearest to the mouse."""
        c = self.graph
        c.delete("hover")
        if self.result is None or len(self.curve) < 2:
            return
        left, top, right, bottom = self._graph_area()
        last = len(self.curve) - 1
        k = round((event.x - left) / (right - left) * last)
        k = min(max(k, 0), last)
        total = len(self.result.evaluated.faults)
        found = self.curve[k]
        x = self._graph_x(k)
        y = bottom - (bottom - top) * found / total
        c.create_line(x, top, x, bottom, fill=MUTED, tags="hover")
        c.create_oval(
            x - 4, y - 4, x + 4, y + 4, fill=BLUE, outline=PAPER, tags="hover"
        )
        name = f"After {vector_name(k - 1)}" if k else "Before any vector"
        words = f"{name}: {found} of {total} faults ({100 * found / total:.2f}%)"
        near_right = x > (left + right) / 2
        label = c.create_text(
            x - 8 if near_right else x + 8,
            bottom - 16,
            text=words,
            anchor="e" if near_right else "w",
            fill=INK,
            tags="hover",
        )
        x1, y1, x2, y2 = c.bbox(label)
        box = c.create_rectangle(
            x1 - 4, y1 - 3, x2 + 4, y2 + 3, fill=PAPER, outline=GRID, tags="hover"
        )
        c.tag_lower(box, label)

    # -- faults tab ----------------------------------------------------------------

    def fill_faults(self) -> None:
        self.table.delete(*self.table.get_children())
        self.drawing.delete("all")
        self.detail.set("Click a fault to see how it is detected.")
        result = self.result
        wanted = self.filter.get()
        for index, fault in enumerate(result.evaluated.faults):
            word = status_word(result, fault)
            if wanted not in ("all faults", word):
                continue
            found = result.detected_by.get(fault.id)
            cell = vector_name(found[0]) if found else word
            label = result.circuit.lines[fault.line].label(result.circuit)
            values = (fault_name(index + 1), label, f"SA{fault.stuck_at}", cell)
            self.table.insert("", "end", iid=str(index), values=values)

    def show_fault(self) -> None:
        chosen = self.table.selection()
        if not chosen:
            return
        fault = self.result.evaluated.faults[int(chosen[0])]
        self.detail.set(describe(self.result, fault))
        self.drawing.delete("all")
        found = self.result.detected_by.get(fault.id)
        effect = None
        if found:
            vector = self.result.vectors[found[0]]
            effect = fault_effect(self.result.circuit, fault, vector)
        if len(self.result.circuit.gates) <= DRAW_GATES:
            self.draw_circuit(fault, effect)
        elif effect:
            self.draw_path(effect)
        box = self.drawing.bbox("all")
        if box:
            region = (box[0] - 15, box[1] - 15, box[2] + 15, box[3] + 15)
            self.drawing.configure(scrollregion=region)
            self.drawing.xview_moveto(0)
            self.drawing.yview_moveto(0)

    def _symbol(
        self,
        x: float,
        y: float,
        kind: GateType,
        name: str,
        changed: bool,
        pins: list[tuple[float, bool]],
    ) -> None:
        """One gate with its name below, or an input terminal.

        pins: for each gate input, its height and whether the fault changes it.
        """
        c = self.drawing
        color = RED if changed else INK
        width = 2 if changed else 1
        bold = ("", 9, "bold")
        if kind is GateType.INPUT:
            c.create_line(x + 26, y, x + REACH, y, fill=color, width=width)
            c.create_oval(
                x + 18, y - 4, x + 26, y + 4, fill=PAPER, outline=color, width=2
            )
            c.create_text(x + 12, y, text=name, anchor="e", fill=INK, font=bold)
            return
        shape = gate_shape(kind)
        for pin_y, pin_changed in pins:
            c.create_line(
                x - REACH,
                pin_y,
                x + shape.input_x(pin_y - y),
                pin_y,
                fill=RED if pin_changed else INK,
                width=2 if pin_changed else 1,
            )
        c.create_line(x + shape.output_x, y, x + REACH, y, fill=color, width=width)
        body = [value for px, py in shape.body for value in (x + px, y + py)]
        c.create_polygon(*body, fill=PAPER, outline=color, width=2)
        if shape.extra:
            back = [value for px, py in shape.extra for value in (x + px, y + py)]
            c.create_line(*back, fill=color, width=2)
        if shape.inverted:
            left = x + TIP
            c.create_oval(
                left,
                y - BUBBLE,
                left + 2 * BUBBLE,
                y + BUBBLE,
                fill=PAPER,
                outline=color,
                width=2,
            )
        c.create_text(x, y + 28, text=name, fill=INK, font=bold)

    def draw_path(self, effect) -> None:
        """A large circuit: only the gates the fault effect goes through."""
        circuit = self.result.circuit
        for i, net_id in enumerate(effect.path):
            net = circuit.nets[net_id]
            x = 40 + COLUMN * i
            if i:
                self.drawing.create_line(
                    x - COLUMN + REACH, 40, x - REACH, 40, fill=RED, width=2
                )
            kind = GateType.INPUT if net.is_pi else circuit.gates[net.driver].type
            changed = effect.good[net_id] != effect.faulty[net_id]
            self._symbol(x, 40, kind, net.name, changed, [(40, True)] if i else [])
            self._value(x + REACH, 14, effect.good[net_id], effect.faulty[net_id])
        self.drawing.create_text(
            6, 90, text="1/0 = correct value / value with the fault", anchor="w"
        )

    def _value(self, x: float, y: float, good: int, faulty: int) -> None:
        changed = good != faulty
        self.drawing.create_text(
            x,
            y,
            text=f"{good}/{faulty}" if changed else str(good),
            anchor="e",
            fill=RED if changed else MUTED,
            font=("", 9, "bold" if changed else "normal"),
        )

    def draw_circuit(self, fault: Fault, effect) -> None:
        """A small circuit: every gate, with the fault effect in red."""
        circuit = self.result.circuit
        plan = layout(circuit)
        line = circuit.lines[fault.line]
        c = self.drawing

        def at(node) -> tuple[float, float]:
            column, row = plan.place[node]
            return 45 + COLUMN * column, 35 + ROW * row

        def wire(net: int, target, end: tuple[float, float], changed: bool) -> None:
            x, y = at(("net", net))
            points = [(x + REACH, y)]
            for node in plan.wire(circuit, net, target)[1:-1]:
                bx, by = at(node)
                points += [(bx - REACH, by), (bx + REACH, by)]
            points.append(end)
            c.create_line(
                *(value for point in points for value in point),
                fill=RED if changed else WIRE,
                width=2 if changed else 1,
            )

        def cross(x: float, y: float) -> None:
            for sign in (1, -1):
                c.create_line(
                    x - 6, y - 6 * sign, x + 6, y + 6 * sign, fill=RED, width=3
                )

        marks = []  # drawn last, so nothing covers them
        pins: dict[int, list[tuple[float, bool]]] = {}  # gate -> its input pins
        for gate in circuit.gates:
            target = ("net", gate.output)
            x, y = at(target)
            for pin, net in enumerate(gate.inputs):
                pin_y = y - 18 + 36 * (pin + 1) / (len(gate.inputs) + 1)
                changed = effect is not None and effect.pin_differs(
                    circuit, gate.id, pin
                )
                wire(net, target, (x - REACH, pin_y), changed)
                pins.setdefault(gate.id, []).append((pin_y, changed))
                if line.sink == (gate.id, pin):
                    marks.append((x - 44, pin_y))
        for po in circuit.pos:
            x, y = at(("po", po))
            changed = effect is not None and effect.good[po] != effect.faulty[po]
            if line.kind is LineKind.PO_BRANCH and line.net == po:
                marks.append((x - 44, y))
                changed = effect is not None
            wire(po, ("po", po), (x - REACH, y), changed)
            color = RED if changed else INK
            c.create_oval(
                x - REACH, y - 4, x - 26, y + 4, fill=PAPER, outline=color, width=2
            )
            c.create_text(x - 20, y, text="output", anchor="w", fill=color)
        for net in circuit.nets:
            x, y = at(("net", net.id))
            kind = GateType.INPUT if net.is_pi else circuit.gates[net.driver].type
            changed = (
                effect is not None and effect.good[net.id] != effect.faulty[net.id]
            )
            gate_pins = [] if net.is_pi else pins[net.driver]
            self._symbol(x, y, kind, net.name, changed, gate_pins)
            if effect is not None:
                above = 14 if net.is_pi else 26
                good, faulty = effect.good[net.id], effect.faulty[net.id]
                self._value(x + REACH, y - above, good, faulty)
        if line.kind is LineKind.STEM:
            x, y = at(("net", line.net))
            marks.append((x + 44, y))
        for mark in marks:
            cross(*mark)
        note = "X = the stuck line."
        if effect is not None:
            note += (
                " Red = wrong because of the fault. 1/0 = correct value / wrong value."
            )
        bottom = 35 + ROW * math.ceil(plan.rows)
        c.create_text(11, bottom, text=note, anchor="w", fill=INK)


def main() -> None:
    if tk is None:
        raise SystemExit("This Python has no Tk, so the window cannot open.")
    window = tk.Tk()
    App(window)
    window.mainloop()


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
