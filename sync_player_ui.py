import tkinter as tk
from tkinter import ttk
from media_analyzer import format_timestamp

def build_player_window(parent_root, match_key, streams, initial_sec, max_dur, callbacks):
    win = tk.Toplevel(parent_root)
    win.title(f"Reproductor Sincronizado - {match_key}")
    try:
        win.state("zoomed")
    except Exception:
        win.geometry("1600x900")

    ctrl = ttk.Frame(win, padding=(12, 8))
    ctrl.pack(side=tk.BOTTOM, fill=tk.X)

    btn_play = ttk.Button(ctrl, text="⏸️ Pausa", width=11, command=callbacks["toggle_play"])
    btn_play.pack(side=tk.LEFT, padx=4)

    ttk.Button(ctrl, text="⏪ -5s", width=7, command=lambda: callbacks["jump"](-5.0)).pack(side=tk.LEFT, padx=2)
    ttk.Button(ctrl, text="⏮️ -1f", width=6, command=lambda: callbacks["step"](-1)).pack(side=tk.LEFT, padx=2)
    ttk.Button(ctrl, text="+1f ⏭️", width=6, command=lambda: callbacks["step"](1)).pack(side=tk.LEFT, padx=2)
    ttk.Button(ctrl, text="+5s ⏩", width=7, command=lambda: callbacks["jump"](5.0)).pack(side=tk.LEFT, padx=2)

    gpu_var = tk.BooleanVar(value=False)
    gpu_chk = ttk.Checkbutton(ctrl, text="⚡ Aceleración GPU", variable=gpu_var, command=callbacks["toggle_gpu"])
    gpu_chk.pack(side=tk.LEFT, padx=(12, 2))

    gpu_lbl = ttk.Label(ctrl, text="(CPU)", font=("Segoe UI", 8), foreground="gray")
    gpu_lbl.pack(side=tk.LEFT, padx=(0, 8))

    time_var = tk.StringVar(value=f"{format_timestamp(initial_sec)} / {format_timestamp(max_dur)}")
    ttk.Label(ctrl, textvariable=time_var, font=("Segoe UI", 9, "bold"), width=18, anchor="center").pack(side=tk.LEFT, padx=6)

    seek_var = tk.DoubleVar(value=initial_sec)
    seek_scale = ttk.Scale(ctrl, from_=0.0, to=max_dur, variable=seek_var, orient=tk.HORIZONTAL)
    seek_scale.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=8)

    grid = ttk.Frame(win, padding=6)
    grid.pack(fill=tk.BOTH, expand=True)

    cols_per_row = 2 if len(streams) > 1 else 1
    total_rows = (len(streams) + cols_per_row - 1) // cols_per_row

    for c in range(cols_per_row):
        grid.columnconfigure(c, weight=1, uniform="sync_cols")
    for r in range(total_rows):
        grid.rowconfigure(r, weight=1, uniform="sync_rows")

    for idx, st in enumerate(streams):
        off = st.offset_sec
        off_str = f" (Desfase: {'+' if off >= 0 else ''}{off:.1f}s)" if abs(off) > 0.05 else ""
        card = ttk.LabelFrame(grid, text=f"Dir {st.col_idx + 1}: {st.data['filename']}{off_str}", padding=4)
        card.grid(row=idx // cols_per_row, column=idx % cols_per_row, sticky="nsew", padx=4, pady=4)

        st.ts_lbl = ttk.Label(card, text=f"🎥 {st.data['meta']['video']}", font=("Segoe UI", 8), foreground="#0052cc")
        st.ts_lbl.pack(side=tk.BOTTOM, pady=2)

        st.holder = ttk.Label(card, anchor="center", background="black")
        st.holder.pack(fill=tk.BOTH, expand=True)

    win.bind("<space>", callbacks["toggle_play"])
    seek_scale.bind("<ButtonPress-1>", callbacks["scale_press"])
    seek_scale.bind("<ButtonRelease-1>", callbacks["scale_release"])
    win.protocol("WM_DELETE_WINDOW", callbacks["on_close"])

    return {
        "win": win,
        "btn_play": btn_play,
        "gpu_var": gpu_var,
        "gpu_lbl": gpu_lbl,
        "time_var": time_var,
        "seek_var": seek_var
    }
