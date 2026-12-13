import os
import json
import subprocess
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import cv2
from PIL import Image, ImageTk

VIDEO_EXTENSIONS = {'.mp4', '.mkv', '.avi', '.mov', '.wmv', '.flv', '.webm', '.m4v', '.ts'}

class DirectoryColumn
    Representa una columna dinámica para cada directorio a comparar.
    def __init__(self, parent_frame, index, remove_callback)
        self.frame = ttk.LabelFrame(parent_frame, text=fDirectorio {index + 1}, padding=8)
        self.path_var = tk.StringVar()
        self.remove_callback = remove_callback

        top_bar = ttk.Frame(self.frame)
        top_bar.pack(fill=tk.X)

        self.entry = ttk.Entry(top_bar, textvariable=self.path_var, width=32)
        self.entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 4))

        btn_browse = ttk.Button(top_bar, text=📂, width=3, command=self.browse)
        btn_browse.pack(side=tk.LEFT, padx=2)

        self.btn_remove = ttk.Button(top_bar, text=➖, width=3, command=lambda self.remove_callback(self))
        self.btn_remove.pack(side=tk.LEFT)

    def browse(self)
        folder = filedialog.askdirectory()
        if folder
            self.path_var.set(folder)

    def update_title(self, index)
        self.frame.config(text=fDirectorio {index + 1})


class MediaComparatorApp
    def __init__(self, root)
        self.root = root
        self.root.title(Comparador Visual y Técnico de Archivos Multimedia)
        self.root.geometry(1350x850)

        self.columns = []
        self.image_references = []  # Evita que el Garbage Collector borre las miniaturas

        self._build_ui()
        # Añadir 2 directorios por defecto
        self.add_column()
        self.add_column()

    def _build_ui(self)
        # --- Barra superior de controles ---
        control_frame = ttk.Frame(self.root, padding=10)
        control_frame.pack(fill=tk.X)

        ttk.Button(control_frame, text=➕ Añadir Directorio, command=self.add_column).pack(side=tk.LEFT, padx=5)
        self.btn_compare = ttk.Button(control_frame, text=🔍 Comparar Archivos, command=self.start_comparison)
        self.btn_compare.pack(side=tk.LEFT, padx=15)

        self.status_var = tk.StringVar(value=Selecciona al menos 2 directorios y pulsa Comparar.)
        ttk.Label(control_frame, textvariable=self.status_var, foreground=gray).pack(side=tk.LEFT, padx=10)

        # --- Contenedor de selectores de directorios ---
        self.dirs_container = ttk.Frame(self.root, padding=(10, 0, 10, 10))
        self.dirs_container.pack(fill=tk.X)

        # --- Área de resultados con scroll vertical y horizontal ---
        results_wrapper = ttk.Frame(self.root)
        results_wrapper.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

        self.canvas = tk.Canvas(results_wrapper, bg=#f4f4f4)
        v_scroll = ttk.Scrollbar(results_wrapper, orient=tk.VERTICAL, command=self.canvas.yview)
        h_scroll = ttk.Scrollbar(results_wrapper, orient=tk.HORIZONTAL, command=self.canvas.xview)

        self.scrollable_frame = ttk.Frame(self.canvas)
        self.scrollable_frame.bind(
            Configure,
            lambda e self.canvas.configure(scrollregion=self.canvas.bbox(all))
        )

        self.canvas.create_window((0, 0), window=self.scrollable_frame, anchor=nw)
        self.canvas.configure(yscrollcommand=v_scroll.set, xscrollcommand=h_scroll.set)

        v_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        h_scroll.pack(side=tk.BOTTOM, fill=tk.X)
        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        # Habilitar scroll con rueda del ratón
        self.canvas.bind_all(MouseWheel, self._on_mousewheel)

    def _on_mousewheel(self, event)
        self.canvas.yview_scroll(int(-1  (event.delta  120)), units)

    def add_column(self)
        col = DirectoryColumn(self.dirs_container, len(self.columns), self.remove_column)
        col.frame.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)
        self.columns.append(col)
        self._refresh_columns_ui()

    def remove_column(self, col)
        if len(self.columns) = 1
            messagebox.showwarning(Aviso, Debe haber al menos un directorio.)
            return
        col.frame.destroy()
        self.columns.remove(col)
        self._refresh_columns_ui()

    def _refresh_columns_ui(self)
        for idx, col in enumerate(self.columns)
            col.update_title(idx)

    def get_media_metadata(self, filepath)
        Extrae metadatos técnicos usando ffprobe.
        info = {
            size_mb round(os.path.getsize(filepath)  (1024  1024), 2),
            duration NA,
            bitrate NA,
            video Sin pista de vídeo,
            audios []
        }

        cmd = [
            ffprobe, -v, quiet, -print_format, json,
            -show_format, -show_streams, filepath
        ]
        try
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=True)
            data = json.loads(res.stdout)

            # Datos generales (Formato)
            fmt = data.get(format, {})
            if duration in fmt
                mins, secs = divmod(float(fmt[duration]), 60)
                info[duration] = f{int(mins)02d}{int(secs)02d}
            if bit_rate in fmt
                info[bitrate] = f{int(fmt['bit_rate'])  1000} kbps

            # Pistas (Streams)
            audio_idx = 1
            for stream in data.get(streams, [])
                codec_type = stream.get(codec_type)
                codec_name = stream.get(codec_name, desc.).upper()

                if codec_type == video and info[video] == Sin pista de vídeo
                    w = stream.get(width, )
                    h = stream.get(height, )
                    fps_raw = stream.get(r_frame_rate, 01)
                    try
                        num, den = map(int, fps_raw.split(''))
                        fps = round(num  den, 2) if den else 0
                    except Exception
                        fps = 
                    pix_fmt = stream.get(pix_fmt, )
                    info[video] = f{codec_name}  {w}x{h} @ {fps}fps ({pix_fmt})

                elif codec_type == audio
                    channels = stream.get(channels, )
                    sample_rate = stream.get(sample_rate, )
                    lang = stream.get(tags, {}).get(language, und)
                    abr = stream.get(bit_rate)
                    abr_str = f {int(abr)1000}kbps if abr else 
                    info[audios].append(
                        fAudio #{audio_idx} [{lang}] {codec_name} ({channels}ch, {sample_rate}Hz{abr_str})
                    )
                    audio_idx += 1

        except FileNotFoundError
            info[video] = ERROR ffprobe no encontrado en el sistema.
        except Exception as e
            info[video] = fError leyendo metadatos {e}

        return info

    def extract_thumbnails(self, filepath)
        Extrae 4 capturas Inicio (1%), 25%, 50% y 75%.
        thumbnails = []
        cap = cv2.VideoCapture(filepath)
        if not cap.isOpened()
            return thumbnails

        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if total_frames = 0
            cap.release()
            return thumbnails

        # Usamos 1% en lugar de frame 0 exacto para evitar pantallas en negro iniciales
        percentages = [0.01, 0.25, 0.50, 0.75]
        labels = [Inicio, 25%, 50%, 75%]

        for pct, lbl in zip(percentages, labels)
            target_frame = int(total_frames  pct)
            cap.set(cv2.CAP_PROP_POS_FRAMES, target_frame)
            ret, frame = cap.read()
            if ret
                frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                img = Image.fromarray(frame_rgb)
                img.thumbnail((160, 100))  # Tamaño de miniatura
                tk_img = ImageTk.PhotoImage(img)
                self.image_references.append(tk_img)
                thumbnails.append((lbl, tk_img))
        cap.release()
        return thumbnails

    def start_comparison(self)
        paths = [col.path_var.get().strip() for col in self.columns]
        valid_paths = [p for p in paths if os.path.isdir(p)]

        if len(valid_paths)  1
            messagebox.showerror(Error, Selecciona al menos un directorio válido.)
            return

        self.btn_compare.config(state=tk.DISABLED)
        self.status_var.set(Analizando archivos y generando capturas... Por favor espera.)
        
        # Limpiar resultados anteriores
        for widget in self.scrollable_frame.winfo_children()
            widget.destroy()
        self.image_references.clear()

        threading.Thread(target=self._process_comparison, args=(paths,), daemon=True).start()

    def _process_comparison(self, paths)
        # Mapear archivos por nombre base (sin extensión) para emparejar versiones distintas (ej. .mkv vs .mp4)
        file_map = {}  # { nombre_base { col_idx ruta_completa } }

        for col_idx, folder in enumerate(paths)
            if not os.path.isdir(folder)
                continue
            for fname in sorted(os.listdir(folder))
                ext = os.path.splitext(fname)[1].lower()
                if ext in VIDEO_EXTENSIONS
                    base_name = os.path.splitext(fname)[0]
                    file_map.setdefault(base_name, {})[col_idx] = os.path.join(folder, fname)

        # Extraer datos pesados en segundo plano
        processed_rows = []
        for base_name in sorted(file_map.keys())
            row_data = {base_name base_name, cols {}}
            for col_idx in range(len(paths))
                fpath = file_map[base_name].get(col_idx)
                if fpath
                    meta = self.get_media_metadata(fpath)
                    thumbs = self.extract_thumbnails(fpath)
                    row_data[cols][col_idx] = {
                        filename os.path.basename(fpath),
                        meta meta,
                        thumbs thumbs
                    }
                else
                    row_data[cols][col_idx] = None
            processed_rows.append(row_data)

        # Renderizar en el hilo principal de Tkinter
        self.root.after(0, lambda self._render_results(paths, processed_rows))

    def _render_results(self, paths, processed_rows)
        if not processed_rows
            ttk.Label(self.scrollable_frame, text=No se encontraron archivos de vídeo en los directorios., padding=20).pack()
        else
            for row in processed_rows
                # Tarjeta por cada archivo comparado
                file_card = ttk.LabelFrame(self.scrollable_frame, text=f🎬 {row['base_name']}, padding=10)
                file_card.pack(fill=tk.X, expand=True, padx=5, pady=8)

                cols_grid = ttk.Frame(file_card)
                cols_grid.pack(fill=tk.X, expand=True)

                for col_idx in range(len(paths))
                    cell = ttk.Frame(cols_grid, relief=tk.GROOVE, borderwidth=1, padding=8)
                    cell.grid(row=0, column=col_idx, sticky=nsew, padx=5)
                    cols_grid.columnconfigure(col_idx, weight=1)

                    data = row[cols][col_idx]
                    if not data
                        ttk.Label(cell, text=❌ Archivo no presente en este directorio, foreground=red).pack(pady=40)
                        continue

                    meta = data[meta]
                    # Nombre exacto y métricas principales
                    ttk.Label(cell, text=data[filename], font=(Segoe UI, 10, bold)).pack(anchor=w)
                    ttk.Label(
                        cell,
                        text=f📦 {meta['size_mb']} MB    ⏱️ {meta['duration']}    📊 {meta['bitrate']},
                        foreground=#0052cc
                    ).pack(anchor=w, pady=(2, 4))

                    # Códec de vídeo
                    ttk.Label(cell, text=f🎥 Vídeo {meta['video']}, font=(Segoe UI, 9)).pack(anchor=w)

                    # Pistas de audio
                    if meta[audios]
                        for aud in meta[audios]
                            ttk.Label(cell, text=f🔊 {aud}, font=(Segoe UI, 8), foreground=#333).pack(anchor=w)
                    else
                        ttk.Label(cell, text=🔇 Sin pistas de audio, font=(Segoe UI, 8), foreground=gray).pack(anchor=w)

                    # Galería de 4 capturas
                    thumbs_frame = ttk.Frame(cell)
                    thumbs_frame.pack(anchor=w, pady=(8, 0))

                    for t_idx, (lbl, tk_img) in enumerate(data[thumbs])
                        t_box = ttk.Frame(thumbs_frame)
                        t_box.grid(row=0, column=t_idx, padx=3)
                        ttk.Label(t_box, image=tk_img).pack()
                        ttk.Label(t_box, text=lbl, font=(Segoe UI, 7), foreground=gray).pack()

        self.btn_compare.config(state=tk.NORMAL)
        self.status_var.set(fComparación completada {len(processed_rows)} archivo(s) analizado(s).)


if __name__ == __main__
    root = tk.Tk()
    app = MediaComparatorApp(root)
    root.mainloop()
