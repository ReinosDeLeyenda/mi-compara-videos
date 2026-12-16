from tkinter import ttk
from ui_components import ResponsiveImageLabel
from enlarged_viewer import show_enlarged_window
from comparison_worker import run_nearby_scan
from sync_player import open_sync_player
from row_actions import move_cell_vertical, open_assign_episode_dialog

def render_episode_card(app, paths, row_data, append_to_list=True, target_card=None):
    if append_to_list:
        row_idx = len(app.processed_rows)
        app.processed_rows.append(row_data)
    else:
        row_idx = app.processed_rows.index(row_data)

    is_fully_matched = all(row_data["cols"].get(i) is not None for i in range(len(paths)))
    if is_fully_matched and not app.show_matched_var.get():
        if target_card and target_card.winfo_exists():
            target_card.destroy()
            row_data["_card"] = None
        return

    if target_card and target_card.winfo_exists():
        for child in target_card.winfo_children():
            child.destroy()
        card = target_card
        card.config(text=f"🎬 {row_data['match_key']}")
    else:
        card = ttk.LabelFrame(app.scrollable_frame, text=f"🎬 {row_data['match_key']}", padding=10)
        card.pack(fill="x", expand=True, padx=5, pady=8)

    row_data["_card"] = card

    ep_bar = ttk.Frame(card)
    ep_bar.pack(fill="x", pady=(0, 6))
    ttk.Button(
        ep_bar, text="▶️ Reproducir todas las columnas sincronizadas",
        command=lambda r=row_idx: open_sync_player(app, app.processed_rows[r], 0)
    ).pack(side="left")

    grid = ttk.Frame(card)
    grid.pack(fill="x", expand=True)

    for col_idx in range(len(paths)):
        cell = ttk.Frame(grid, relief="groove", borderwidth=1, padding=8)
        cell.grid(row=0, column=col_idx, sticky="nsew", padx=5)
        grid.columnconfigure(col_idx, weight=1, uniform="dirs")

        order_bar = ttk.Frame(cell)
        order_bar.pack(fill="x", pady=(0, 2))
        ttk.Button(order_bar, text="⬆️", width=3, command=lambda r=row_idx, c=col_idx: move_cell_vertical(app, r, c, -1)).pack(side="right", padx=1)
        ttk.Button(order_bar, text="⬇️", width=3, command=lambda r=row_idx, c=col_idx: move_cell_vertical(app, r, c, 1)).pack(side="right", padx=1)

        data = row_data["cols"][col_idx]
        if not data:
            empty_box = ttk.Frame(cell)
            empty_box.pack(pady=28)
            ttk.Label(empty_box, text="❌ Sin episodio emparejado en este directorio", foreground="red").pack(pady=(0, 8))
            ttk.Button(
                empty_box,
                text="🔎 Buscar y asignar episodio",
                command=lambda r=row_idx, c=col_idx: open_assign_episode_dialog(app, r, c)
            ).pack()
            continue

        meta = data["meta"]
        title = data["filename"] + (f" (+{data['extra_count']} duplicado/s)" if data["extra_count"] > 0 else "")
        ttk.Label(order_bar, text=title, font=("Segoe UI", 10, "bold")).pack(side="left", anchor="w")
        ttk.Label(cell, text=f"📦 {meta['size_mb']} MB  |  ⏱️ {meta['duration']}  |  📊 {meta['bitrate']}", foreground="#0052cc").pack(anchor="w", pady=(2, 4))
        ttk.Label(cell, text=f"🎥 Vídeo: {meta['video']}", font=("Segoe UI", 9)).pack(anchor="w")

        for aud in (meta["audios"] or []):
            ttk.Label(cell, text=f"🔊 {aud}", font=("Segoe UI", 8), foreground="#333").pack(anchor="w")
        if not meta["audios"]:
            ttk.Label(cell, text="🔇 Sin pistas de audio", font=("Segoe UI", 8), foreground="gray").pack(anchor="w")

        q_info = data.get("quality")
        if q_info:
            q_txt = q_info["text"] + ("  [🏆 MEJOR DETALLE VISUAL]" if q_info["is_best"] else "")
            ttk.Label(cell, text=q_txt, font=("Segoe UI", 8, "bold" if q_info["is_best"] else "normal"), foreground="#007a33" if q_info["is_best"] else "#555").pack(anchor="w", pady=(3, 0))

        t_frame = ttk.Frame(cell)
        t_frame.pack(fill="x", expand=True, pady=(8, 0))
        for c_i in range(4):
            t_frame.columnconfigure(c_i, weight=1, uniform="thumbs")

        for t_idx, t_info in enumerate(data["thumbs"]):
            t_box = ttk.Frame(t_frame)
            t_box.grid(row=t_idx // 4, column=t_idx % 4, sticky="nsew", padx=3, pady=3)

            img_lbl = ResponsiveImageLabel(t_box, t_info["pil_img"], app, cursor="hand2", anchor="center")
            img_lbl.pack(fill="x", expand=True)
            img_lbl.bind("<Button-1>", lambda e, r=row_idx, t=t_idx: show_enlarged_window(app, app.processed_rows[r], t))

            txt_lbl = ttk.Label(t_box, text=t_info["label"], font=("Segoe UI", 8), foreground="gray", anchor="center")
            txt_lbl.pack(fill="x", pady=(2, 0))

            ttk.Button(t_box, text="🔍 Escanear cerca", command=lambda r=row_idx, c=col_idx, t=t_idx: run_nearby_scan(app, r, c, t)).pack(fill="x", pady=(2, 0))
            app.ui_thumb_widgets[(row_idx, col_idx, t_idx)] = {"img_lbl": img_lbl, "txt_lbl": txt_lbl}



