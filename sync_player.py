import time
from media_analyzer import format_timestamp
from video_stream import SyncStream
from sync_player_ui import build_player_window

def open_sync_player(parent_app, row, start_thumb_idx=0):
    active_cols = [(c_idx, data) for c_idx, data in sorted(row["cols"].items()) if data is not None]
    if not active_cols:
        return

    # Obtener duración útil (sin créditos) del primer vídeo como referencia maestra
    ref_bounds = active_cols[0][1].get("bounds", (0.0, 0.0, 0.0))
    ref_start, ref_end, ref_tot = ref_bounds
    ref_active_dur = max(10.0, (ref_end - ref_start) if ref_end > ref_start else ref_tot)

    thumbs0 = active_cols[0][1].get("thumbs", [])
    init_abs_sec = thumbs0[start_thumb_idx]["timestamp_sec"] if start_thumb_idx < len(thumbs0) else ref_start
    init_rel_sec = max(0.0, init_abs_sec - ref_start)

    streams = []
    for c_idx, data in active_cols:
        b_start, b_end, b_tot = data.get("bounds", (0.0, 0.0, 0.0))
        b_active_dur = max(10.0, (b_end - b_start) if b_end > b_start else b_tot)
        # Compensar diferencia de créditos y velocidad (ej. 23.98fps vs 25fps PAL)
        ratio = b_active_dur / ref_active_dur
        st = SyncStream(c_idx, data, start_sec=b_start, end_sec=b_end, speed_ratio=ratio)
        if st.cap.isOpened():
            streams.append(st)

    if not streams:
        return

    max_dur = ref_active_dur
    state = {"playing": True, "closed": False, "master_sec": init_rel_sec, "seeking": False}
    ui = {}

    def sync_all(force_seek=False):
        m_sec = max(0.0, min(max_dur, state["master_sec"]))
        state["master_sec"] = m_sec
        if not state["seeking"]:
            ui["seek_var"].set(m_sec)
        ui["time_var"].set(f"{format_timestamp(m_sec)} / {format_timestamp(max_dur)}")
        fast = ui["gpu_var"].get()
        for st in streams:
            st.seek_and_draw(m_sec, force_seek=force_seek, fast_scale=fast)

    def toggle_play(event=None):
        state["playing"] = not state["playing"]
        ui["btn_play"].config(text="⏸️ Pausa" if state["playing"] else "▶️ Reproducir")

    def jump(delta):
        state["master_sec"] = max(0.0, min(max_dur, state["master_sec"] + delta))
        sync_all(force_seek=True)

    def step(delta_f):
        if state["playing"]:
            toggle_play()
        base_fps = streams[0].fps or 25.0
        state["master_sec"] = max(0.0, min(max_dur, state["master_sec"] + (delta_f / base_fps)))
        sync_all(force_seek=True)

    def toggle_gpu():
        use_hw = ui["gpu_var"].get()
        hw_count = sum(1 for st in streams if st.set_gpu(use_hw))
        if use_hw:
            ui["gpu_lbl"].config(
                text=f"(GPU Activa: {hw_count}/{len(streams)})" if hw_count > 0 else "(No soportada -> CPU)",
                foreground="#007a33" if hw_count > 0 else "#b35900"
            )
        else:
            ui["gpu_lbl"].config(text="(CPU)", foreground="gray")
        sync_all(force_seek=True)

    def on_close():
        state["closed"] = True
        for st in streams:
            st.release()
        ui["win"].destroy()

    callbacks = {
        "toggle_play": toggle_play, "jump": jump, "step": step, "toggle_gpu": toggle_gpu,
        "scale_press": lambda e: state.update({"seeking": True}),
        "scale_release": lambda e: (state.update({"master_sec": ui["seek_var"].get(), "seeking": False}), sync_all(True)),
        "on_close": on_close
    }

    ui = build_player_window(parent_app.root, row["match_key"], streams, init_rel_sec, max_dur, callbacks)
    frame_interval = 1.0 / min(60.0, max(15.0, streams[0].fps or 25.0))

    def playback_loop():
        if state["closed"]:
            return
        t0 = time.perf_counter()
        if state["playing"] and not state["seeking"]:
            state["master_sec"] += frame_interval
            if state["master_sec"] >= max_dur:
                state["master_sec"] = max_dur
                state["playing"] = False
                ui["btn_play"].config(text="▶️ Reproducir")
            sync_all(force_seek=False)

        elapsed = time.perf_counter() - t0
        ui["win"].after(max(5, int((frame_interval - elapsed) * 1000)), playback_loop)

    ui["win"].after(100, lambda: (sync_all(force_seek=True), playback_loop()))
