"""Tkinter desktop app: pick countries/years/indicators, fetch World Bank data, export to Excel."""

import datetime
import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

from app import config
from app.api import fetch_data, WorldBankAPIError
from app.countries import get_countries
from app.indicator_catalog import load_or_fetch_catalog, refresh_catalog, search_indicators

CURRENT_YEAR = datetime.date.today().year


def _status_style(text: str) -> tuple[str, str]:
    """Pick (background, foreground) colors for a status badge based on message content."""
    lowered = text.lower()
    if "fail" in lowered or "error" in lowered:
        return "#C62828", "white"  # red
    if "no data" in lowered:
        return "#B26A00", "white"  # amber
    if "ready" in lowered or "fetched" in lowered or "loaded" in lowered or "added" in lowered:
        return "#2E7D32", "white"  # green
    return "#1565C0", "white"  # blue (in-progress)


def _apply_status_style(label: tk.Label, text: str):
    bg, fg = _status_style(text)
    label.configure(bg=bg, fg=fg)


def _format_cell(v):
    """Format a result table cell: numeric values get magnitude-based precision
    (#0.00 below 100, #,##0.0 from 100 to 1000, #,##0 above 1000); everything else passes through."""
    if v is None or (isinstance(v, float) and v != v):
        return ""
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        abs_v = abs(v)
        if abs_v < 100:
            return f"{v:,.2f}"
        if abs_v < 1000:
            return f"{v:,.1f}"
        return f"{v:,.0f}"
    return v


def _make_excel_icon() -> tk.PhotoImage:
    """Small green spreadsheet-style icon for the Export to Excel button."""
    size = 16
    icon = tk.PhotoImage(width=size, height=size)
    green = "#1D6F42"
    white = "#FFFFFF"
    icon.put(green, to=(0, 0, size, size))
    for x in range(0, size, 4):
        icon.put(white, to=(x, 0, x + 1, size))
    for y in range(0, size, 4):
        icon.put(white, to=(0, y, size, y + 1))
    return icon


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("World Bank DataBank Explorer")
        self.geometry("900x700")

        self.countries: list[dict] = []
        self.country_name_to_code: dict[str, str] = {}
        self.indicators: list[dict] = config.load_indicators()
        self.indicator_vars: dict[str, tk.BooleanVar] = {}
        self.results_df = None

        style = ttk.Style(self)
        style.configure("Small.TButton", padding=(4, 2), font=("TkDefaultFont", 8))

        self._build_layout()
        self._load_countries_async()

    # ---------- layout ----------

    def _build_layout(self):
        top = ttk.Frame(self, padding=8)
        top.pack(side=tk.TOP, fill=tk.X)

        self._build_countries_panel(top)
        self._build_years_panel(top)
        self._build_indicators_panel(top)

        run_frame = ttk.Frame(self, padding=(8, 0))
        run_frame.pack(side=tk.TOP, fill=tk.X)
        self.run_button = ttk.Button(run_frame, text="Run", command=self._on_run)
        self.run_button.pack(side=tk.LEFT)
        self.export_icon = _make_excel_icon()
        self.export_button = ttk.Button(run_frame, text=" Export to Excel", image=self.export_icon,
                                         compound=tk.LEFT, command=self._on_export, state=tk.DISABLED)
        self.export_button.pack(side=tk.LEFT, padx=8)
        self.status_var = tk.StringVar(value="Loading countries...")
        self.status_label = tk.Label(run_frame, textvariable=self.status_var, padx=8, pady=2)
        self.status_label.pack(side=tk.LEFT, padx=8)
        _apply_status_style(self.status_label, self.status_var.get())
        self.status_var.trace_add("write", lambda *_: _apply_status_style(self.status_label, self.status_var.get()))
        self.progress = ttk.Progressbar(run_frame, mode="determinate", length=140)

        results_frame = ttk.Frame(self, padding=8)
        results_frame.pack(side=tk.TOP, fill=tk.BOTH, expand=True)
        self.tree = ttk.Treeview(results_frame, show="headings")
        vsb = ttk.Scrollbar(results_frame, orient=tk.VERTICAL, command=self.tree.yview)
        hsb = ttk.Scrollbar(results_frame, orient=tk.HORIZONTAL, command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        results_frame.rowconfigure(0, weight=1)
        results_frame.columnconfigure(0, weight=1)

    def _build_countries_panel(self, parent):
        frame = ttk.LabelFrame(parent, text="Countries", padding=6)
        frame.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 8))

        self.country_filter_var = tk.StringVar()
        entry = ttk.Entry(frame, textvariable=self.country_filter_var, width=24)
        entry.pack(fill=tk.X)
        entry.bind("<KeyRelease>", lambda e: self._refresh_country_list())

        list_frame = ttk.Frame(frame)
        list_frame.pack(fill=tk.BOTH, expand=True, pady=(4, 0))
        self.country_listbox = tk.Listbox(list_frame, selectmode=tk.EXTENDED, exportselection=False, width=28, height=18)
        sb = ttk.Scrollbar(list_frame, orient=tk.VERTICAL, command=self.country_listbox.yview)
        self.country_listbox.configure(yscrollcommand=sb.set)
        self.country_listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb.pack(side=tk.LEFT, fill=tk.Y)

    def _build_years_panel(self, parent):
        frame = ttk.LabelFrame(parent, text="Years", padding=6)
        frame.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 8))

        range_frame = ttk.Frame(frame)
        range_frame.pack(fill=tk.X)
        ttk.Label(range_frame, text="From").grid(row=0, column=0)
        ttk.Label(range_frame, text="To").grid(row=0, column=1)
        self.year_from_var = tk.IntVar(value=CURRENT_YEAR)
        self.year_to_var = tk.IntVar(value=CURRENT_YEAR)
        from_spin = ttk.Spinbox(range_frame, from_=1960, to=CURRENT_YEAR, width=6, textvariable=self.year_from_var,
                                 command=self._refresh_year_list)
        to_spin = ttk.Spinbox(range_frame, from_=1960, to=CURRENT_YEAR, width=6, textvariable=self.year_to_var,
                               command=self._refresh_year_list)
        from_spin.grid(row=1, column=0, padx=2)
        to_spin.grid(row=1, column=1, padx=2)
        from_spin.bind("<KeyRelease>", lambda e: self._refresh_year_list())
        to_spin.bind("<KeyRelease>", lambda e: self._refresh_year_list())

        list_frame = ttk.Frame(frame)
        list_frame.pack(fill=tk.BOTH, expand=True, pady=(6, 0))
        self.year_listbox = tk.Listbox(list_frame, selectmode=tk.EXTENDED, exportselection=False, width=14, height=16)
        sb = ttk.Scrollbar(list_frame, orient=tk.VERTICAL, command=self.year_listbox.yview)
        self.year_listbox.configure(yscrollcommand=sb.set)
        self.year_listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb.pack(side=tk.LEFT, fill=tk.Y)

        self._refresh_year_list()

    def _build_indicators_panel(self, parent):
        frame = ttk.LabelFrame(parent, text="Indicators", padding=6)
        frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.indicators_list_frame = ttk.Frame(frame)
        self.indicators_list_frame.pack(fill=tk.BOTH, expand=True)
        self._render_indicator_checklist()

        ttk.Button(frame, text="Search all indicators...", style="Small.TButton",
                   command=self._open_indicator_browser).pack(side=tk.BOTTOM, anchor="e", pady=(6, 0))

    # ---------- countries ----------

    def _load_countries_async(self):
        def worker():
            try:
                countries = get_countries()
            except Exception as exc:
                self.after(0, lambda: self.status_var.set(f"Failed to load countries: {exc}"))
                return
            self.after(0, lambda: self._on_countries_loaded(countries))

        threading.Thread(target=worker, daemon=True).start()

    def _on_countries_loaded(self, countries):
        self.countries = countries
        self.country_name_to_code = {c["name"]: c["code"] for c in countries}
        self.status_var.set("Ready")
        self._refresh_country_list()

    def _refresh_country_list(self):
        query = self.country_filter_var.get().strip().lower()
        self.country_listbox.delete(0, tk.END)
        for c in self.countries:
            if query in c["name"].lower():
                self.country_listbox.insert(tk.END, c["name"])

    # ---------- years ----------

    def _refresh_year_list(self):
        try:
            year_from = int(self.year_from_var.get())
            year_to = int(self.year_to_var.get())
        except (tk.TclError, ValueError):
            return
        if year_from > year_to:
            year_from, year_to = year_to, year_from

        self.year_listbox.delete(0, tk.END)
        for year in range(year_from, year_to + 1):
            self.year_listbox.insert(tk.END, str(year))
        self.year_listbox.select_set(0, tk.END)

    # ---------- indicators ----------

    def _render_indicator_checklist(self):
        for widget in self.indicators_list_frame.winfo_children():
            widget.destroy()
        self.indicator_vars = {}

        for ind in self.indicators:
            row = ttk.Frame(self.indicators_list_frame)
            row.pack(fill=tk.X, anchor="w")
            var = tk.BooleanVar(value=True)
            self.indicator_vars[ind["code"]] = var
            ttk.Checkbutton(row, text=f'{ind["label"]} ({ind["code"]})', variable=var).pack(side=tk.LEFT, anchor="w")
            ttk.Button(row, text="x", width=2,
                       command=lambda code=ind["code"]: self._remove_indicator(code)).pack(side=tk.RIGHT)

    def _remove_indicator(self, code: str):
        self.indicators = config.remove_indicator(code)
        self._render_indicator_checklist()

    def _open_indicator_browser(self):
        IndicatorBrowser(self, on_added=self._on_indicators_added)

    def _on_indicators_added(self):
        self.indicators = config.load_indicators()
        self._render_indicator_checklist()

    # ---------- run / export ----------

    def _selected_country_codes(self) -> list[str]:
        names = [self.country_listbox.get(i) for i in self.country_listbox.curselection()]
        return [self.country_name_to_code[n] for n in names]

    def _selected_years(self) -> list[int]:
        return [int(self.year_listbox.get(i)) for i in self.year_listbox.curselection()]

    def _selected_indicators(self) -> list[dict]:
        return [ind for ind in self.indicators if self.indicator_vars.get(ind["code"], tk.BooleanVar(value=False)).get()]

    def _on_run(self):
        countries = self._selected_country_codes()
        years = self._selected_years()
        indicators = self._selected_indicators()

        if not countries:
            messagebox.showerror("Missing selection", "Select at least one country.")
            return
        if not years:
            messagebox.showerror("Missing selection", "Select at least one year.")
            return
        if not indicators:
            messagebox.showerror("Missing selection", "Select at least one indicator.")
            return

        total = len(indicators)
        self.run_button.config(state=tk.DISABLED)
        self.export_button.config(state=tk.DISABLED)
        self.status_var.set(f"Fetching data... (0/{total} indicators)")
        self.progress.config(maximum=total, value=0)
        self.progress.pack(side=tk.LEFT, padx=8)
        self._fetch_start_time = time.time()

        def on_progress(done, total):
            elapsed = time.time() - self._fetch_start_time
            remaining = max(elapsed / done * (total - done), 0)

            def update():
                self.progress.config(value=done)
                if done < total:
                    self.status_var.set(
                        f"Fetching data... ({done}/{total} indicators, ~{remaining:.0f}s remaining)")

            self.after(0, update)

        def worker():
            try:
                df = fetch_data(countries, indicators, years, on_progress=on_progress)
            except (WorldBankAPIError, Exception) as exc:
                self.after(0, lambda: self._on_run_error(exc))
                return
            self.after(0, lambda: self._on_run_done(df, time.time() - self._fetch_start_time))

        threading.Thread(target=worker, daemon=True).start()

    def _on_run_error(self, exc):
        self.progress.pack_forget()
        self.run_button.config(state=tk.NORMAL)
        self.status_var.set("Error")
        messagebox.showerror("Fetch failed", str(exc))

    def _on_run_done(self, df, elapsed):
        self.progress.pack_forget()
        self.run_button.config(state=tk.NORMAL)
        self.results_df = df
        self._populate_results_table(df)
        if df.empty:
            self.status_var.set(f"No data found for that selection ({elapsed:.1f}s).")
            self.export_button.config(state=tk.DISABLED)
        else:
            self.status_var.set(f"{len(df)} row(s) fetched in {elapsed:.1f}s.")
            self.export_button.config(state=tk.NORMAL)

    def _populate_results_table(self, df):
        self.tree.delete(*self.tree.get_children())
        columns = list(df.columns)
        self.tree["columns"] = columns
        for col in columns:
            self.tree.heading(col, text=col)
            self.tree.column(col, width=140, anchor="center")
        for _, row in df.iterrows():
            values = [_format_cell(v) for v in row]
            self.tree.insert("", tk.END, values=values)

    def _on_export(self):
        if self.results_df is None or self.results_df.empty:
            return
        path = filedialog.asksaveasfilename(defaultextension=".xlsx",
                                             filetypes=[("Excel Workbook", "*.xlsx")])
        if not path:
            return
        try:
            self.results_df.to_excel(path, index=False)
        except Exception as exc:
            messagebox.showerror("Export failed", str(exc))
            return
        messagebox.showinfo("Export complete", f"Saved to {path}")


class IndicatorBrowser(tk.Toplevel):
    """Modal window to search the full World Bank indicator catalog and add picks to indicators.json."""

    def __init__(self, parent: App, on_added):
        super().__init__(parent)
        self.parent = parent
        self.on_added = on_added
        self.catalog: list[dict] = []

        self.title("Search all indicators")
        self.geometry("800x500")
        self.transient(parent)

        top = ttk.Frame(self, padding=6)
        top.pack(side=tk.TOP, fill=tk.X)
        self.search_var = tk.StringVar()
        entry = ttk.Entry(top, textvariable=self.search_var)
        entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        entry.bind("<KeyRelease>", lambda e: self._refresh_results())
        ttk.Button(top, text="Refresh catalog", command=self._refresh_catalog_async).pack(side=tk.LEFT, padx=(6, 0))

        self.status_var = tk.StringVar(value="Loading indicator catalog...")
        self.status_label = tk.Label(self, textvariable=self.status_var, padx=6, pady=2, anchor="w")
        self.status_label.pack(side=tk.TOP, fill=tk.X)
        _apply_status_style(self.status_label, self.status_var.get())
        self.status_var.trace_add("write", lambda *_: _apply_status_style(self.status_label, self.status_var.get()))

        table_frame = ttk.Frame(self, padding=6)
        table_frame.pack(side=tk.TOP, fill=tk.BOTH, expand=True)
        self.results_tree = ttk.Treeview(table_frame, columns=("code", "name", "topic"), show="headings",
                                          selectmode="extended")
        for col, width in (("code", 160), ("name", 380), ("topic", 160)):
            self.results_tree.heading(col, text=col.capitalize())
            self.results_tree.column(col, width=width)
        vsb = ttk.Scrollbar(table_frame, orient=tk.VERTICAL, command=self.results_tree.yview)
        self.results_tree.configure(yscrollcommand=vsb.set)
        self.results_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vsb.pack(side=tk.LEFT, fill=tk.Y)

        bottom = ttk.Frame(self, padding=6)
        bottom.pack(side=tk.TOP, fill=tk.X)
        ttk.Button(bottom, text="Add to my indicators", command=self._add_selected).pack(side=tk.RIGHT)

        self._load_catalog_async()

    def _load_catalog_async(self):
        def worker():
            try:
                catalog = load_or_fetch_catalog()
            except Exception as exc:
                self.after(0, lambda: self.status_var.set(f"Failed to load catalog: {exc}"))
                return
            self.after(0, lambda: self._on_catalog_loaded(catalog))

        threading.Thread(target=worker, daemon=True).start()

    def _refresh_catalog_async(self):
        self.status_var.set("Refreshing indicator catalog...")

        def worker():
            try:
                catalog = refresh_catalog()
            except Exception as exc:
                self.after(0, lambda: self.status_var.set(f"Failed to refresh catalog: {exc}"))
                return
            self.after(0, lambda: self._on_catalog_loaded(catalog))

        threading.Thread(target=worker, daemon=True).start()

    def _on_catalog_loaded(self, catalog):
        self.catalog = catalog
        self.status_var.set(f"{len(catalog)} indicators loaded.")
        self._refresh_results()

    def _refresh_results(self):
        self.results_tree.delete(*self.results_tree.get_children())
        if not self.catalog:
            return
        matches = search_indicators(self.catalog, self.search_var.get())
        for ind in matches:
            self.results_tree.insert("", tk.END, values=(ind["code"], ind["name"], ind["topic"]))

    def _add_selected(self):
        selected_ids = self.results_tree.selection()
        if not selected_ids:
            messagebox.showerror("Nothing selected", "Select one or more indicators to add.", parent=self)
            return
        new_indicators = []
        for item_id in selected_ids:
            code, name, _topic = self.results_tree.item(item_id, "values")
            new_indicators.append({"code": code, "label": name})
        config.add_indicators(new_indicators)
        self.on_added()
        messagebox.showinfo("Added", f"Added {len(new_indicators)} indicator(s).", parent=self)
