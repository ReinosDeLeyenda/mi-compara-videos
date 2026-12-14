import cv2
import numpy as np

def _frame_hist(frame_bgr):
    small = cv2.resize(frame_bgr, (96, 54))
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    h = cv2.calcHist([hsv], [0, 1], None, [16, 16], [0, 180, 0, 256])
    cv2.normalize(h, h, 0, 1, cv2.NORM_MINMAX)
    return h

def find_active_bounds(filepath):
    """
    Detecta el inicio y fin del contenido útil (ignorando fundidos a negro,
    cortinillas iniciales o créditos finales estáticos/oscuros).
    Devuelve (start_sec, end_sec, total_dur_sec).
    """
    cap = cv2.VideoCapture(filepath)
    if not cap.isOpened():
        return 0.0, 0.0, 0.0

    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    tot_f = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    dur = tot_f / fps if fps > 0 else 0.0
    if dur < 120:
        cap.release()
        return 0.0, dur, dur

    # 1. Buscar final real de trama (últimos 110 segundos hacia atrás)
    # Los créditos suelen tener fondo muy oscuro (<25 brillo) o cambios bruscos de corte a negro
    end_sec = dur
    scan_tail_start = max(0.0, dur - 110.0)
    dark_streak = 0
    last_bright_sec = dur

    t = dur - 1.0
    while t >= scan_tail_start:
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(t * fps))
        ret, frame = cap.read()
        if ret:
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            mean_luma = float(np.mean(gray))
            std_luma = float(np.std(gray))
            # Pantalla negra o créditos blancos sobre fondo negro puro
            if mean_luma < 28.0 and std_luma < 45.0:
                dark_streak += 1
            else:
                if dark_streak >= 3:
                    # Encontramos el corte exacto donde empezaron los créditos
                    end_sec = t + 1.0
                    break
                dark_streak = 0
                last_bright_sec = t
        t -= 1.5

    # 2. Buscar inicio real (primeros 15 segundos por si hay negro/logo inicial)
    start_sec = 0.0
    t = 0.0
    while t <= min(20.0, dur * 0.1):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(t * fps))
        ret, frame = cap.read()
        if ret:
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            if float(np.mean(gray)) > 22.0:
                start_sec = t
                break
        t += 1.0

    cap.release()
    if end_sec <= start_sec + 60.0:
        end_sec = dur
    return start_sec, end_sec, dur

def refine_point_match(ref_hist, target_filepath, approx_sec, search_window=35.0):
    """Ajusta un segundo aproximado buscando el fotograma más parecido en +-search_window."""
    cap = cv2.VideoCapture(target_filepath)
    if not cap.isOpened():
        return approx_sec
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    tot_f = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    if tot_f <= 0:
        cap.release()
        return approx_sec

    start_f = max(0, int((approx_sec - search_window) * fps))
    end_f = min(tot_f - 1, int((approx_sec + search_window) * fps))
    step = max(1, int(fps / 2))

    best_score = -1.0
    best_f = int(approx_sec * fps)
    for f_idx in range(start_f, end_f + 1, step):
        cap.set(cv2.CAP_PROP_POS_FRAMES, f_idx)
        ret, frame = cap.read()
        if ret:
            score = cv2.compareHist(ref_hist, _frame_hist(frame), cv2.HISTCMP_CORREL)
            if score > best_score:
                best_score = score
                best_f = f_idx
    cap.release()
    return best_f / fps
