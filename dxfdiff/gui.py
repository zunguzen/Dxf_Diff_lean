"""Tkinter GUI for dxfdiff.

Lets a user pick two DXF files, runs the diff on a background thread
so the UI never freezes, and displays the color-coded overlay in an
embedded matplotlib canvas with pan/zoom, a legend, per-category
visibility toggles and a scrollable list of the individual changes.
"""

from __future__ import annotations

import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Optional

from .core import DiffResult, describe_entity, diff_documents, modification_summary
from .io_utils import load_document, save_document
from .render import STATUS_STYLE, build_diff_document, render_to_axes, status_layer_filter

FILE_TYPES = [
    ("DXF/DWG files", "*.dxf *.dwg"),
    ("DXF files", "*.dxf"),
    ("DWG files", "*.dwg"),
    ("All files", "*.*"),
]

ACI_TO_HEX = {
    1: "#FF0000",
    2: "#FFFF00",
    3: "#00FF00",
    4: "#00FFFF",
    5: "#0000FF",
    6: "#FF00FF",
    7: "#000000",
    8: "#414141",
    9: "#808080",
    30: "#FF8000",
}


def _aci_hex(code: int) -> str:
    return ACI_TO_HEX.get(code, "#000000")


class DxfDiffApp:
    def __init__(self, root: tk.Tk, old_path: Optional[Path] = None, new_path: Optional[Path] = None):
        self.root = root
        self.root.title("dxfdiff - DXF graphical diff")
        self.root.geometry("1200x780")

        self.old_var = tk.StringVar(value=str(old_path) if old_path else "")
        self.new_var = tk.StringVar(value=str(new_path) if new_path else "")
        self.precision_var = tk.IntVar(value=4)
        self.status_var = tk.StringVar(value="Pick two DXF/DWG files and click Compare.")

        self.visibility = {status: tk.BooleanVar(value=True) for status in STATUS_STYLE}

        self.old_doc = None
        self.new_doc = None
        self.diff_result: Optional[DiffResult] = None
        self.target_doc = None

        self._build_menu()
        self._build_layout()

        if self.old_var.get() and self.new_var.get():
            self.root.after(200, self.run_compare)

    # ---------------------------------------------------------- layout --
    def _build_menu(self):
        menubar = tk.Menu(self.root)
        file_menu = tk.Menu(menubar, tearoff=0)
        file_menu.add_command(label="Open Old File...", command=self.browse_old)
        file_menu.add_command(label="Open New File...", command=self.browse_new)
        file_menu.add_separator()
        file_menu.add_command(label="Export Diff File...", command=self.export_dxf)
        file_menu.add_command(label="Export Image...", command=self.export_image)
        file_menu.add_separator()
        file_menu.add_command(label="Exit", command=self.root.quit)
        menubar.add_cascade(label="File", menu=file_menu)

        help_menu = tk.Menu(menubar, tearoff=0)
        help_menu.add_command(label="About", command=self._show_about)
        menubar.add_cascade(label="Help", menu=help_menu)

        self.root.config(menu=menubar)

    def _build_layout(self):
        top = ttk.Frame(self.root, padding=8)
        top.pack(side=tk.TOP, fill=tk.X)

        ttk.Label(top, text="Old file:").grid(row=0, column=0, sticky="w")
        ttk.Entry(top, textvariable=self.old_var, width=60).grid(row=0, column=1, sticky="we", padx=4)
        ttk.Button(top, text="Browse...", command=self.browse_old).grid(row=0, column=2)

        ttk.Label(top, text="New file:").grid(row=1, column=0, sticky="w")
        ttk.Entry(top, textvariable=self.new_var, width=60).grid(row=1, column=1, sticky="we", padx=4)
        ttk.Button(top, text="Browse...", command=self.browse_new).grid(row=1, column=2)

        ttk.Label(top, text="Precision:").grid(row=0, column=3, padx=(16, 4))
        ttk.Spinbox(top, from_=0, to=10, textvariable=self.precision_var, width=4).grid(row=0, column=4)

        self.compare_btn = ttk.Button(top, text="Compare", command=self.run_compare)
        self.compare_btn.grid(row=1, column=3, columnspan=2, sticky="we", padx=(16, 0))

        self.progress = ttk.Progressbar(top, mode="indeterminate")
        self.progress.grid(row=2, column=0, columnspan=5, sticky="we", pady=(6, 0))
        self.progress.grid_remove()  # hidden until a comparison is running

        top.columnconfigure(1, weight=1)

        body = ttk.Panedwindow(self.root, orient=tk.HORIZONTAL)
        body.pack(side=tk.TOP, fill=tk.BOTH, expand=True)

        # --- left: matplotlib canvas ---------------------------------
        left = ttk.Frame(body)
        body.add(left, weight=3)

        import matplotlib

        matplotlib.use("TkAgg")
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
        from matplotlib.figure import Figure

        self.figure = Figure(figsize=(8, 6))
        self.ax = self.figure.add_subplot(111)
        self.ax.set_aspect("equal")
        self.ax.axis("off")
        self.canvas = FigureCanvasTkAgg(self.figure, master=left)
        self.canvas.get_tk_widget().pack(side=tk.TOP, fill=tk.BOTH, expand=True)
        toolbar = NavigationToolbar2Tk(self.canvas, left)
        toolbar.update()

        # --- right: legend + summary + details ------------------------
        right = ttk.Frame(body, padding=8)
        body.add(right, weight=1)

        legend_frame = ttk.LabelFrame(right, text="Legend / visibility", padding=6)
        legend_frame.pack(side=tk.TOP, fill=tk.X)
        for status, style in STATUS_STYLE.items():
            row = ttk.Frame(legend_frame)
            row.pack(side=tk.TOP, fill=tk.X, pady=1)
            swatch = tk.Canvas(row, width=16, height=16, highlightthickness=1, highlightbackground="#999")
            swatch.pack(side=tk.LEFT, padx=(0, 6))
            swatch.create_rectangle(0, 0, 16, 16, fill=_aci_hex(style["color"]), outline="")
            label = status.replace("_", " ").title()
            cb = ttk.Checkbutton(
                row, text=label, variable=self.visibility[status], command=self.refresh_render
            )
            cb.pack(side=tk.LEFT)

        summary_frame = ttk.LabelFrame(right, text="Summary", padding=6)
        summary_frame.pack(side=tk.TOP, fill=tk.X, pady=(8, 0))
        self.summary_text = tk.Text(summary_frame, height=6, width=36, state=tk.DISABLED)
        self.summary_text.pack(fill=tk.X)

        details_frame = ttk.LabelFrame(right, text="Changes", padding=6)
        details_frame.pack(side=tk.TOP, fill=tk.BOTH, expand=True, pady=(8, 0))
        self.details_tree = ttk.Treeview(
            details_frame, columns=("status", "detail"), show="headings", height=15
        )
        self.details_tree.heading("status", text="Status")
        self.details_tree.heading("detail", text="Detail")
        self.details_tree.column("status", width=80, anchor="w")
        self.details_tree.column("detail", width=260, anchor="w")
        vsb = ttk.Scrollbar(details_frame, orient="vertical", command=self.details_tree.yview)
        self.details_tree.configure(yscrollcommand=vsb.set)
        self.details_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)

        status_bar = ttk.Label(self.root, textvariable=self.status_var, relief=tk.SUNKEN, anchor="w")
        status_bar.pack(side=tk.BOTTOM, fill=tk.X)

    # ------------------------------------------------------------ actions --
    def browse_old(self):
        path = filedialog.askopenfilename(title="Select old file", filetypes=FILE_TYPES)
        if path:
            self.old_var.set(path)

    def browse_new(self):
        path = filedialog.askopenfilename(title="Select new file", filetypes=FILE_TYPES)
        if path:
            self.new_var.set(path)

    def run_compare(self):
        old_path = self.old_var.get().strip()
        new_path = self.new_var.get().strip()
        if not old_path or not new_path:
            messagebox.showwarning("dxfdiff", "Please select both an old and a new DXF file.")
            return
        if not Path(old_path).exists():
            messagebox.showerror("dxfdiff", f"File not found:\n{old_path}")
            return
        if not Path(new_path).exists():
            messagebox.showerror("dxfdiff", f"File not found:\n{new_path}")
            return

        self.compare_btn.config(state=tk.DISABLED)
        self.status_var.set("Comparing...")
        self.progress.grid()
        self.progress.start(12)
        thread = threading.Thread(
            target=self._compare_worker, args=(old_path, new_path, self.precision_var.get()), daemon=True
        )
        thread.start()

    def _report_progress(self, message: str):
        self.root.after(0, self.status_var.set, message)

    def _compare_worker(self, old_path, new_path, precision):
        try:
            old_doc = load_document(old_path, on_progress=self._report_progress)
            new_doc = load_document(new_path, on_progress=self._report_progress)
            self._report_progress("Comparing entities...")
            result = diff_documents(old_doc, new_doc, precision=precision)
            self._report_progress("Building diff drawing...")
            target_doc = build_diff_document(result, old_doc, new_doc, include_unchanged=True)
        except Exception as exc:  # noqa: BLE001 - surface any failure to the user
            self.root.after(0, self._compare_failed, exc)
            return
        self.root.after(0, self._compare_done, old_doc, new_doc, result, target_doc)

    def _compare_failed(self, exc: Exception):
        self.compare_btn.config(state=tk.NORMAL)
        self.progress.stop()
        self.progress.grid_remove()
        self.status_var.set("Failed.")
        messagebox.showerror("dxfdiff", f"Comparison failed:\n{exc}")

    def _compare_done(self, old_doc, new_doc, result: DiffResult, target_doc):
        self.old_doc, self.new_doc = old_doc, new_doc
        self.diff_result = result
        self.target_doc = target_doc
        self.compare_btn.config(state=tk.NORMAL)
        self.progress.stop()
        self.progress.grid_remove()
        self._update_summary()
        self._update_details()
        self.refresh_render()
        counts = result.counts()
        self.status_var.set(
            f"Done. unchanged={counts['unchanged']} removed={counts['removed']} "
            f"added={counts['added']} modified={counts['modified']}"
        )

    def refresh_render(self):
        if self.target_doc is None:
            return
        hidden = [status for status, var in self.visibility.items() if not var.get()]
        filter_func = status_layer_filter(hidden)
        self.ax.clear()
        self.ax.set_aspect("equal")
        self.ax.axis("off")
        try:
            render_to_axes(self.target_doc, self.ax, filter_func=filter_func)
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("dxfdiff", f"Rendering failed:\n{exc}")
            return
        self.canvas.draw_idle()

    def _update_summary(self):
        counts = self.diff_result.counts()
        self.summary_text.config(state=tk.NORMAL)
        self.summary_text.delete("1.0", tk.END)
        lines = [
            f"Unchanged : {counts['unchanged']}",
            f"Removed   : {counts['removed']}",
            f"Added     : {counts['added']}",
            f"Modified  : {counts['modified']}",
        ]
        if self.diff_result.is_identical:
            lines.append("")
            lines.append("Drawings are identical.")
        self.summary_text.insert(tk.END, "\n".join(lines))
        self.summary_text.config(state=tk.DISABLED)

    def _update_details(self):
        self.details_tree.delete(*self.details_tree.get_children())
        for e in self.diff_result.removed:
            self.details_tree.insert("", tk.END, values=("removed", describe_entity(e)))
        for e in self.diff_result.added:
            self.details_tree.insert("", tk.END, values=("added", describe_entity(e)))
        for old_e, new_e in self.diff_result.modified:
            self.details_tree.insert("", tk.END, values=("modified", modification_summary(old_e, new_e)))

    def export_dxf(self):
        if self.target_doc is None:
            messagebox.showinfo("dxfdiff", "Run a comparison first.")
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".dxf",
            filetypes=[("DXF files", "*.dxf"), ("DWG files", "*.dwg")],
        )
        if not path:
            return
        try:
            save_document(self.target_doc, path)
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("dxfdiff", f"Export failed:\n{exc}")
            return
        self.status_var.set(f"Diff file saved to {path}")

    def export_image(self):
        if self.target_doc is None:
            messagebox.showinfo("dxfdiff", "Run a comparison first.")
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".png", filetypes=[("PNG image", "*.png"), ("SVG image", "*.svg")]
        )
        if not path:
            return
        from .render import render_to_file

        hidden = [status for status, var in self.visibility.items() if not var.get()]
        filter_func = status_layer_filter(hidden)
        render_to_file(self.target_doc, path, filter_func=filter_func)
        self.status_var.set(f"Diff image saved to {path}")

    def _show_about(self):
        messagebox.showinfo(
            "About dxfdiff",
            "dxfdiff - graphical diff for DXF drawings\n"
            "Built with ezdxf and matplotlib.\n\n"
            "Colors: gray=unchanged, red=removed, green=added, "
            "orange=modified(old), cyan=modified(new).",
        )


def launch(old_path: Optional[Path] = None, new_path: Optional[Path] = None):
    root = tk.Tk()
    DxfDiffApp(root, old_path=old_path, new_path=new_path)
    root.mainloop()
