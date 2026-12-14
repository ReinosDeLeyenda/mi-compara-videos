import time
from media_analyzer import format_timestamp
from video_stream import SyncStream
from sync_player_ui import build_player_window

def open_sync_player(parent_app, row, start_thumb_idx=0):
    active_cols = [
        (c_idx, data) for c_idx, data in sorted(row["cols"].items())
        if data is not None
    ]
    if not active_cols:
        return

    streams = []
    ref_base_sec = 0.0
    for idx, (c_idx, data) in enumerate(active_cols):
        thumbs = data.get("thumbs", [])
        t_sec = thumbs[start_thumb_idx]["timestamp_sec"] if start_thumb_idx < len(thumbs) else 0.0
        if idx == 0:
            ref_base_sec = t_sec
            offset_sec = 0.0
        else:
            offset_sec = t_sec - ref_base_sec

        st = SyncStream(c_idx, data, offset_sec)
        if st.cap.isOpened():
            streams.append(st)

    if not streams:
        return

    max_dur = max(s.dur_sec for s in streams) or 1.0
    state = {"playing": True, "closed": False, "master_sec": ref_base_sec, "seeking": False}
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
            if hw_count > 0:
                ui["gpu_lbl"].config(text=f"(GPU Activa: {hw_count}/{len(streams)})", foreground="#007a33")
            else:
                ui["gpu_lbl"].config(text="(No soportada -> CPU)", foreground="#b35900")
        else:
            ui["gpu_lbl"].config(text="(CPU)", foreground="gray")
        sync_all(force_seek=True)

    def on_close():
        state["closed"] = True
        for st in streams:
            st.release()
        ui["win"].destroy()

    callbacks = {
        "toggle_play": toggle_play,
        "jump": jump,
        "step": step,
        "toggle_gpu": toggle_gpu,
        "scale_press": lambda e: state.update({"seeking": True}),
        "scale_release": lambda e: (state.update({"master_sec": ui["seek_var"].get(), "seeking": False}), sync_all(True)),
        "on_close": on_close
    }

    ui = build_player_window(parent_app.root, row["match_key"], streams, ref_base_sec, max_dur, callbacks)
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
