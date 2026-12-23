"""A very small window for FaTA-G: choose a netlist, click Run, get a PDF.

    python -m fatag.gui

It runs the same ATPG, report and self-check as the command line, and saves
the report next to the netlist as <netlist>.report.pdf.
"""

from __future__ import annotations

import os
import queue
import threading
import webbrowser
from datetime import datetime
from pathlib import Path

from fatag.atpg import RANDOM_PATTERNS, run_atpg
from fatag.cli import UsageError, build_arg_parser, load_netlist, make_config
from fatag.coverage import compute_coverage
from fatag.model import NetlistError
from fatag.pdf import text_to_pdf
from fatag.report import render
from fatag.selfcheck import check_report

TIME_LIMIT = "300"  # CPU seconds: the 60 s budget x 5 for Python (spec §9.3)


def make_pdf_report(netlist: Path) -> tuple[Path, str]:
    """Run ATPG on the netlist and save the PDF. Returns (path, summary)."""
    # "--" keeps a file name that starts with "-" from being read as an option.
    args = ["--time-limit", TIME_LIMIT, "--", str(netlist)]
    config = make_config(build_arg_parser().parse_args(args))
    circuit = load_netlist(config)
    result = run_atpg(config, circuit, [], RANDOM_PATTERNS)
    text = render(result, datetime.now())
    problems = check_report(result, text)
    if problems:
        raise RuntimeError("report self-check failed: " + "; ".join(problems))

    out = netlist.with_suffix(".report.pdf")
    tmp = out.with_name(out.name + ".tmp")
    try:
        tmp.write_bytes(text_to_pdf(text))
        os.replace(tmp, out)  # an old PDF stays intact until the new one is ready
    except OSError as e:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(
            f"cannot save {out.name}. If it is open, close it and run again. ({e})"
        ) from e
    cov = compute_coverage(result)
    summary = (
        f"Fault coverage {cov.fault_coverage}, test coverage {cov.test_coverage}, "
        f"{len(result.vectors)} test vectors"
    )
    return out, summary


def error_text(error: Exception) -> str:
    """The same wording as the command line for netlist and file errors."""
    if isinstance(error, (NetlistError, UsageError)):
        return f"ERROR {error.code} line {error.line_no or 0}: {error.message}"
    return f"ERROR: {error}"


def main() -> None:
    import tkinter as tk  # here, so the rest works on a machine without Tk
    from tkinter import filedialog, ttk

    window = tk.Tk()
    window.title("FaTA-G")
    window.resizable(False, False)
    frame = ttk.Frame(window, padding=20)
    frame.grid()

    chosen: list[Path] = []  # the netlist, once one is chosen
    saved: list[Path] = []  # the last PDF
    answers: queue.Queue = queue.Queue()  # worker thread -> window

    file_text = tk.StringVar(value="No file chosen")
    status = tk.StringVar(value="Choose a .bench netlist, then click Run.")

    def choose() -> None:
        name = filedialog.askopenfilename(
            title="Choose a netlist",
            filetypes=[("Netlist", "*.bench"), ("All files", "*.*")],
        )
        if name:
            chosen[:] = [Path(name)]
            file_text.set(chosen[0].name)
            status.set("Ready. Click Run.")
            run_button.config(state="normal")
            open_button.config(state="disabled")

    def work(netlist: Path) -> None:
        """Runs in a second thread, so the window does not freeze."""
        try:
            answers.put(make_pdf_report(netlist))
        except Exception as e:  # shown in the window instead of being lost
            answers.put(e)

    def run() -> None:
        for button in (choose_button, run_button, open_button):
            button.config(state="disabled")
        status.set("Running... a large circuit can take a few minutes.")
        bar.start()
        threading.Thread(target=work, args=(chosen[0],), daemon=True).start()
        window.after(100, wait)

    def wait() -> None:
        """Look for the answer every 0.1 s; only this thread touches the window."""
        try:
            answer = answers.get_nowait()
        except queue.Empty:
            window.after(100, wait)
            return
        bar.stop()
        choose_button.config(state="normal")
        run_button.config(state="normal")
        if isinstance(answer, Exception):
            status.set(error_text(answer))
            return
        path, summary = answer
        saved[:] = [path]
        open_button.config(state="normal")
        status.set(f"{summary}\nSaved: {path}")

    def open_pdf() -> None:
        webbrowser.open(saved[0].resolve().as_uri())

    choose_button = ttk.Button(frame, text="Choose file", command=choose)
    run_button = ttk.Button(frame, text="Run", command=run, state="disabled")
    open_button = ttk.Button(frame, text="Open PDF", command=open_pdf, state="disabled")
    bar = ttk.Progressbar(frame, mode="indeterminate", length=420)
    choose_button.grid(row=0, column=0, sticky="w")
    ttk.Label(frame, textvariable=file_text).grid(row=0, column=1, sticky="w", padx=10)
    run_button.grid(row=1, column=0, sticky="w", pady=10)
    open_button.grid(row=1, column=1, sticky="w", padx=10)
    bar.grid(row=2, column=0, columnspan=2, sticky="we")
    ttk.Label(frame, textvariable=status, wraplength=420).grid(
        row=3, column=0, columnspan=2, sticky="w", pady=(10, 0)
    )
    window.mainloop()


if __name__ == "__main__":
    main()
