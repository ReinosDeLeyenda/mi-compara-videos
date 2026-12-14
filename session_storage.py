import os
import json
from tkinter import filedialog, messagebox
from media_analyzer import open_hw_capture, frame_to_pil, compute_hist

def export_comparison_session(app):
    if not app.processed_rows:
        messagebox.showwarning("Aviso", "No hay ninguna comparativa activa para guardar.")
        return

    filepath = filedialog.asksaveasfilename(
        title="Guardar comparativa actual",
        defaultextension=".json",
        filetypes=[("Archivo de Comparativa JSON", "*.json")],
        initialfile="comparativa_serie.json"
    )
    if not filepath:
        return

    dirs = [c.path_var.get().strip() for c in app.columns]
    serialized_rows = []

    for row in app.processed_rows:
        cols_out = {}
        for col_idx, data in row["cols"].items():
            if not data:
                cols_out[str(col_idx)] = None
                continue
            thumbs_out = []
            for t in data.get("thumbs", []):
                thumbs_out.append({
                    "label": t["label"],
                    "pct": t["pct"],
                    "frame_idx": t["frame_idx"],
                    "timestamp_sec": t["timestamp_sec"]
                })
            cols_out[str(col_idx)] = {
                "filepath": data["filepath"],
                "filename": data["filename"],
                "extra_count": data.get("extra_count", 0),
                "meta": data["meta"],
                "quality": data["quality"],
                "bounds": list(data.get("bounds", (0.0, 0.0, 0.0))),
                "thumbs": thumbs_out
            }
        serialized_rows.append({"match_key": row["match_key"], "cols": cols_out})

    payload = {
        "directories": dirs,
        "num_points": app.num_points_var.get(),
        "episode_urls": app.episode_urls,
        "rows": serialized_rows
    }

    try:
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)
        app.status_var.set(f"Comparativa guardada en: {os.path.basename(filepath)}")
    except Exception as e:
        messagebox.showerror("Error", f"No se pudo guardar la comparativa:\n{e}")

def import_comparison_session(app):
    filepath = filedialog.askopenfilename(
        title="Cargar comparativa guardada",
        filetypes=[("Archivo de Comparativa JSON", "*.json")]
    )
    if not filepath:
        return

    try:
        with open(filepath, "r", encoding="utf-8") as f:
            payload = json.load(f)
    except Exception as e:
        messagebox.showerror("Error", f"Error leyendo el archivo:\n{e}")
        return

    app._current_job_id += 1
    app._loading_config = True

    for c in app.columns:
        c.frame.destroy()
    app.columns.clear()
    app._reset_results_view()

    saved_dirs = payload.get("directories", [])
    for p in (saved_dirs if len(saved_dirs) >= 2 else [saved_dirs[0] if saved_dirs else "", ""]):
        app.add_column(p)

    app.num_points_var.set(str(payload.get("num_points", "4")))
    app.episode_urls = payload.get("episode_urls", [])
    app._loading_config = False
    app.save_config()

    app._show_progress(0.0, "Restaurando capturas de la comparativa...")
    rows_in = payload.get("rows", [])

    for r_i, r_item in enumerate(rows_in):
        row_data = {"match_key": r_item["match_key"], "cols": {}}
        for col_idx in range(len(app.columns)):
            c_raw = r_item["cols"].get(str(col_idx))
            if not c_raw or not os.path.exists(c_raw["filepath"]):
                row_data["cols"][col_idx] = None
                continue

            fpath = c_raw["filepath"]
            cap = open_hw_capture(fpath)
            rebuilt_thumbs = []
            if cap.isOpened():
                for t_meta in c_raw.get("thumbs", []):
                    cap.set(1, t_meta["frame_idx"])  # 1 = cv2.CAP_PROP_POS_FRAMES
                    ret, frame = cap.read()
                    if ret:
                        rebuilt_thumbs.append({
                            "label": t_meta["label"],
                            "pct": t_meta["pct"],
                            "pil_img": frame_to_pil(frame, max_size=(480, 270)),
                            "hist": compute_hist(frame),
                            "frame_idx": t_meta["frame_idx"],
                            "timestamp_sec": t_meta["timestamp_sec"]
                        })
                cap.release()

            row_data["cols"][col_idx] = {
                "filepath": fpath,
                "filename": c_raw["filename"],
                "extra_count": c_raw.get("extra_count", 0),
                "meta": c_raw["meta"],
                "thumbs": rebuilt_thumbs,
                "quality": c_raw["quality"],
                "bounds": tuple(c_raw.get("bounds", (0.0, 0.0, 0.0)))
            }

        app.processed_rows.append(row_data)
        app._show_progress(((r_i + 1) / max(1, len(rows_in))) * 100.0)

    app.redraw_all_rows()
    app._hide_progress()
    app.status_var.set(f"Comparativa restaurada: {len(app.processed_rows)} episodio(s) cargado(s).")
