import os
import sys

# Silenciar mensajes internos de C/C++ de FFmpeg (Invalid NAL unit size, etc.)
try:
    _devnull = os.open(os.devnull, os.O_WRONLY)
    os.dup2(_devnull, 2)
except Exception:
    pass

import tkinter as tk
from tkinter import ttk, messagebox

from ui_components import DirectoryColumn
from ui_layout import build_main_ui
from comparison_worker import run_comparison_job
from row_renderer import render_episode_card
from config_manager import save_app_config, load_app_config, build_quality_summary_text

class MediaComparatorApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Comparador Visual y Técnico de Archivos Multimedia")
        self.root.geometry("1440x880")

        self.columns, self.image_references, self.popup_image_references = [], [], []
        self.ui_thumb_widgets, self.processed_rows = {}, []
        self.file_data_cache, self.fp_cache = {}, {}
        self._loading_config, self._current_job_id = False, 0
        self.episode_urls = []

        build_main_ui(self)
        self.load_config()

    def _on_match_mode_changed(self, event=None):
        if self.file_data_cache:
            self.start_comparison()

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
            save_app_config(self.columns, self.num_points_var.get(), self.episode_urls, self.threads_var.get())

    def load_config(self):
        self._loading_config = True
        saved, pts, urls, th = load_app_config()
        self.num_points_var.set(str(pts))
        self.episode_urls = urls
        self.threads_var.set(th)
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
        self.file_data_cache.clear()
        self.fp_cache.clear()
        self.btn_compare.config(state="normal")
        self.add_column()
        self.add_column()
        self._loading_config = False
        self.save_config()
        self.status_var.set("Directorios borrados y caché limpiada.")

    def _reset_results_view(self):
        for w in self.scrollable_frame.winfo_children():
            w.destroy()
        self.image_references.clear()
        self.ui_thumb_widgets.clear()
        self.processed_rows.clear()
        self._hide_progress()
        self.summary_frame.pack_forget()

    def add_column(self, initial_path=""):
        col = DirectoryColumn(self.dirs_container, len(self.columns), self.remove_column, self.save_config, initial_path, offset_callback=self._on_match_mode_changed)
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

    def refresh_specific_rows(self, row_indices):
        paths = [c.path_var.get().strip() for c in self.columns]
        for r_idx in row_indices:
            if 0 <= r_idx < len(self.processed_rows):
                r_data = self.processed_rows[r_idx]
                render_episode_card(self, paths, r_data, append_to_list=False, target_card=r_data.get("_card"))
        self._update_quality_summary()

    def redraw_all_rows(self):
        self._render_job_seq = getattr(self, "_render_job_seq", 0) + 1
        seq = self._render_job_seq
        paths = [c.path_var.get().strip() for c in self.columns]
        for w in self.scrollable_frame.winfo_children():
            w.destroy()
        self.image_references.clear()
        self.ui_thumb_widgets.clear()
        self._update_quality_summary()

        rows_snapshot = list(self.processed_rows)
        def render_batch(start_idx=0):
            if seq != self._render_job_seq:
                return
            end_idx = min(len(rows_snapshot), start_idx + 12)
            for idx in range(start_idx, end_idx):
                render_episode_card(self, paths, rows_snapshot[idx], append_to_list=False)
            if end_idx < len(rows_snapshot):
                self.root.after(15, lambda: render_batch(end_idx))

        render_batch(0)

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
        self._show_progress(0.0, "Emparejando episodios (usando caché si disponible)...")

        try:
            pts = max(4, min(400, int(self.num_points_var.get())))
        except ValueError:
            pts = 4
        self.num_points_var.set(str(pts))

        raw_m = self.match_mode_var.get()
        mode = "visual" if "Visual" in raw_m else ("web" if "Web" in raw_m else ("titulo" if "Título" in raw_m else "nombre"))
        self.canvas.update_idletasks()
        self.canvas.itemconfig(self.canvas_window, width=max(self.canvas.winfo_width(), len(paths) * 380))
        offsets = [c.get_offset() for c in self.columns]
        run_comparison_job(self, paths, job_id, pts, match_mode=mode, episode_urls=self.episode_urls, col_offsets=offsets, thread_setting=self.threads_var.get())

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






