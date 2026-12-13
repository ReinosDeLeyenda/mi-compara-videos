import os
import threading
import cv2
from media_analyzer import (
    VIDEO_EXTENSIONS, extract_match_key, get_media_metadata,
    extract_raw_thumbnails, compute_hist, frame_to_pil
)

def run_comparison_job(app, paths, job_id, num_points=4):
    def worker():
        file_map, total_files = {}, 0
        for col_idx, folder in enumerate(paths):
            if not os.path.isdir(folder):
                continue
            for fname in sorted(os.listdir(folder)):
                if os.path.splitext(fname)[1].lower() in VIDEO_EXTENSIONS:
                    key = extract_match_key(fname)
                    lst = file_map.setdefault(key, {}).setdefault(col_idx, [])
                    if not lst:
                        total_files += 1
                    lst.append(os.path.join(folder, fname))

        keys = sorted(file_map.keys())
        if not keys:
            app.root.after(0, lambda: app._on_finished(0, job_id))
            return

        done = 0
        for key in keys:
            if job_id != app._current_job_id:
                return
            row_data = {"match_key": key, "cols": {}}
            for col_idx in range(len(paths)):
                if job_id != app._current_job_id:
                    return
                fpaths = file_map[key].get(col_idx, [])
                if fpaths:
                    fpath = fpaths[0]
                    fname = os.path.basename(fpath)
                    done += 1
                    pct = (done / max(1, total_files)) * 100.0
                    app.root.after(0, lambda p=pct, m=f"Analizando [{done}/{total_files}]: {fname}": (
                        app._show_progress(p, m) if job_id == app._current_job_id else None
                    ))
                    meta = get_media_metadata(fpath)
                    thumbs, q_sum = extract_raw_thumbnails(fpath, num_points=num_points)
                    row_data["cols"][col_idx] = {
                        "filepath": fpath, "filename": fname,
                        "extra_count": len(fpaths) - 1, "meta": meta,
                        "thumbs": thumbs, "quality": q_sum
                    }
                else:
                    row_data["cols"][col_idx] = None

            valid = [c for c in row_data["cols"].values() if c and c["quality"]["score"] > 0]
            if len(valid) > 1:
                max(valid, key=lambda x: x["quality"]["score"])["quality"]["is_best"] = True

            if job_id == app._current_job_id:
                app.root.after(0, lambda rd=row_data: app._append_row_ui(paths, rd, job_id))

        if job_id == app._current_job_id:
            app.root.after(0, lambda: app._on_finished(len(keys), job_id))

    threading.Thread(target=worker, daemon=True).start()

def run_nearby_scan(app, row_idx, ref_col_idx, thumb_idx):
    if row_idx >= len(app.processed_rows):
        return
    row = app.processed_rows[row_idx]
    ref_data = row["cols"].get(ref_col_idx)
    if not ref_data or thumb_idx >= len(ref_data["thumbs"]):
        return

    ref_t = ref_data["thumbs"][thumb_idx]
    scan_sec = float(app.scan_range_var.get().replace("±", "").replace("s", ""))
    targets = [(c_i, d) for c_i, d in row["cols"].items() if c_i != ref_col_idx and d]
    if not targets:
        return

    app._show_progress(0.0, f"Escaneando ±{int(scan_sec)}s alrededor de '{ref_t['label']}' en {row['match_key']}...")

    def worker():
        found = 0
        for t_i, (col_idx, col_data) in enumerate(targets):
            cap = cv2.VideoCapture(col_data["filepath"])
            if not cap.isOpened():
                continue
            tot_f = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
            if tot_f <= 0:
                cap.release()
                continue

            center = int(tot_f * ref_t["pct"])
            win = int(scan_sec * fps)
            step = max(1, int(fps / (3 if scan_sec <= 15 else 2)))
            frames = list(range(max(0, center - win), min(tot_f - 1, center + win) + 1, step))

            best_score, best_frame, best_f = -1.0, None, center
            for idx_f, f_idx in enumerate(frames):
                cap.set(cv2.CAP_PROP_POS_FRAMES, f_idx)
                ret, frame = cap.read()
                if ret:
                    score = cv2.compareHist(ref_t["hist"], compute_hist(frame), cv2.HISTCMP_CORREL)
                    if score > best_score:
                        best_score, best_frame, best_f = score, frame.copy(), f_idx
                if idx_f % 5 == 0:
                    p = ((t_i + (idx_f / max(1, len(frames)))) / len(targets)) * 100.0
                    app.root.after(0, lambda val=p: app._show_progress(val))
            cap.release()

            if best_frame is not None:
                diff = (best_f - center) / fps
                sim = max(0, min(100, int(best_score * 100)))
                txt = f"{ref_t['label']} ({'+' if diff >= 0 else ''}{diff:.1f}s | {sim}%)"
                found += 1
                new_pil = frame_to_pil(best_frame, max_size=(480, 270))
                col_data["thumbs"][thumb_idx].update({
                    "frame_idx": best_f, "timestamp_sec": best_f / fps, "pil_img": new_pil
                })

                def upd(ci=col_idx, po=new_pil, tx=txt):
                    w = app.ui_thumb_widgets.get((row_idx, ci, thumb_idx))
                    if w:
                        w["img_lbl"].set_pil_image(po)
                        w["txt_lbl"].config(text=tx, foreground="#007a33")
                app.root.after(0, upd)

        app.root.after(0, lambda: (
            app._show_progress(100.0, f"Escaneo ±{int(scan_sec)}s completado ({found} directorio/s ajustado/s)."),
            app.root.after(1200, app._hide_progress)
        ))

    threading.Thread(target=worker, daemon=True).start()


