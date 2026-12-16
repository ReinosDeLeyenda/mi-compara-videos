import os
import tkinter as tk
from tkinter import ttk, filedialog
from PIL import Image, ImageTk

class ResponsiveImageLabel(ttk.Label):
    """Etiqueta de imagen que ocupa todo el ancho disponible de su contenedor."""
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
        target_h = max(1, int(target_w * (orig_h / orig_w)))
        resized = self.pil_img.resize((target_w, target_h), Image.Resampling.LANCZOS)
        tk_img = ImageTk.PhotoImage(resized)
        self.configure(image=tk_img)
        self.image = tk_img
        self.app_ref.image_references.append(tk_img)

class DirectoryColumn:
    """Columna dinámica para seleccionar cada directorio y su desfase de episodio individual."""
    def __init__(self, parent_frame, index, remove_callback, change_callback, initial_path="", offset_callback=None):
        self.frame = ttk.LabelFrame(parent_frame, text=f"Directorio {index + 1}", padding=8)
        self.path_var = tk.StringVar(value=initial_path)
        self.offset_var = tk.StringVar(value="0")
        self.remove_callback = remove_callback
        self.change_callback = change_callback

        self.path_var.trace_add("write", lambda *args: self.change_callback())

        top_bar = ttk.Frame(self.frame)
        top_bar.pack(fill=tk.X)

        self.entry = ttk.Entry(top_bar, textvariable=self.path_var, width=26)
        self.entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 4))

        ttk.Button(top_bar, text="📂", width=3, command=self.browse).pack(side=tk.LEFT, padx=2)

        ttk.Label(top_bar, text="Off:", font=("Segoe UI", 8)).pack(side=tk.LEFT, padx=(4, 1))
        off_sb = ttk.Spinbox(top_bar, from_=-100, to=100, increment=1, textvariable=self.offset_var, width=4)
        off_sb.pack(side=tk.LEFT, padx=(0, 3))
        if offset_callback:
            off_sb.bind("<Return>", offset_callback)
            off_sb.bind("<FocusOut>", offset_callback)

        ttk.Button(top_bar, text="➖", width=3, command=lambda: self.remove_callback(self)).pack(side=tk.LEFT)

    def get_offset(self):
        try:
            return int(self.offset_var.get())
        except ValueError:
            return 0

    def browse(self):
        initial = self.path_var.get() if os.path.isdir(self.path_var.get()) else None
        folder = filedialog.askdirectory(initialdir=initial)
        if folder:
            self.path_var.set(folder)

    def update_title(self, index):
        self.frame.config(text=f"Directorio {index + 1}")
