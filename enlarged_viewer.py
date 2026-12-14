import tkinter as tk
from tkinter import ttk
import cv2
from PIL import Image, ImageTk
from media_analyzer import format_timestamp
from sync_player import open_sync_player

def show_enlarged_window(parent_app, row, thumb_idx):
    active_cols = [
        (c_idx, data) for c_idx, data in sorted(row["cols"].items())
        if data and thumb_idx < len(data["thumbs"])
    ]
    if not active_cols:
        return

    popup = tk.Toplevel(parent_app.root)
    label_name = active_cols[0][1]["thumbs"][thumb_idx]["label"]
    popup.title(f"Comparación Ampliada - {row['match_key']} ({label_name})")
    try:
        popup.state("zoomed")
    except Exception:
        popup.geometry("1600x900")

    parent_app.popup_image_references.clear()

    top_bar = ttk.Frame(popup, padding=(6, 4))
    top_bar.pack(fill=tk.X)
    ttk.Button(
        top_bar,
        text="▶️ Reproducir vídeo sincronizado desde este punto",
        command=lambda: (popup.destroy(), open_sync_player(parent_app, row, thumb_idx))
    ).pack(side=tk.LEFT)

    num_items = len(active_cols)
    cols_per_row = 2 if num_items > 1 else 1
    total_rows = (num_items + cols_per_row - 1) // cols_per_row

    container = ttk.Frame(popup, padding=6)
    container.pack(fill=tk.BOTH, expand=True)

    for c in range(cols_per_row):
        container.columnconfigure(c, weight=1, uniform="popup_cols")
    for r in range(total_rows):
        container.rowconfigure(r, weight=1, uniform="popup_rows")

    for idx, (c_idx, data) in enumerate(active_cols):
        t_info = data["thumbs"][thumb_idx]
        cap = cv2.VideoCapture(data["filepath"])
        cap.set(cv2.CAP_PROP_POS_FRAMES, t_info["frame_idx"])
        ret, frame = cap.read()
        cap.release()

        card = ttk.LabelFrame(
            container,
            text=f"Directorio {c_idx + 1}: {data['filename']}",
            padding=4
        )
        card.grid(row=idx // cols_per_row, column=idx % cols_per_row, sticky="nsew", padx=4, pady=4)

        if ret:
            h_orig, w_orig = frame.shape[:2]
            pil_full = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))

            ts_str = format_timestamp(t_info["timestamp_sec"])
            info_line = f"⏱️ {ts_str}  |  📐 {w_orig}x{h_orig}  |  🎥 {data['meta']['video']}"
            ttk.Label(card, text=info_line, font=("Segoe UI", 9), foreground="#0052cc").pack(side=tk.BOTTOM, pady=2)

            img_holder = ttk.Label(card, anchor="center")
            img_holder.pack(fill=tk.BOTH, expand=True)

            def bind_resize(holder=img_holder, src=pil_full):
                last_sz = [0, 0]
                def on_cfg(event):
                    aw, ah = event.width - 6, event.height - 6
                    if aw <= 20 or ah <= 20 or (abs(aw - last_sz[0]) < 4 and abs(ah - last_sz[1]) < 4):
                        return
                    last_sz[0], last_sz[1] = aw, ah
                    ow, oh = src.size
                    scale = min(aw / ow, ah / oh)
                    resized = src.resize((max(1, int(ow * scale)), max(1, int(oh * scale))), Image.Resampling.LANCZOS)
                    tk_img = ImageTk.PhotoImage(resized)
                    holder.configure(image=tk_img)
                    holder.image = tk_img
                    parent_app.popup_image_references.append(tk_img)
                holder.bind("<Configure>", on_cfg)

            bind_resize()
        else:
            ttk.Label(card, text="No se pudo leer el fotograma.", foreground="red").pack(pady=30)
