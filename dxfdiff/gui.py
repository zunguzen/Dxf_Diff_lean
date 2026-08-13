"""Tkinter GUI for dxfdiff.

Lets a user pick two DXF/DWG files, runs the diff on a background
thread so the UI never freezes, and displays the color-coded overlay
in an embedded matplotlib canvas with pan/zoom, a legend, per-category
visibility toggles and a scrollable list of the individual changes.

The UI is localized (Russian by default, English as an alternative,
switchable from Preferences > Language); the choice is remembered
across runs.
"""

from __future__ import annotations

import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Optional

from . import __version__, i18n
from .core import DiffResult, describe_entity, diff_documents, modification_summary
from .io_utils import SUPPORTED_DXF_VERSIONS, load_document, save_document
from .render import STATUS_STYLE, build_diff_document, render_to_axes, status_layer_filter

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

# Kept in sync with the copyright line in LICENSE - update both together.
_COPYRIGHT_YEAR = 2026
_COPYRIGHT_AUTHOR = "Nikolay Smolin"


def _aci_hex(code: int) -> str:
    return ACI_TO_HEX.get(code, "#000000")


class DxfDiffApp:
    def __init__(self, root: tk.Tk, old_path: Optional[Path] = None, new_path: Optional[Path] = None):
        self.root = root
        self.lang = i18n.load_language()
        self.lang_var = tk.StringVar(value=self.lang)
        self.root.geometry("1200x780")

        self.old_var = tk.StringVar(value=str(old_path) if old_path else "")
        self.new_var = tk.StringVar(value=str(new_path) if new_path else "")
        self.precision_var = tk.IntVar(value=4)
        self.include_paperspace_var = tk.BooleanVar(value=False)
        self.explode_blocks_var = tk.BooleanVar(value=False)
        self.overlay_var = tk.BooleanVar(value=False)
        self.matching_var = tk.StringVar(value="optimal")
        self.status_var = tk.StringVar(value=self.t("status_initial"))

        self.visibility = {status: tk.BooleanVar(value=True) for status in STATUS_STYLE}

        self.old_doc = None
        self.new_doc = None
        self.diff_result: Optional[DiffResult] = None
        self.target_doc = None

        self._build_menu()
        self._build_layout()
        self.root.title(self.t("app_title"))

        if self.old_var.get() and self.new_var.get():
            self.root.after(200, self.run_compare)

    # ------------------------------------------------------------- i18n --
    def t(self, key: str, **kwargs) -> str:
        return i18n.translate(key, self.lang, **kwargs)

    def _file_types(self):
        return [
            (self.t("filetype_dxfdwg"), "*.dxf *.dwg"),
            (self.t("filetype_dxf"), "*.dxf"),
            (self.t("filetype_dwg"), "*.dwg"),
            (self.t("filetype_all"), "*.*"),
        ]

    def set_language(self, lang: str):
        if lang == self.lang:
            return
        self.lang = lang
        self.lang_var.set(lang)
        i18n.save_language(lang)
        self.retranslate()

    def retranslate(self):
        self.root.title(self.t("app_title"))
        self._build_menu()
        self.old_label.config(text=self.t("label_old_file"))
        self.new_label.config(text=self.t("label_new_file"))
        self.precision_label.config(text=self.t("label_precision"))
        self.browse_old_btn.config(text=self.t("btn_browse"))
        self.browse_new_btn.config(text=self.t("btn_browse"))
        self.compare_btn.config(text=self.t("btn_compare"))
        self.paperspace_cb.config(text=self.t("label_include_paperspace"))
        self.explode_blocks_cb.config(text=self.t("label_explode_blocks"))
        self.overlay_cb.config(text=self.t("label_overlay"))
        self.matching_label.config(text=self.t("label_matching"))
        self.legend_frame.config(text=self.t("legend_title"))
        for status, cb in self.legend_checkbuttons.items():
            cb.config(text=self.t(f"status_{status}"))
        self.summary_frame.config(text=self.t("summary_title"))
        self.details_frame.config(text=self.t("details_title"))
        self.details_tree.heading("status", text=self.t("col_status"))
        self.details_tree.heading("detail", text=self.t("col_detail"))

        if self.diff_result is not None:
            self._update_summary()
            self._update_details()
            counts = self.diff_result.counts()
            self.status_var.set(
                self.t(
                    "status_done",
                    u=counts["unchanged"],
                    r=counts["removed"],
                    a=counts["added"],
                    m=counts["modified"],
                )
            )
        else:
            self.status_var.set(self.t("status_initial"))

    # ---------------------------------------------------------- layout --
    def _build_menu(self):
        menubar = tk.Menu(self.root)

        file_menu = tk.Menu(menubar, tearoff=0)
        file_menu.add_command(label=self.t("menu_open_old"), command=self.browse_old)
        file_menu.add_command(label=self.t("menu_open_new"), command=self.browse_new)
        file_menu.add_separator()
        file_menu.add_command(label=self.t("menu_export_diff"), command=self.export_dxf)
        file_menu.add_command(label=self.t("menu_export_image"), command=self.export_image)
        file_menu.add_separator()
        file_menu.add_command(label=self.t("menu_exit"), command=self.root.quit)
        menubar.add_cascade(label=self.t("menu_file"), menu=file_menu)

        prefs_menu = tk.Menu(menubar, tearoff=0)
        lang_menu = tk.Menu(prefs_menu, tearoff=0)
        for code, native_name in i18n.LANGUAGES.items():
            lang_menu.add_radiobutton(
                label=native_name,
                value=code,
                variable=self.lang_var,
                command=lambda c=code: self.set_language(c),
            )
        prefs_menu.add_cascade(label=self.t("menu_language"), menu=lang_menu)
        menubar.add_cascade(label=self.t("menu_preferences"), menu=prefs_menu)

        help_menu = tk.Menu(menubar, tearoff=0)
        help_menu.add_command(label=self.t("menu_about"), command=self._show_about)
        menubar.add_cascade(label=self.t("menu_help"), menu=help_menu)

        self.root.config(menu=menubar)

    def _build_layout(self):
        top = ttk.Frame(self.root, padding=8)
        top.pack(side=tk.TOP, fill=tk.X)

        self.old_label = ttk.Label(top, text=self.t("label_old_file"))
        self.old_label.grid(row=0, column=0, sticky="w")
        ttk.Entry(top, textvariable=self.old_var, width=60).grid(row=0, column=1, sticky="we", padx=4)
        self.browse_old_btn = ttk.Button(top, text=self.t("btn_browse"), command=self.browse_old)
        self.browse_old_btn.grid(row=0, column=2)

        self.new_label = ttk.Label(top, text=self.t("label_new_file"))
        self.new_label.grid(row=1, column=0, sticky="w")
        ttk.Entry(top, textvariable=self.new_var, width=60).grid(row=1, column=1, sticky="we", padx=4)
        self.browse_new_btn = ttk.Button(top, text=self.t("btn_browse"), command=self.browse_new)
        self.browse_new_btn.grid(row=1, column=2)

        self.precision_label = ttk.Label(top, text=self.t("label_precision"))
        self.precision_label.grid(row=0, column=3, padx=(16, 4))
        ttk.Spinbox(top, from_=0, to=10, textvariable=self.precision_var, width=4).grid(row=0, column=4)

        self.compare_btn = ttk.Button(top, text=self.t("btn_compare"), command=self.run_compare)
        self.compare_btn.grid(row=1, column=3, columnspan=2, sticky="we", padx=(16, 0))

        self.paperspace_cb = ttk.Checkbutton(
            top, text=self.t("label_include_paperspace"), variable=self.include_paperspace_var
        )
        self.paperspace_cb.grid(row=2, column=3, columnspan=2, sticky="w", padx=(16, 0), pady=(4, 0))

        self.explode_blocks_cb = ttk.Checkbutton(
            top, text=self.t("label_explode_blocks"), variable=self.explode_blocks_var
        )
        self.explode_blocks_cb.grid(row=2, column=0, columnspan=3, sticky="w", pady=(4, 0))

        self.overlay_cb = ttk.Checkbutton(
            top, text=self.t("label_overlay"), variable=self.overlay_var
        )
        self.overlay_cb.grid(row=3, column=0, columnspan=3, sticky="w", pady=(4, 0))

        self.matching_label = ttk.Label(top, text=self.t("label_matching"))
        self.matching_label.grid(row=3, column=3, sticky="e", padx=(16, 4), pady=(4, 0))
        self.matching_combo = ttk.Combobox(
            top,
            textvariable=self.matching_var,
            values=["optimal", "greedy", "none"],
            state="readonly",
            width=10,
        )
        self.matching_combo.grid(row=3, column=4, sticky="w", pady=(4, 0))

        self.progress = ttk.Progressbar(top, mode="indeterminate")
        self.progress.grid(row=4, column=0, columnspan=5, sticky="we", pady=(6, 0))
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

        class _BlittingPanToolbar(NavigationToolbar2Tk):
            """Same as NavigationToolbar2Tk, but panning shifts the
            already-rendered image directly on the Tk canvas instead of
            doing a full matplotlib redraw on every mouse-move during the
            drag.

            A complex diff can take a couple of seconds to redraw - ezdxf
            and matplotlib recompute exact bounding boxes for curved
            entities (arcs, circles, splines) from scratch on every draw,
            not just once - and the default pan tool repeats that full
            redraw on every pixel of mouse movement, which reads as the
            UI freezing while dragging. Zoom-to-rectangle doesn't have
            this problem (matplotlib already only redraws it once, when
            the mouse is released); this makes panning behave the same
            way: the drag itself becomes a native Tk image translation
            (no matplotlib rendering at all), and exactly one real,
            accurate redraw happens on release.

            Falls back to the default (always-full-redraw) pan behavior
            if the private FigureCanvasTk/NavigationToolbar2 attributes
            this relies on are ever missing or renamed by a future
            matplotlib version - panning stays correct either way, just
            not blit-accelerated.
            """

            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self._pan_home_coords = None
                self._pan_start_xy = None

            def _blit_ready(self) -> bool:
                return (
                    hasattr(self.canvas, "_tkcanvas")
                    and hasattr(self.canvas, "_tkcanvas_image_region")
                    and getattr(self, "_pan_info", None) is not None
                )

            def press_pan(self, event):
                super().press_pan(event)
                self._pan_home_coords = None
                if not self._blit_ready():
                    return
                try:
                    self._pan_home_coords = self.canvas._tkcanvas.coords(
                        self.canvas._tkcanvas_image_region
                    )
                    self._pan_start_xy = (event.x, event.y)
                except Exception:
                    self._pan_home_coords = None

            def drag_pan(self, event):
                if self._pan_home_coords is None or not self._blit_ready():
                    super().drag_pan(event)
                    return
                if event.buttons != {self._pan_info.button}:
                    self.release_pan(None)
                    return
                try:
                    dx = event.x - self._pan_start_xy[0]
                    dy = -(event.y - self._pan_start_xy[1])  # Tk y=0 is top; mpl y=0 is bottom
                    home_x, home_y = self._pan_home_coords
                    self.canvas._tkcanvas.coords(
                        self.canvas._tkcanvas_image_region, home_x + dx, home_y + dy
                    )
                except Exception:
                    self._pan_home_coords = None
                    super().drag_pan(event)

            def release_pan(self, event):
                home_coords, self._pan_home_coords = self._pan_home_coords, None
                pan_info = getattr(self, "_pan_info", None)
                if home_coords is not None and pan_info is not None and event is not None:
                    try:
                        self.canvas._tkcanvas.coords(
                            self.canvas._tkcanvas_image_region, *home_coords
                        )
                        # Axes.drag_pan() computes the new view purely from
                        # the press-time state + this (x, y), so applying it
                        # once here with the final position is equivalent to
                        # the default per-step calls we skipped during drag.
                        for ax in pan_info.axes:
                            ax.drag_pan(pan_info.button, event.key, event.x, event.y)
                    except Exception:
                        pass
                super().release_pan(event)

        self.figure = Figure(figsize=(8, 6))
        self.ax = self.figure.add_subplot(111)
        self.ax.set_aspect("equal")
        self.ax.axis("off")
        self.canvas = FigureCanvasTkAgg(self.figure, master=left)
        self.canvas.get_tk_widget().pack(side=tk.TOP, fill=tk.BOTH, expand=True)
        self.toolbar = _BlittingPanToolbar(self.canvas, left)
        self.toolbar.update()

        # --- right: legend + summary + details ------------------------
        right = ttk.Frame(body, padding=8)
        body.add(right, weight=1)

        self.legend_frame = ttk.LabelFrame(right, text=self.t("legend_title"), padding=6)
        self.legend_frame.pack(side=tk.TOP, fill=tk.X)
        self.legend_checkbuttons = {}
        for status, style in STATUS_STYLE.items():
            row = ttk.Frame(self.legend_frame)
            row.pack(side=tk.TOP, fill=tk.X, pady=1)
            swatch = tk.Canvas(row, width=16, height=16, highlightthickness=1, highlightbackground="#999")
            swatch.pack(side=tk.LEFT, padx=(0, 6))
            swatch.create_rectangle(0, 0, 16, 16, fill=_aci_hex(style["color"]), outline="")
            cb = ttk.Checkbutton(
                row,
                text=self.t(f"status_{status}"),
                variable=self.visibility[status],
                command=self.refresh_render,
            )
            cb.pack(side=tk.LEFT)
            self.legend_checkbuttons[status] = cb

        self.summary_frame = ttk.LabelFrame(right, text=self.t("summary_title"), padding=6)
        self.summary_frame.pack(side=tk.TOP, fill=tk.X, pady=(8, 0))
        self.summary_text = tk.Text(self.summary_frame, height=6, width=36, state=tk.DISABLED)
        self.summary_text.pack(fill=tk.X)

        self.details_frame = ttk.LabelFrame(right, text=self.t("details_title"), padding=6)
        self.details_frame.pack(side=tk.TOP, fill=tk.BOTH, expand=True, pady=(8, 0))
        self.details_tree = ttk.Treeview(
            self.details_frame, columns=("status", "detail"), show="headings", height=15
        )
        self.details_tree.heading("status", text=self.t("col_status"))
        self.details_tree.heading("detail", text=self.t("col_detail"))
        self.details_tree.column("status", width=80, anchor="w")
        self.details_tree.column("detail", width=260, anchor="w")
        vsb = ttk.Scrollbar(self.details_frame, orient="vertical", command=self.details_tree.yview)
        self.details_tree.configure(yscrollcommand=vsb.set)
        self.details_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)

        status_bar = ttk.Label(self.root, textvariable=self.status_var, relief=tk.SUNKEN, anchor="w")
        status_bar.pack(side=tk.BOTTOM, fill=tk.X)

    # ------------------------------------------------------------ actions --
    def browse_old(self):
        path = filedialog.askopenfilename(title=self.t("dialog_select_old"), filetypes=self._file_types())
        if path:
            self.old_var.set(path)

    def browse_new(self):
        path = filedialog.askopenfilename(title=self.t("dialog_select_new"), filetypes=self._file_types())
        if path:
            self.new_var.set(path)

    def run_compare(self):
        if str(self.compare_btn["state"]) == tk.DISABLED:
            return  # a comparison is already running

        old_path = self.old_var.get().strip()
        new_path = self.new_var.get().strip()
        if not old_path or not new_path:
            messagebox.showwarning("dxfdiff", self.t("msg_select_both"))
            return
        if not Path(old_path).exists():
            messagebox.showerror("dxfdiff", self.t("msg_file_not_found", path=old_path))
            return
        if not Path(new_path).exists():
            messagebox.showerror("dxfdiff", self.t("msg_file_not_found", path=new_path))
            return

        self._reset_view()
        self.compare_btn.config(state=tk.DISABLED)
        self.status_var.set(self.t("status_comparing"))
        self.progress.grid()
        self.progress.start(12)
        thread = threading.Thread(
            target=self._compare_worker,
            args=(
                old_path,
                new_path,
                self.precision_var.get(),
                self.include_paperspace_var.get(),
                self.explode_blocks_var.get(),
                self.overlay_var.get(),
                self.matching_var.get(),
            ),
            daemon=True,
        )
        thread.start()

    def _reset_view(self):
        """Wipe any previously rendered drawing/results before a new
        comparison starts, so the old drawing never lingers on screen
        (and stale zoom/pan history doesn't carry over to the new one)."""
        self.old_doc = None
        self.new_doc = None
        self.diff_result = None
        self.target_doc = None

        self.ax.clear()
        self.ax.set_aspect("equal")
        self.ax.axis("off")
        self.canvas.draw_idle()
        self.toolbar.update()  # drops the previous drawing's pan/zoom history

        self.summary_text.config(state=tk.NORMAL)
        self.summary_text.delete("1.0", tk.END)
        self.summary_text.config(state=tk.DISABLED)
        self.details_tree.delete(*self.details_tree.get_children())

    def _report_progress(self, stage_key: str, **kwargs):
        text = self.t(f"progress_{stage_key}", **kwargs)
        self.root.after(0, self.status_var.set, text)

    def _compare_worker(
        self, old_path, new_path, precision, include_paperspace, explode_blocks, overlay, matching
    ):
        try:
            old_doc = load_document(old_path, on_progress=self._report_progress)
            new_doc = load_document(new_path, on_progress=self._report_progress)
            self._report_progress("comparing")
            result = diff_documents(
                old_doc,
                new_doc,
                precision=precision,
                include_paperspace=include_paperspace,
                explode_blocks=explode_blocks,
                matching=matching,
            )
            self._report_progress("building")
            target_doc = build_diff_document(
                result, old_doc, new_doc, include_unchanged=True, overlay=overlay
            )
        except Exception as exc:  # noqa: BLE001 - surface any failure to the user
            self.root.after(0, self._compare_failed, exc)
            return
        self.root.after(0, self._compare_done, old_doc, new_doc, result, target_doc)

    def _compare_failed(self, exc: Exception):
        self.compare_btn.config(state=tk.NORMAL)
        self.progress.stop()
        self.progress.grid_remove()
        self.status_var.set(self.t("status_failed"))
        messagebox.showerror("dxfdiff", self.t("msg_compare_failed", err=exc))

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
            self.t(
                "status_done",
                u=counts["unchanged"],
                r=counts["removed"],
                a=counts["added"],
                m=counts["modified"],
            )
        )

        warning = result.lopsided_warning()
        if warning is not None:
            kind, kwargs = warning
            messagebox.showwarning("dxfdiff", self.t(f"warn_{kind}", **kwargs))

        if result.oversized_groups:
            groups_text = "\n".join(
                self.t("warn_oversized_group_item", dxftype=dxftype, layer=layer, size=size)
                for dxftype, layer, size in result.oversized_groups
            )
            messagebox.showwarning(
                "dxfdiff", self.t("warn_oversized_group", groups=groups_text)
            )

        if result.unbounded_groups:
            groups_text = "\n".join(
                self.t(
                    "warn_unbounded_group_item",
                    dxftype=dxftype,
                    layer=layer,
                    old=old_count,
                    new=new_count,
                )
                for dxftype, layer, old_count, new_count in result.unbounded_groups
            )
            messagebox.showwarning(
                "dxfdiff", self.t("warn_unbounded_group", groups=groups_text)
            )

        audit_errors = getattr(target_doc, "dxfdiff_audit_errors", [])
        if audit_errors:
            shown = audit_errors[:10]
            errors_text = "\n".join(f"- {msg}" for msg in shown)
            if len(audit_errors) > len(shown):
                errors_text += f"\n... (+{len(audit_errors) - len(shown)})"
            messagebox.showwarning("dxfdiff", self.t("warn_dxf_structure", errors=errors_text))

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
            messagebox.showerror("dxfdiff", self.t("msg_render_failed", err=exc))
            return
        self.canvas.draw_idle()
        self.toolbar.update()  # "Home"/back/forward now refer to this drawing's view

    def _update_summary(self):
        counts = self.diff_result.counts()
        self.summary_text.config(state=tk.NORMAL)
        self.summary_text.delete("1.0", tk.END)
        lines = [
            self.t("summary_unchanged", n=counts["unchanged"]),
            self.t("summary_removed", n=counts["removed"]),
            self.t("summary_added", n=counts["added"]),
            self.t("summary_modified", n=counts["modified"]),
        ]
        if self.diff_result.is_identical:
            lines.append("")
            lines.append(self.t("summary_identical"))
        self.summary_text.insert(tk.END, "\n".join(lines))
        self.summary_text.config(state=tk.DISABLED)

    def _update_details(self):
        self.details_tree.delete(*self.details_tree.get_children())
        for e in self.diff_result.removed:
            self.details_tree.insert("", tk.END, values=(self.t("value_removed"), describe_entity(e)))
        for e in self.diff_result.added:
            self.details_tree.insert("", tk.END, values=(self.t("value_added"), describe_entity(e)))
        for old_e, new_e in self.diff_result.modified:
            self.details_tree.insert(
                "", tk.END, values=(self.t("value_modified"), modification_summary(old_e, new_e))
            )

    def export_dxf(self):
        if self.target_doc is None:
            messagebox.showinfo("dxfdiff", self.t("msg_run_compare_first"))
            return

        from ezdxf.lldxf.const import acad_release

        default_version = acad_release.get(self.target_doc.dxfversion)
        result = self._ask_export_options(default_version=default_version)
        if result is None:
            return
        path, version = result

        # Legend checkboxes the user unchecked in the live preview are also
        # turned off (not omitted - still toggleable in a CAD viewer) in the
        # exported file, on an independent copy so the preview/self.target_doc
        # itself is never mutated.
        from .render import with_hidden_layers

        hidden = [status for status, var in self.visibility.items() if not var.get()]
        export_doc = with_hidden_layers(self.target_doc, hidden)

        try:
            save_document(export_doc, path, version=version)
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("dxfdiff", self.t("msg_export_failed", err=exc))
            return
        self.status_var.set(self.t("msg_saved_diff", path=path))

    def _ask_export_options(self, default_version: Optional[str] = None):
        """Single combined dialog for exporting the diff: file path
        (with a Browse... button that opens the native Save As dialog)
        and the DXF/DWG format version, together in one window.
        Returns (path, version), or None if cancelled."""
        dialog = tk.Toplevel(self.root)
        dialog.title(self.t("export_dialog_title"))
        dialog.transient(self.root)
        dialog.resizable(False, False)

        frame = ttk.Frame(dialog, padding=12)
        frame.pack(fill=tk.BOTH, expand=True)

        ttk.Label(frame, text=self.t("export_dialog_path_label")).grid(
            row=0, column=0, columnspan=3, sticky="w"
        )
        new_path = self.new_var.get().strip()
        suggested = Path(new_path).with_name(Path(new_path).stem + "_diff.dxf") if new_path else Path("diff.dxf")
        path_var = tk.StringVar(value=str(suggested))
        path_entry = ttk.Entry(frame, textvariable=path_var, width=44)
        path_entry.grid(row=1, column=0, columnspan=2, sticky="we", pady=(2, 10))

        def browse():
            chosen = filedialog.asksaveasfilename(
                parent=dialog,
                defaultextension=".dxf",
                initialfile=path_var.get() or None,
                filetypes=[(self.t("filetype_dxf"), "*.dxf"), (self.t("filetype_dwg"), "*.dwg")],
            )
            if chosen:
                path_var.set(chosen)

        ttk.Button(frame, text=self.t("btn_browse"), command=browse).grid(
            row=1, column=2, padx=(4, 0), pady=(2, 10)
        )

        ttk.Label(frame, text=self.t("version_dialog_label")).grid(
            row=2, column=0, columnspan=3, sticky="w"
        )
        version_var = tk.StringVar(value=default_version or SUPPORTED_DXF_VERSIONS[-1])
        combo = ttk.Combobox(
            frame,
            textvariable=version_var,
            values=SUPPORTED_DXF_VERSIONS,
            state="readonly",
            width=12,
        )
        combo.grid(row=3, column=0, sticky="w", pady=(2, 4))

        ttk.Label(
            frame, text=self.t("version_dialog_hint"), wraplength=360, foreground="#666"
        ).grid(row=4, column=0, columnspan=3, sticky="w", pady=(0, 12))

        result = {"path": None, "version": None}

        def on_ok():
            path = path_var.get().strip()
            if not path:
                messagebox.showwarning(
                    self.t("export_dialog_title"), self.t("msg_export_path_required"), parent=dialog
                )
                return
            result["path"] = path
            result["version"] = version_var.get()
            dialog.destroy()

        def on_cancel():
            dialog.destroy()

        btn_row = ttk.Frame(frame)
        btn_row.grid(row=5, column=0, columnspan=3, sticky="e")
        ttk.Button(btn_row, text=self.t("btn_cancel"), command=on_cancel).pack(
            side=tk.RIGHT, padx=(4, 0)
        )
        ttk.Button(btn_row, text=self.t("btn_ok"), command=on_ok).pack(side=tk.RIGHT)

        frame.columnconfigure(1, weight=1)

        dialog.protocol("WM_DELETE_WINDOW", on_cancel)
        dialog.bind("<Return>", lambda _e: on_ok())
        dialog.bind("<Escape>", lambda _e: on_cancel())

        dialog.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - dialog.winfo_width()) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - dialog.winfo_height()) // 2
        dialog.geometry(f"+{max(x, 0)}+{max(y, 0)}")

        dialog.grab_set()
        path_entry.focus_set()
        path_entry.icursor(tk.END)
        self.root.wait_window(dialog)

        if result["path"] is None:
            return None
        return result["path"], result["version"]

    def export_image(self):
        if self.target_doc is None:
            messagebox.showinfo("dxfdiff", self.t("msg_run_compare_first"))
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".png",
            filetypes=[(self.t("filetype_png"), "*.png"), (self.t("filetype_svg"), "*.svg")],
        )
        if not path:
            return
        from .render import render_to_file

        hidden = [status for status, var in self.visibility.items() if not var.get()]
        filter_func = status_layer_filter(hidden)
        render_to_file(self.target_doc, path, filter_func=filter_func)
        self.status_var.set(self.t("msg_saved_image", path=path))

    def _show_about(self):
        text = self.t(
            "about_text",
            version=__version__,
            year=_COPYRIGHT_YEAR,
            author=_COPYRIGHT_AUTHOR,
        )
        messagebox.showinfo(self.t("about_title"), text)


def launch(old_path: Optional[Path] = None, new_path: Optional[Path] = None):
    root = tk.Tk()
    DxfDiffApp(root, old_path=old_path, new_path=new_path)
    root.mainloop()
