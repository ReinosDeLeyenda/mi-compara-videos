import cv2
from PIL import Image, ImageTk
from media_analyzer import format_timestamp

def create_video_capture(filepath, use_gpu=False):
    if use_gpu and hasattr(cv2, "CAP_PROP_HW_ACCELERATION") and hasattr(cv2, "VIDEO_ACCELERATION_ANY"):
        try:
            cap = cv2.VideoCapture(filepath, cv2.CAP_FFMPEG, [
                cv2.CAP_PROP_HW_ACCELERATION, cv2.VIDEO_ACCELERATION_ANY
            ])
            if cap.isOpened():
                hw_active = (cap.get(cv2.CAP_PROP_HW_ACCELERATION) != 0)
                return cap, hw_active
        except Exception:
            pass
    return cv2.VideoCapture(filepath), False

class SyncStream:
    def __init__(self, col_idx, data, start_sec=0.0, end_sec=None, speed_ratio=1.0):
        self.col_idx = col_idx
        self.data = data
        self.cap, self.hw_active = create_video_capture(data["filepath"], use_gpu=False)
        self.fps = (self.cap.get(cv2.CAP_PROP_FPS) or 25.0) if self.cap.isOpened() else 25.0
        self.tot_frames = int(self.cap.get(cv2.CAP_PROP_FRAME_COUNT)) if self.cap.isOpened() else 0
        self.dur_sec = (self.tot_frames / self.fps) if self.fps > 0 else 0.0

        self.start_sec = start_sec
        self.end_sec = end_sec if (end_sec and end_sec > start_sec) else self.dur_sec
        self.speed_ratio = speed_ratio
        self.offset_sec = start_sec

        self.last_f_idx = -1
        self.last_pil = None
        self.holder = None
        self.ts_lbl = None
        self.tk_img = None

    def set_gpu(self, use_gpu):
        if self.cap:
            self.cap.release()
        self.cap, self.hw_active = create_video_capture(self.data["filepath"], use_gpu=use_gpu)
        self.last_f_idx = -1
        return self.hw_active

    def render_frame(self, pil_img, fast_scale=False):
        if not self.holder:
            return
        aw, ah = self.holder.winfo_width() - 4, self.holder.winfo_height() - 4
        if aw <= 20 or ah <= 20:
            aw, ah = 640, 360
        ow, oh = pil_img.size
        scale = min(aw / ow, ah / oh)
        nw, nh = max(1, int(ow * scale)), max(1, int(oh * scale))
        mode = Image.Resampling.NEAREST if fast_scale else Image.Resampling.BILINEAR
        resized = pil_img.resize((nw, nh), mode)
        self.tk_img = ImageTk.PhotoImage(resized)
        self.holder.configure(image=self.tk_img)

    def seek_and_draw(self, rel_master_sec, force_seek=False, fast_scale=False):
        if self.tot_frames <= 0:
            return
        # Mapear tiempo relativo útil aplicando proporción PAL/NTSC y corte de créditos
        target_sec = max(self.start_sec, min(self.end_sec, self.start_sec + (rel_master_sec * self.speed_ratio)))
        target_f = max(0, min(self.tot_frames - 1, int(target_sec * self.fps)))

        if target_f == self.last_f_idx and not force_seek:
            if self.last_pil is not None:
                self.render_frame(self.last_pil, fast_scale)
            return

        diff_f = target_f - self.last_f_idx
        if 1 <= diff_f <= 4 and not force_seek:
            ret, frame = False, None
            for _ in range(diff_f):
                ret, frame = self.cap.read()
        else:
            self.cap.set(cv2.CAP_PROP_POS_FRAMES, target_f)
            ret, frame = self.cap.read()

        if ret and frame is not None:
            self.last_f_idx = target_f
            self.last_pil = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
            self.render_frame(self.last_pil, fast_scale)
            hw_tag = " [GPU]" if self.hw_active else ""
            if self.ts_lbl:
                self.ts_lbl.config(
                    text=f"⏱️ {format_timestamp(target_sec)} (Útil: {format_timestamp(self.end_sec)}) | Frame: {target_f}{hw_tag}"
                )

    def release(self):
        if self.cap:
            self.cap.release()
