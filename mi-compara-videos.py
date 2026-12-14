import os
import tkinter as tk
from tkinter import ttk, messagebox

from ui_components import DirectoryColumn
from comparison_worker import run_comparison_job
from row_renderer import render_episode_card
from config_manager import save_app_config, load_app_config, build_quality_summary_text
from urls_dialog import show_urls_dialog

class MediaComparatorApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Comparador Visual y Técnico de Archivos Multimedia")
        self.root.geometry("1440x880")

        self.columns, self.image_references, self.popup_image_references = [], [], []
        self.ui_thumb_widgets, self.processed_rows = {}, []
        self._loading_config, self._current_job_id = False, 0
        self.episode_urls = []

        self._build_ui()
        self.load_config()

    def _build_ui(self):
        ctrl = ttk.Frame(self.root, padding=(10, 10, 10, 4))
        ctrl.pack(fill="x")

        ttk.Button(ctrl, text="➕ Añadir Directorio", command=self.add_column).pack(side="left", padx=4)
        ttk.Button(ctrl, text="🗑️ Borrar Directorios", command=self.clear_directories).pack(side="left", padx=4)
        ttk.Button(ctrl, text="🌐 Listas URL", command=lambda: show_urls_dialog(self)).pack(side="left", padx=4)
        self.btn_compare = ttk.Button(ctrl, text="🔍 Comparar Archivos", command=self.start_comparison)
        self.btn_compare.pack(side="left", padx=10)

        ttk.Label(ctrl, text="Emparejar:").pack(side="left", padx=(6, 3))
        self.match_mode_var = tk.StringVar(value="Visual (Contenido)")
        ttk.Combobox(
            ctrl, textvariable=self.match_mode_var,
            values=["Visual (Contenido)", "Lista Web (URLs)", "Título (Difuso)", "Nombre (S01E01 / 1x01)"],
            state="readonly", width=21
        ).pack(side="left")

        ttk.Label(ctrl, text="Puntos:").pack(side="left", padx=(8, 3))
        self.num_points_var = tk.StringVar(value="4")
        pts_sb = ttk.Spinbox(ctrl, from_=4, to=400, increment=4, textvariable=self.num_points_var, width=5, command=self.save_config)
        pts_sb.pack(side="left")
        pts_sb.bind("<FocusOut>", lambda e: self.save_config())

        ttk.Label(ctrl, text="Rango:").pack(side="left", padx=(8, 3))
        self.scan_range_var = tk.StringVar(value="±5s")
        ttk.Combobox(ctrl, textvariable=self.scan_range_var, values=["±5s", "±15s", "±30s", "±60s", "±90s"], state="readonly", width=5).pack(side="left")

        self.status_var = tk.StringVar(value="Listo.")
        ttk.Label(ctrl, textvariable=self.status_var, foreground="gray").pack(side="left", padx=10)

        self.progress_frame = ttk.Frame(self.root, padding=(15, 2, 15, 6))
        self.progress_var = tk.DoubleVar(value=0.0)
        ttk.Progressbar(self.progress_frame, variable=self.progress_var, maximum=100.0).pack(side="left", fill="x", expand=True, padx=(0, 10))
        self.progress_pct_var = tk.StringVar(value="0%")
        ttk.Label(self.progress_frame, textvariable=self.progress_pct_var, width=6, font=("Segoe UI", 9, "bold")).pack(side="right")

        self.dirs_container = ttk.Frame(self.root, padding=(10, 4, 10, 6))
        self.dirs_container.pack(fill="x")

        self.summary_frame = ttk.LabelFrame(self.root, text="🏆 Resumen de Calidad Visual (Victorias por Directorio)", padding=(10, 4))
        self.summary_var = tk.StringVar(value="")
        ttk.Label(self.summary_frame, textvariable=self.summary_var, font=("Segoe UI", 9, "bold"), foreground="#0052cc").pack(anchor="w")

        wrapper = ttk.Frame(self.root)
        wrapper.pack(fill="both", expand=True, padx=10, pady=5)

        self.canvas = tk.Canvas(wrapper, bg="#f4f4f4")
        v_scroll = ttk.Scrollbar(wrapper, orient="vertical", command=self.canvas.yview)
        h_scroll = ttk.Scrollbar(wrapper, orient="horizontal", command=self.canvas.xview)

        self.scrollable_frame = ttk.Frame(self.canvas)
        self.canvas_window = self.canvas.create_window((0, 0), window=self.scrollable_frame, anchor="nw")
        self.scrollable_frame.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfig(self.canvas_window, width=max(e.width, len(self.columns) * 380)))
        self.canvas.configure(yscrollcommand=v_scroll.set, xscrollcommand=h_scroll.set)

        v_scroll.pack(side="right", fill="y")
        h_scroll.pack(side="bottom", fill="x")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.canvas.bind_all("<MouseWheel>", lambda e: self.canvas.yview_scroll(int(-1 * (e.delta / 120)), "units"))

    def _show_progress(self, val=0.0, text=None):
        if not self.progress_frame.winfo_ismapped():
            self.progress_frame.pack(fill="x", before=self.dirs_container)
        self.progress_var.set(val)
        self.progress_pct_var.set(f"{int(val)}%")
        if text:
            self.status_var.set(text)

    def _hide_progress(self):
        if self.progress_frame.winfo_ismapped():
            self.progress_frame.pack_forget()

    def _update_quality_summary(self):
        txt = build_quality_summary_text(self.columns, self.processed_rows)
        if not txt:
            self.summary_frame.pack_forget()
            return
        if not self.summary_frame.winfo_ismapped():
            self.summary_frame.pack(fill="x", padx=15, pady=(0, 4), after=self.dirs_container)
        self.summary_var.set(txt)

    def save_config(self):
        if not self._loading_config:
            save_app_config(self.columns, self.num_points_var.get(), self.episode_urls)

    def load_config(self):
        self._loading_config = True
        saved, pts, urls = load_app_config()
        self.num_points_var.set(str(pts))
        self.episode_urls = urls
        for p in (saved if len(saved) >= 2 else [saved[0] if saved else "", ""]):
            self.add_column(p)
        self._loading_config = False

    def clear_directories(self):
        self._current_job_id += 1
        self._loading_config = True
        for c in self.columns:
            c.frame.destroy()
        self.columns.clear()
        self._reset_results_view()
        self.btn_compare.config(state="normal")
        self.add_column()
        self.add_column()
        self._loading_config = False
        self.save_config()
        self.status_var.set("Directorios borrados y restablecidos a 2 columnas.")

    def _reset_results_view(self):
        for w in self.scrollable_frame.winfo_children():
            w.destroy()
        self.image_references.clear()
        self.ui_thumb_widgets.clear()
        self.processed_rows.clear()
        self._hide_progress()
        self.summary_frame.pack_forget()

    def add_column(self, initial_path=""):
        col = DirectoryColumn(self.dirs_container, len(self.columns), self.remove_column, self.save_config, initial_path)
        col.frame.pack(side="left", fill="x", expand=True, padx=5)
        self.columns.append(col)
        for i, c in enumerate(self.columns):
            c.update_title(i)
        self.save_config()

    def remove_column(self, col):
        if len(self.columns) <= 1:
            messagebox.showwarning("Aviso", "Debe haber al menos un directorio.")
            return
        col.frame.destroy()
        self.columns.remove(col)
        for i, c in enumerate(self.columns):
            c.update_title(i)
        self.save_config()

    def redraw_all_rows(self):
        paths = [c.path_var.get().strip() for c in self.columns]
        for w in self.scrollable_frame.winfo_children():
            w.destroy()
        self.image_references.clear()
        self.ui_thumb_widgets.clear()
        for r_data in self.processed_rows:
            render_episode_card(self, paths, r_data, append_to_list=False)
        self._update_quality_summary()

    def start_comparison(self):
        self.save_config()
        paths = [c.path_var.get().strip() for c in self.columns]
        if not any(os.path.isdir(p) for p in paths):
            messagebox.showerror("Error", "Selecciona al menos un directorio válido.")
            return

        self._current_job_id += 1
        job_id = self._current_job_id
        self.btn_compare.config(state="disabled")
        self._reset_results_view()
        self._show_progress(0.0, "Buscando y emparejando episodios...")

        try:
            pts = max(4, min(400, int(self.num_points_var.get())))
        except ValueError:
            pts = 4
        self.num_points_var.set(str(pts))

        raw_m = self.match_mode_var.get()
        mode = "visual" if "Visual" in raw_m else ("web" if "Web" in raw_m else ("titulo" if "Título" in raw_m else "nombre"))
        self.canvas.update_idletasks()
        self.canvas.itemconfig(self.canvas_window, width=max(self.canvas.winfo_width(), len(paths) * 380))
        run_comparison_job(self, paths, job_id, pts, match_mode=mode, episode_urls=self.episode_urls)

    def _append_row_ui(self, paths, row_data, job_id):
        if job_id == self._current_job_id:
            render_episode_card(self, paths, row_data, append_to_list=True)
            self._update_quality_summary()

    def _on_finished(self, total_rows, job_id):
        if job_id != self._current_job_id:
            return
        if total_rows == 0:
            ttk.Label(self.scrollable_frame, text="No se encontraron archivos de vídeo en los directorios.", padding=20).pack()
        self._update_quality_summary()
        self.btn_compare.config(state="normal")
        self._show_progress(100.0, f"Comparación completada: {total_rows} episodio(s) analizado(s).")
        self.root.after(1200, self._hide_progress)

if __name__ == "__main__":
    root = tk.Tk()
    app = MediaComparatorApp(root)
    root.mainloop()
