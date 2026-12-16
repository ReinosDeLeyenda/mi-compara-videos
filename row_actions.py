import os
import tkinter as tk
from tkinter import ttk
from media_analyzer import VIDEO_EXTENSIONS, get_media_metadata, extract_raw_thumbnails

def move_cell_vertical(app, row_idx, col_idx, direction):
    """Intercambia el archivo de (row_idx, col_idx) con la fila superior (-1) o inferior (+1)."""
    target_row = row_idx + direction
    if target_row < 0 or target_row >= len(app.processed_rows):
        return

    c1 = app.processed_rows[row_idx]["cols"].get(col_idx)
    c2 = app.processed_rows[target_row]["cols"].get(col_idx)
    app.processed_rows[row_idx]["cols"][col_idx] = c2
    app.processed_rows[target_row]["cols"][col_idx] = c1

    _recalculate_row_winners(app, (row_idx, target_row))
    app.refresh_specific_rows([row_idx, target_row])

def _recalculate_row_winners(app, row_indices):
    for r_i in row_indices:
        if 0 <= r_i < len(app.processed_rows):
            valid = [c for c in app.processed_rows[r_i]["cols"].values() if c and c["quality"]["score"] > 0]
            for c in valid:
                c["quality"]["is_best"] = False
            if len(valid) > 1:
                max(valid, key=lambda x: x["quality"]["score"])["quality"]["is_best"] = True

def open_assign_episode_dialog(app, row_idx, col_idx):
    """Abre un buscador en vivo para asignar un vídeo del directorio a un hueco vacío."""
    if col_idx >= len(app.columns):
        return
    folder = app.columns[col_idx].path_var.get().strip()
    if not os.path.isdir(folder):
        return

    # Mapear en qué fila está cada archivo y si esa fila tiene pareja en otra columna
    placed_map = {}
    for r_i, r_data in enumerate(app.processed_rows):
        c_data = r_data["cols"].get(col_idx)
        if c_data:
            active_in_row = sum(1 for v in r_data["cols"].values() if v is not None)
            placed_map[c_data["filepath"]] = (r_i, active_in_row > 1)

    all_files = []
    for fname in sorted(os.listdir(folder)):
        if os.path.splitext(fname)[1].lower() in VIDEO_EXTENSIONS:
            fpath = os.path.join(folder, fname)
            info = placed_map.get(fpath)
            if info is None:
                in_row, is_paired, status = None, False, "🟢 (Sin fila)"
            else:
                in_row, is_paired = info
                status = f"🟡 (Emparejado en fila #{in_row + 1})" if is_paired else f"🟢 (Huérfano en fila #{in_row + 1})"
            all_files.append({
                "fname": fname, "fpath": fpath,
                "in_row": in_row, "is_paired": is_paired,
                "display": f"{status}  {fname}"
            })

    # Ordenar poniendo primero los que NO están emparejados con otra columna
    all_files.sort(key=lambda x: (x["is_paired"], x["fname"].lower()))

    dlg = tk.Toplevel(app.root)
    dlg.title(f"Asignar vídeo a: {app.processed_rows[row_idx]['match_key']} (Dir {col_idx + 1})")
    dlg.geometry("760x440")
    dlg.transient(app.root)
    dlg.grab_set()

    top = ttk.Frame(dlg, padding=10)
    top.pack(fill="x")
    ttk.Label(top, text="🔎 Filtrar:").pack(side="left", padx=(0, 6))
    search_var = tk.StringVar()
    entry = ttk.Entry(top, textvariable=search_var)
    entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
    entry.focus_set()

    show_assigned_var = tk.BooleanVar(value=False)

    list_frame = ttk.Frame(dlg, padding=(10, 0, 10, 8))
    list_frame.pack(fill="both", expand=True)

    scrollbar = ttk.Scrollbar(list_frame, orient="vertical")
    listbox = tk.Listbox(list_frame, yscrollcommand=scrollbar.set, font=("Segoe UI", 9), activestyle="none")
    scrollbar.config(command=listbox.yview)
    scrollbar.pack(side="right", fill="y")
    listbox.pack(side="left", fill="both", expand=True)

    filtered_items = []

    def update_list(*args):
        q = search_var.get().strip().lower()
        include_matched = show_assigned_var.get()
        listbox.delete(0, "end")
        filtered_items.clear()
        for item in all_files:
            if not include_matched and item["is_paired"]:
                continue
            if not q or q in item["fname"].lower():
                filtered_items.append(item)
                listbox.insert("end", item["display"])
        if filtered_items:
            listbox.selection_set(0)

    ttk.Checkbutton(
        top, text="👁️ Mostrar emparejados",
        variable=show_assigned_var, command=update_list
    ).pack(side="right")

    def assign_selected(event=None):
        sel = listbox.curselection()
        if not sel:
            return
        chosen = filtered_items[sel[0]]
        fpath, fname = chosen["fpath"], chosen["fname"]
        old_row = chosen["in_row"]

        # Si estaba en otra fila de esta misma columna, lo sacamos de allí
        if old_row is not None and old_row != row_idx:
            app.processed_rows[old_row]["cols"][col_idx] = None

        try:
            pts = max(4, min(400, int(app.num_points_var.get())))
        except ValueError:
            pts = 4

        cache_key = (fpath, pts)
        if cache_key in app.file_data_cache:
            cached = app.file_data_cache[cache_key]
            q_copy = dict(cached["quality"])
            q_copy["is_best"] = False
            new_cell = {
                "filepath": fpath, "filename": fname, "extra_count": 0,
                "meta": cached["meta"], "thumbs": cached["thumbs"],
                "quality": q_copy, "bounds": cached["bounds"]
            }
        else:
            meta = get_media_metadata(fpath)
            try:
                br_val = int(str(meta.get("bitrate", "0")).split()[0])
            except Exception:
                br_val = 0
            thumbs, q_sum, bounds = extract_raw_thumbnails(fpath, num_points=pts, bitrate_kbps=br_val)
            app.file_data_cache[cache_key] = {"meta": meta, "thumbs": thumbs, "quality": dict(q_sum), "bounds": bounds}
            new_cell = {
                "filepath": fpath, "filename": fname, "extra_count": 0,
                "meta": meta, "thumbs": thumbs, "quality": q_sum, "bounds": bounds
            }

        app.processed_rows[row_idx]["cols"][col_idx] = new_cell
        affected = [row_idx] + ([old_row] if old_row is not None else [])
        _recalculate_row_winners(app, affected)

        dlg.destroy()
        rows_to_refresh = [row_idx]
        if old_row is not None and old_row != row_idx:
            if all(v is None for v in app.processed_rows[old_row]["cols"].values()):
                old_card = app.processed_rows[old_row].get("_card")
                if old_card and old_card.winfo_exists():
                    old_card.destroy()
                app.processed_rows.pop(old_row)
                # Si la fila eliminada estaba antes que row_idx, ajustar índice
                if old_row < row_idx:
                    rows_to_refresh = [row_idx - 1]
            else:
                rows_to_refresh.append(old_row)

        app.refresh_specific_rows(rows_to_refresh)

    search_var.trace_add("write", update_list)
    listbox.bind("<Double-Button-1>", assign_selected)
    dlg.bind("<Return>", assign_selected)
    update_list()

    btn_bar = ttk.Frame(dlg, padding=(10, 4, 10, 10))
    btn_bar.pack(fill="x")
    ttk.Button(btn_bar, text="✅ Asignar episodio seleccionado", command=assign_selected).pack(side="right")
    ttk.Button(btn_bar, text="Cancelar", command=dlg.destroy).pack(side="right", padx=6)




