import os
import re
import json
import subprocess
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import cv2
from PIL import Image, ImageTk

VIDEO_EXTENSIONS = {'.mp4', '.mkv', '.avi', '.mov', '.wmv', '.flv', '.webm', '.m4v', '.ts'}
CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.conf")

def extract_match_key(filename):
    """
    Extrae una clave normalizada (ej. 'S01E05') si el archivo contiene patrón de temporada/episodio.
    Soporta: 1x05, S01E05, T01E05, T01C05, Temporada 1 Capitulo 5, etc.
    """
    base = os.path.splitext(filename)[0]
    
    patterns = [
        r'(?:^|[\s._\-\[\(])(?:s|t|temp|temporada|season)[\s._\-]*(\d{1,2})[\s._\-]*(?:e|ep|episodio|episode|c|cap|capitulo)[\s._\-]*(\d{1,3})(?:$|[\s._\-\]\)])',
        r'(?:^|[\s._\-\[\(])(\d{1,2})\s*[xX×]\s*(\d{1,3})(?:$|[\s._\-\]\)])'
    ]
    
    for pat in patterns:
        match = re.search(pat, base, re.IGNORECASE)
        if match:
            season = int(match.group(1))
            episode = int(match.group(2))
            return f"S{season:02d}E{episode:02d}"
            
    return base.strip().lower()


def format_timestamp(seconds):
    mins, secs = divmod(max(0.0, seconds), 60)
    return f"{int(mins):02d}:{secs:05.2f}"


class ResponsiveImageLabel(ttk.Label):
    """Etiqueta de imagen que se redimensiona dinámicamente para ocupar todo el ancho de su contenedor."""
    def __init__(self, parent, pil_img, app_ref, **kwargs):
        super().__init__(parent, **kwargs)
        self.pil_img = pil_img
        self.app_ref = app_ref
        self._last_w = 0
        self.bind("<Configure>", self._on_resize)

    def set_pil_image(self, pil_img):
        self.pil_img = pil_img
        self._last_w = 0
        self._update_image(self.winfo_width())

    def _on_resize(self, event):
        if event.width > 10 and abs(event.width - self._last_w) > 3:
            self._update_image(event.width)

    def _update_image(self, target_w):
        if not self.pil_img or target_w <= 10:
            return
        self._last_w = target_w
        orig_w, orig_h = self.pil_img.size
        ratio = orig_h / orig_w
        target_h = max(1, int(target_w * ratio))
        resized = self.pil_img.resize((target_w, target_h), Image.Resampling.LANCZOS)
        tk_img = ImageTk.PhotoImage(resized)
        self.configure(image=tk_img)
        self.image = tk_img
        self.app_ref.image_references.append(tk_img)


class DirectoryColumn:
    """Representa una columna dinámica para cada directorio a comparar."""
    def __init__(self, parent_frame, index, remove_callback, change_callback, initial_path=""):
        self.frame = ttk.LabelFrame(parent_frame, text=f"Directorio {index + 1}", padding=8)
        self.path_var = tk.StringVar(value=initial_path)
        self.remove_callback = remove_callback
        self.change_callback = change_callback

        self.path_var.trace_add("write", lambda *args: self.change_callback())

        top_bar = ttk.Frame(self.frame)
        top_bar.pack(fill=tk.X)

        self.entry = ttk.Entry(top_bar, textvariable=self.path_var, width=32)
        self.entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 4))

        btn_browse = ttk.Button(top_bar, text="📂", width=3, command=self.browse)
        btn_browse.pack(side=tk.LEFT, padx=2)

        self.btn_remove = ttk.Button(top_bar, text="➖", width=3, command=lambda: self.remove_callback(self))
        self.btn_remove.pack(side=tk.LEFT)

    def browse(self):
        initial = self.path_var.get() if os.path.isdir(self.path_var.get()) else None
        folder = filedialog.askdirectory(initialdir=initial)
        if folder:
            self.path_var.set(folder)

    def update_title(self, index):
        self.frame.config(text=f"Directorio {index + 1}")


class MediaComparatorApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Comparador Visual y Técnico de Archivos Multimedia")
        self.root.geometry("1440x880")

        self.columns = []
        self.image_references = []
        self.popup_image_references = []
        self.ui_thumb_widgets = {}
        self.processed_rows = []
        self._loading_config = False
        self._current_job_id = 0

        self._build_ui()
        self.load_config()

    def _build_ui(self):
        control_frame = ttk.Frame(self.root, padding=(10, 10, 10, 4))
        control_frame.pack(fill=tk.X)

        ttk.Button(control_frame, text="➕ Añadir Directorio", command=self.add_column).pack(side=tk.LEFT, padx=5)
        ttk.Button(control_frame, text="🗑️ Borrar Directorios", command=self.clear_directories).pack(side=tk.LEFT, padx=5)
        
        self.btn_compare = ttk.Button(control_frame, text="🔍 Comparar Archivos", command=self.start_comparison)
        self.btn_compare.pack(side=tk.LEFT, padx=15)

        ttk.Label(control_frame, text="Rango escaneo:").pack(side=tk.LEFT, padx=(10, 4))
        self.scan_range_var = tk.StringVar(value="±5s")
        range_combo = ttk.Combobox(
            control_frame,
            textvariable=self.scan_range_var,
            values=["±5s", "±15s", "±30s", "±60s", "±90s"],
            state="readonly",
            width=6
        )
        range_combo.pack(side=tk.LEFT)

        self.status_var = tk.StringVar(value="Selecciona al menos 2 directorios y pulsa Comparar. (Clic en imagen para ampliar)")
        ttk.Label(control_frame, textvariable=self.status_var, foreground="gray").pack(side=tk.LEFT, padx=15)

        # --- Barra de progreso ---
        self.progress_frame = ttk.Frame(self.root, padding=(15, 2, 15, 6))
        self.progress_var = tk.DoubleVar(value=0.0)
        self.progress_bar = ttk.Progressbar(
            self.progress_frame,
            variable=self.progress_var,
            maximum=100.0,
            mode="determinate"
        )
        self.progress_bar.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 10))

        self.progress_pct_var = tk.StringVar(value="0%")
        ttk.Label(self.progress_frame, textvariable=self.progress_pct_var, width=6, font=("Segoe UI", 9, "bold")).pack(side=tk.RIGHT)

        self.dirs_container = ttk.Frame(self.root, padding=(10, 4, 10, 10))
        self.dirs_container.pack(fill=tk.X)

        results_wrapper = ttk.Frame(self.root)
        results_wrapper.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

        self.canvas = tk.Canvas(results_wrapper, bg="#f4f4f4")
        v_scroll = ttk.Scrollbar(results_wrapper, orient=tk.VERTICAL, command=self.canvas.yview)
        h_scroll = ttk.Scrollbar(results_wrapper, orient=tk.HORIZONTAL, command=self.canvas.xview)

        self.scrollable_frame = ttk.Frame(self.canvas)
        self.canvas_window = self.canvas.create_window((0, 0), window=self.scrollable_frame, anchor="nw")

        self.scrollable_frame.bind(
            "<Configure>",
            lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        )
        self.canvas.bind("<Configure>", self._on_canvas_configure)

        self.canvas.configure(yscrollcommand=v_scroll.set, xscrollcommand=h_scroll.set)

        v_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        h_scroll.pack(side=tk.BOTTOM, fill=tk.X)
        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.canvas.bind_all("<MouseWheel>", self._on_mousewheel)

    def _on_canvas_configure(self, event):
        # Fuerza que el contenedor interno ocupe al menos todo el ancho visible del canvas
        min_width = max(event.width, len(self.columns) * 380)
        self.canvas.itemconfig(self.canvas_window, width=min_width)

    def _show_progress(self, value=0.0, status_text=None):
        if not self.progress_frame.winfo_ismapped():
            self.progress_frame.pack(fill=tk.X, before=self.dirs_container)
        self.progress_var.set(value)
        self.progress_pct_var.set(f"{int(value)}%")
        if status_text:
            self.status_var.set(status_text)

    def _hide_progress(self):
        if self.progress_frame.winfo_ismapped():
            self.progress_frame.pack_forget()

    def _on_mousewheel(self, event):
        self.canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    def _get_scan_seconds(self):
        val = self.scan_range_var.get().replace("±", "").replace("s", "")
        try:
            return float(val)
        except ValueError:
            return 5.0

    def save_config(self):
        if self._loading_config:
            return
        paths = [col.path_var.get().strip() for col in self.columns]
        try:
            with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump({"directories": paths}, f, indent=4, ensure_ascii=False)
        except Exception as e:
            print(f"Error guardando configuración: {e}")

    def load_config(self):
        self._loading_config = True
        saved_dirs = []
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    saved_dirs = data.get("directories", [])
            except Exception as e:
                print(f"Error leyendo configuración: {e}")

        if len(saved_dirs) >= 2:
            for path in saved_dirs:
                self.add_column(initial_path=path)
        else:
            self.add_column(initial_path=saved_dirs[0] if len(saved_dirs) == 1 else "")
            self.add_column()
        self._loading_config = False

    def clear_directories(self):
        self._current_job_id += 1
        self._loading_config = True
        for col in self.columns:
            col.frame.destroy()
        self.columns.clear()

        for widget in self.scrollable_frame.winfo_children():
            widget.destroy()
        self.image_references.clear()
        self.ui_thumb_widgets.clear()
        self.processed_rows.clear()
        self._hide_progress()
        self.btn_compare.config(state=tk.NORMAL)

        self.add_column()
        self.add_column()
        self._loading_config = False
        self.save_config()
        self.status_var.set("Directorios borrados y restablecidos a 2 columnas.")

    def add_column(self, initial_path=""):
        col = DirectoryColumn(
            self.dirs_container,
            len(self.columns),
            self.remove_column,
            self.save_config,
            initial_path=initial_path
        )
        col.frame.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)
        self.columns.append(col)
        self._refresh_columns_ui()
        self.save_config()

    def remove_column(self, col):
        if len(self.columns) <= 1:
            messagebox.showwarning("Aviso", "Debe haber al menos un directorio.")
            return
        col.frame.destroy()
        self.columns.remove(col)
        self._refresh_columns_ui()
        self.save_config()

    def _refresh_columns_ui(self):
        for idx, col in enumerate(self.columns):
            col.update_title(idx)

    def get_media_metadata(self, filepath):
        info = {
            "size_mb": round(os.path.getsize(filepath) / (1024 * 1024), 2),
            "duration": "N/A",
            "bitrate": "N/A",
            "video": "Sin pista de vídeo",
            "audios": []
        }

        cmd = [
            "ffprobe", "-v", "quiet", "-print_format", "json",
            "-show_format", "-show_streams", filepath
        ]
        try:
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=True)
            data = json.loads(res.stdout)

            fmt = data.get("format", {})
            if "duration" in fmt:
                mins, secs = divmod(float(fmt["duration"]), 60)
                info["duration"] = f"{int(mins):02d}:{int(secs):02d}"
            if "bit_rate" in fmt:
                info["bitrate"] = f"{int(fmt['bit_rate']) // 1000} kbps"

            audio_idx = 1
            for stream in data.get("streams", []):
                codec_type = stream.get("codec_type")
                codec_name = stream.get("codec_name", "desc.").upper()

                if codec_type == "video" and info["video"] == "Sin pista de vídeo":
                    w = stream.get("width", "?")
                    h = stream.get("height", "?")
                    fps_raw = stream.get("r_frame_rate", "0/1")
                    try:
                        num, den = map(int, fps_raw.split('/'))
                        fps = round(num / den, 2) if den else 0
                    except Exception:
                        fps = "?"
                    pix_fmt = stream.get("pix_fmt", "")
                    info["video"] = f"{codec_name} | {w}x{h} @ {fps}fps ({pix_fmt})"

                elif codec_type == "audio":
                    channels = stream.get("channels", "?")
                    sample_rate = stream.get("sample_rate", "?")
                    lang = stream.get("tags", {}).get("language", "und")
                    abr = stream.get("bit_rate")
                    abr_str = f" {int(abr)//1000}kbps" if abr else ""
                    info["audios"].append(
                        f"Audio #{audio_idx} [{lang}]: {codec_name} ({channels}ch, {sample_rate}Hz{abr_str})"
                    )
                    audio_idx += 1

        except FileNotFoundError:
            info["video"] = "ERROR: ffprobe no encontrado en el sistema."
        except Exception as e:
            info["video"] = f"Error leyendo metadatos: {e}"

        return info

    def _compute_hist(self, frame_bgr):
        small = cv2.resize(frame_bgr, (160, 90))
        hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
        hist = cv2.calcHist([hsv], [0, 1], None, [32, 32], [0, 180, 0, 256])
        cv2.normalize(hist, hist, 0, 1, cv2.NORM_MINMAX)
        return hist

    def _frame_to_pil(self, frame_bgr, max_size=(480, 270)):
        frame_rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        img = Image.fromarray(frame_rgb)
        img.thumbnail(max_size, Image.Resampling.LANCZOS)
        return img

    def _frame_to_tk(self, frame_bgr, max_size=(640, 360)):
        img = self._frame_to_pil(frame_bgr, max_size=max_size)
        return ImageTk.PhotoImage(img)

    def extract_raw_thumbnails(self, filepath):
        thumbnails = []
        cap = cv2.VideoCapture(filepath)
        if not cap.isOpened():
            return thumbnails

        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
        if total_frames <= 0:
            cap.release()
            return thumbnails

        percentages = [0.01, 0.25, 0.50, 0.75]
        labels = ["Inicio", "25%", "50%", "75%"]

        for pct, lbl in zip(percentages, labels):
            target_frame = int(total_frames * pct)
            cap.set(cv2.CAP_PROP_POS_FRAMES, target_frame)
            ret, frame = cap.read()
            if ret:
                # Guardamos hasta 480x270 para que al expandirse en pantalla grande se vea nítida
                pil_img = self._frame_to_pil(frame, max_size=(480, 270))
                hist = self._compute_hist(frame)
                timestamp_sec = target_frame / fps
                thumbnails.append({
                    "label": lbl,
                    "pct": pct,
                    "pil_img": pil_img,
                    "hist": hist,
                    "frame_idx": target_frame,
                    "timestamp_sec": timestamp_sec
                })
        cap.release()
        return thumbnails

    def open_enlarged_comparison(self, row_idx, thumb_idx):
        if row_idx >= len(self.processed_rows):
            return
        row = self.processed_rows[row_idx]
        active_cols = [(c_idx, data) for c_idx, data in sorted(row["cols"].items()) if data and thumb_idx < len(data["thumbs"])]

        if not active_cols:
            return

        popup = tk.Toplevel(self.root)
        label_name = active_cols[0][1]["thumbs"][thumb_idx]["label"]
        popup.title(f"Comparación Ampliada - {row['match_key']} ({label_name})")
        popup.geometry("1420x820")

        self.popup_image_references.clear()

        num_items = len(active_cols)
        cols_per_row = 2 if num_items > 1 else 1
        target_w = 660 if num_items > 1 else 1200
        target_h = 380 if num_items > 1 else 680

        container = ttk.Frame(popup, padding=10)
        container.pack(fill=tk.BOTH, expand=True)

        for idx, (c_idx, data) in enumerate(active_cols):
            t_info = data["thumbs"][thumb_idx]
            fpath = data["filepath"]
            target_f = t_info["frame_idx"]

            cap = cv2.VideoCapture(fpath)
            cap.set(cv2.CAP_PROP_POS_FRAMES, target_f)
            ret, frame = cap.read()
            cap.release()

            r_pos = idx // cols_per_row
            c_pos = idx % cols_per_row

            card = ttk.LabelFrame(
                container,
                text=f"Directorio {c_idx + 1}: {data['filename']}",
                padding=8
            )
            card.grid(row=r_pos, column=c_pos, sticky="nsew", padx=6, pady=6)
            container.columnconfigure(c_pos, weight=1)
            container.rowconfigure(r_pos, weight=1)

            if ret:
                h_orig, w_orig = frame.shape[:2]
                tk_large = self._frame_to_tk(frame, max_size=(target_w, target_h))
                self.popup_image_references.append(tk_large)

                ttk.Label(card, image=tk_large).pack(pady=4, expand=True)
                ts_str = format_timestamp(t_info["timestamp_sec"])
                info_line = f"⏱️ Tiempo: {ts_str}  |  📐 Resolución original: {w_orig}x{h_orig}  |  🎥 {data['meta']['video']}"
                ttk.Label(card, text=info_line, font=("Segoe UI", 9), foreground="#0052cc").pack(pady=(2, 0))
            else:
                ttk.Label(card, text="No se pudo leer el fotograma a tamaño completo.", foreground="red").pack(pady=30)

    def scan_nearby_frames(self, row_idx, ref_col_idx, thumb_idx):
        if row_idx >= len(self.processed_rows):
            return
        row = self.processed_rows[row_idx]
        ref_data = row["cols"].get(ref_col_idx)
        if not ref_data or thumb_idx >= len(ref_data["thumbs"]):
            return

        ref_thumb = ref_data["thumbs"][thumb_idx]
        ref_hist = ref_thumb["hist"]
        pct = ref_thumb["pct"]
        base_label = ref_thumb["label"]
        scan_sec = self._get_scan_seconds()

        target_cols = [
            (c_idx, c_data) for c_idx, c_data in row["cols"].items()
            if c_idx != ref_col_idx and c_data
        ]
        if not target_cols:
            return

        self._show_progress(0.0, f"Escaneando ±{int(scan_sec)}s alrededor de '{base_label}' en {row['match_key']}...")

        def worker():
            matches_found = 0
            total_targets = len(target_cols)

            for t_i, (col_idx, col_data) in enumerate(target_cols):
                fpath = col_data["filepath"]
                cap = cv2.VideoCapture(fpath)
                if not cap.isOpened():
                    continue

                total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
                fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
                if total_frames <= 0:
                    cap.release()
                    continue

                center_frame = int(total_frames * pct)
                window_frames = int(scan_sec * fps)
                start_f = max(0, center_frame - window_frames)
                end_f = min(total_frames - 1, center_frame + window_frames)
                
                samples_per_sec = 3 if scan_sec <= 15 else (2 if scan_sec <= 30 else 1.5)
                step = max(1, int(fps / samples_per_sec))

                frames_to_check = list(range(start_f, end_f + 1, step))
                total_steps = max(1, len(frames_to_check))

                best_score = -1.0
                best_frame = None
                best_f_idx = center_frame

                for idx_f, f_idx in enumerate(frames_to_check):
                    cap.set(cv2.CAP_PROP_POS_FRAMES, f_idx)
                    ret, frame = cap.read()
                    if not ret:
                        continue
                    hist = self._compute_hist(frame)
                    score = cv2.compareHist(ref_hist, hist, cv2.HISTCMP_CORREL)
                    if score > best_score:
                        best_score = score
                        best_frame = frame.copy()
                        best_f_idx = f_idx

                    if idx_f % 5 == 0:
                        overall_pct = ((t_i + (idx_f / total_steps)) / total_targets) * 100.0
                        self.root.after(0, lambda p=overall_pct: self._show_progress(p))

                cap.release()

                if best_frame is not None:
                    diff_sec = (best_f_idx - center_frame) / fps
                    sim_pct = max(0, min(100, int(best_score * 100)))
                    sign = "+" if diff_sec >= 0 else ""
                    new_text = f"{base_label} ({sign}{diff_sec:.1f}s | {sim_pct}%)"
                    matches_found += 1

                    new_pil = self._frame_to_pil(best_frame, max_size=(480, 270))
                    col_data["thumbs"][thumb_idx]["frame_idx"] = best_f_idx
                    col_data["thumbs"][thumb_idx]["timestamp_sec"] = best_f_idx / fps
                    col_data["thumbs"][thumb_idx]["pil_img"] = new_pil

                    def update_ui(c_idx=col_idx, pil_obj=new_pil, txt=new_text):
                        widgets = self.ui_thumb_widgets.get((row_idx, c_idx, thumb_idx))
                        if widgets:
                            widgets["img_lbl"].set_pil_image(pil_obj)
                            widgets["txt_lbl"].config(text=txt, foreground="#007a33")

                    self.root.after(0, update_ui)

            def finish_scan():
                self._show_progress(100.0, f"Escaneo ±{int(scan_sec)}s completado en {row['match_key']} ({matches_found} directorio/s ajustado/s).")
                self.root.after(1200, self._hide_progress)

            self.root.after(0, finish_scan)

        threading.Thread(target=worker, daemon=True).start()

    def start_comparison(self):
        self.save_config()
        paths = [col.path_var.get().strip() for col in self.columns]
        valid_paths = [p for p in paths if os.path.isdir(p)]

        if len(valid_paths) < 1:
            messagebox.showerror("Error", "Selecciona al menos un directorio válido.")
            return

        self._current_job_id += 1
        job_id = self._current_job_id

        self.btn_compare.config(state=tk.DISABLED)
        self._show_progress(0.0, "Buscando archivos en los directorios...")
        
        for widget in self.scrollable_frame.winfo_children():
            widget.destroy()
        self.image_references.clear()
        self.ui_thumb_widgets.clear()
        self.processed_rows.clear()

        # Ajustar el ancho del canvas antes de renderizar
        self.canvas.update_idletasks()
        min_width = max(self.canvas.winfo_width(), len(paths) * 380)
        self.canvas.itemconfig(self.canvas_window, width=min_width)

        threading.Thread(target=self._process_comparison, args=(paths, job_id), daemon=True).start()

    def _process_comparison(self, paths, job_id):
        file_map = {}
        total_files_to_analyze = 0

        for col_idx, folder in enumerate(paths):
            if not os.path.isdir(folder):
                continue
            for fname in sorted(os.listdir(folder)):
                ext = os.path.splitext(fname)[1].lower()
                if ext in VIDEO_EXTENSIONS:
                    match_key = extract_match_key(fname)
                    col_list = file_map.setdefault(match_key, {}).setdefault(col_idx, [])
                    if len(col_list) == 0:
                        total_files_to_analyze += 1
                    col_list.append(os.path.join(folder, fname))

        sorted_keys = sorted(file_map.keys())
        if not sorted_keys:
            if job_id == self._current_job_id:
                self.root.after(0, lambda: self._on_comparison_finished(0, job_id))
            return

        analyzed_count = 0

        for match_key in sorted_keys:
            if job_id != self._current_job_id:
                return

            row_data = {"match_key": match_key, "cols": {}}
            for col_idx in range(len(paths)):
                if job_id != self._current_job_id:
                    return

                fpaths = file_map[match_key].get(col_idx, [])
                if fpaths:
                    fpath = fpaths[0]
                    fname = os.path.basename(fpath)
                    analyzed_count += 1
                    pct = (analyzed_count / max(1, total_files_to_analyze)) * 100.0
                    msg = f"Analizando [{analyzed_count}/{total_files_to_analyze}]: {fname}"
                    self.root.after(0, lambda p=pct, m=msg, j=job_id: self._update_progress_safe(p, m, j))

                    meta = self.get_media_metadata(fpath)
                    raw_thumbs = self.extract_raw_thumbnails(fpath)
                    row_data["cols"][col_idx] = {
                        "filepath": fpath,
                        "filename": fname,
                        "extra_count": len(fpaths) - 1,
                        "meta": meta,
                        "thumbs": raw_thumbs
                    }
                else:
                    row_data["cols"][col_idx] = None

            if job_id == self._current_job_id:
                self.root.after(0, lambda r_data=row_data, p_list=paths, j=job_id: self._append_row_ui(p_list, r_data, j))

        if job_id == self._current_job_id:
            self.root.after(0, lambda total=len(sorted_keys), j=job_id: self._on_comparison_finished(total, j))

    def _update_progress_safe(self, pct, msg, job_id):
        if job_id == self._current_job_id:
            self._show_progress(pct, msg)

    def _append_row_ui(self, paths, row_data, job_id):
        if job_id != self._current_job_id:
            return

        row_idx = len(self.processed_rows)
        self.processed_rows.append(row_data)

        file_card = ttk.LabelFrame(self.scrollable_frame, text=f"🎬 {row_data['match_key']}", padding=10)
        file_card.pack(fill=tk.X, expand=True, padx=5, pady=8)

        cols_grid = ttk.Frame(file_card)
        cols_grid.pack(fill=tk.X, expand=True)

        for col_idx in range(len(paths)):
            cell = ttk.Frame(cols_grid, relief=tk.GROOVE, borderwidth=1, padding=8)
            cell.grid(row=0, column=col_idx, sticky="nsew", padx=5)
            cols_grid.columnconfigure(col_idx, weight=1, uniform="dirs")

            data = row_data["cols"][col_idx]
            if not data:
                ttk.Label(cell, text="❌ Archivo no presente en este directorio", foreground="red").pack(pady=40)
                continue

            meta = data["meta"]
            title_text = data["filename"]
            if data["extra_count"] > 0:
                title_text += f" (+{data['extra_count']} duplicado/s)"

            ttk.Label(cell, text=title_text, font=("Segoe UI", 10, "bold")).pack(anchor="w")
            ttk.Label(
                cell,
                text=f"📦 {meta['size_mb']} MB  |  ⏱️ {meta['duration']}  |  📊 {meta['bitrate']}",
                foreground="#0052cc"
            ).pack(anchor="w", pady=(2, 4))

            ttk.Label(cell, text=f"🎥 Vídeo: {meta['video']}", font=("Segoe UI", 9)).pack(anchor="w")

            if meta["audios"]:
                for aud in meta["audios"]:
                    ttk.Label(cell, text=f"🔊 {aud}", font=("Segoe UI", 8), foreground="#333").pack(anchor="w")
            else:
                ttk.Label(cell, text="🔇 Sin pistas de audio", font=("Segoe UI", 8), foreground="gray").pack(anchor="w")

            # Contenedor de las 4 capturas expandido a todo el ancho de la celda
            thumbs_frame = ttk.Frame(cell)
            thumbs_frame.pack(fill=tk.X, expand=True, pady=(8, 0))

            for t_idx, t_info in enumerate(data["thumbs"]):
                thumbs_frame.columnconfigure(t_idx, weight=1, uniform="thumbs")

                t_box = ttk.Frame(thumbs_frame)
                t_box.grid(row=0, column=t_idx, sticky="nsew", padx=3)

                img_lbl = ResponsiveImageLabel(
                    t_box,
                    t_info["pil_img"],
                    self,
                    cursor="hand2",
                    anchor="center"
                )
                img_lbl.pack(fill=tk.X, expand=True)
                img_lbl.bind("<Button-1>", lambda e, r=row_idx, t=t_idx: self.open_enlarged_comparison(r, t))

                txt_lbl = ttk.Label(t_box, text=t_info["label"], font=("Segoe UI", 8), foreground="gray", anchor="center")
                txt_lbl.pack(fill=tk.X, pady=(2, 0))

                btn_scan = ttk.Button(
                    t_box,
                    text="🔍 Escanear cerca",
                    command=lambda r=row_idx, c=col_idx, t=t_idx: self.scan_nearby_frames(r, c, t)
                )
                btn_scan.pack(fill=tk.X, pady=(2, 0))

                self.ui_thumb_widgets[(row_idx, col_idx, t_idx)] = {
                    "img_lbl": img_lbl,
                    "txt_lbl": txt_lbl
                }

    def _on_comparison_finished(self, total_rows, job_id=None):
        if job_id is not None and job_id != self._current_job_id:
            return

        if total_rows == 0:
            ttk.Label(self.scrollable_frame, text="No se encontraron archivos de vídeo en los directorios.", padding=20).pack()

        self.btn_compare.config(state=tk.NORMAL)
        self._show_progress(100.0, f"Comparación completada: {total_rows} episodio(s)/archivo(s) analizado(s). Haz clic en cualquier imagen para ampliar.")
        self.root.after(1200, self._hide_progress)

if __name__ == "__main__":
    root = tk.Tk()
    app = MediaComparatorApp(root)
    root.mainloop()
