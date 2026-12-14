import cv2
import numpy as np

def _frame_hist(frame_bgr):
    small = cv2.resize(frame_bgr, (64, 36))
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    h = cv2.calcHist([hsv], [0, 1], None, [16, 16], [0, 180, 0, 256])
    cv2.normalize(h, h, 0, 1, cv2.NORM_MINMAX)
    return h

def find_active_bounds_from_cap(cap, fps, tot_f):
    """Detecta inicio y fin útil reutilizando un VideoCapture ya abierto (sin reabrir disco)."""
    dur = tot_f / fps if fps > 0 else 0.0
    if dur < 120:
        return 0.0, dur, dur

    end_sec = dur
    scan_tail_start = max(0.0, dur - 105.0)
    dark_streak = 0

    # Saltos de 4 segundos hacia atrás (3x menos seeks en disco)
    t = dur - 2.0
    while t >= scan_tail_start:
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(t * fps))
        ret, frame = cap.read()
        if ret:
            small = cv2.resize(frame, (80, 45))
            gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
            if float(np.mean(gray)) < 28.0 and float(np.std(gray)) < 45.0:
                dark_streak += 1
            else:
                if dark_streak >= 2:
                    end_sec = t + 2.0
                    break
                dark_streak = 0
        t -= 4.0

    start_sec = 0.0
    t = 0.0
    while t <= min(16.0, dur * 0.08):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(t * fps))
        ret, frame = cap.read()
        if ret:
            small = cv2.resize(frame, (80, 45))
            gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
            if float(np.mean(gray)) > 22.0:
                start_sec = t
                break
        t += 2.0

    if end_sec <= start_sec + 60.0:
        end_sec = dur
    return start_sec, end_sec, dur
