import os
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
import cv2
from media_analyzer import (
    get_media_metadata, extract_raw_thumbnails, compute_hist, frame_to_pil
)
from visual_matcher import build_matched_groups
from disk_profiler import resolve_worker_threads

def run_comparison_job(app, paths, job_id, num_points=4, match_mode="nombre", episode_urls=None, col_offsets=None, thread_setting="Auto"):
    def worker():
        def prog_cb(pct, msg):
            if job_id == app._current_job_id:
                app.root.after(0, lambda p=pct, m=msg: app._show_progress(p, m))

        workers, disk_desc = resolve_worker_threads(paths, thread_setting)
        prog_cb(1.0, f'Iniciando ({disk_desc})...')
        matched_rows = build_matched_groups(
            paths, mode=match_mode, progress_cb=prog_cb,
            episode_urls=episode_urls, fp_cache=app.fp_cache, col_offsets=col_offsets, max_workers=workers
        )
        if not matched_rows:
            app.root.after(0, lambda: app._on_finished(0, job_id))
            return

        # Recolectar archivos únicos que aún no están en caché
        unique_to_analyze = {}
        for _, cols_dict in matched_rows:
            for fpaths in cols_dict.values():
                if fpaths:
                    fpath = fpaths[0]
                    if (fpath, num_points) not in app.file_data_cache:
                        unique_to_analyze[fpath] = os.path.basename(fpath)

        base_offset = 45.0 if match_mode == "visual" else 0.0
        scale_span = 100.0 - base_offset
        total_new = len(unique_to_analyze)
        cache_lock = threading.Lock()

        def analyze_single_file(fpath):
            if job_id != app._current_job_id:
                return None
            meta = get_media_metadata(fpath)
            try:
                br_val = int(str(meta.get("bitrate", "0")).split()[0])
            except Exception:
                br_val = 0
            thumbs, q_sum, bounds = extract_raw_thumbnails(fpath, num_points=num_points, bitrate_kbps=br_val)
            entry = {"meta": meta, "thumbs": thumbs, "quality": dict(q_sum), "bounds": bounds}
            with cache_lock:
                app.file_data_cache[(fpath, num_points)] = entry
            return entry

        if total_new > 0:
            pass
            done_count = 0
            with ThreadPoolExecutor(max_workers=workers) as executor:
                futures = {executor.submit(analyze_single_file, fp): fp for fp in unique_to_analyze}
                for fut in as_completed(futures):
                    if job_id != app._current_job_id:
                        return
                    fp = futures[fut]
                    fut.result()
                    done_count += 1
                    pct = base_offset + (done_count / total_new) * scale_span
                    fname = unique_to_analyze[fp]
                    app.root.after(0, lambda p=pct, m=f"Analizando en paralelo [{done_count}/{total_new}]: {fname}": (
                        app._show_progress(p, m) if job_id == app._current_job_id else None
                    ))

        # Construir y renderizar filas ordenadas desde la caché ya poblada
        for row_label, cols_dict in matched_rows:
            if job_id != app._current_job_id:
                return
            row_data = {"match_key": row_label, "cols": {}}
            for col_idx in range(len(paths)):
                fpaths = cols_dict.get(col_idx, [])
                if fpaths:
                    fpath = fpaths[0]
                    cached = app.file_data_cache.get((fpath, num_points))
                    if cached:
                        q_copy = dict(cached["quality"])
                        q_copy["is_best"] = False
                        row_data["cols"][col_idx] = {
                            "filepath": fpath, "filename": os.path.basename(fpath),
                            "extra_count": len(fpaths) - 1, "meta": cached["meta"],
                            "thumbs": cached["thumbs"], "quality": q_copy,
                            "bounds": cached["bounds"]
                        }
                else:
                    row_data["cols"][col_idx] = None

            valid = [c for c in row_data["cols"].values() if c and c["quality"]["score"] > 0]
            if len(valid) > 1:
                max(valid, key=lambda x: x["quality"]["score"])["quality"]["is_best"] = True

            if job_id == app._current_job_id:
                app.root.after(0, lambda rd=row_data: app._append_row_ui(paths, rd, job_id))

        if job_id == app._current_job_id:
            app.root.after(0, lambda: app._on_finished(len(matched_rows), job_id))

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



