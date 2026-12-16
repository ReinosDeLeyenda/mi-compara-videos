import os
import re
import json
import subprocess

os.environ["OPENCV_FFMPEG_LOGLEVEL"] = "-8"
os.environ["OPENCV_LOG_LEVEL"] = "SILENT"

import cv2
try:
    cv2.setLogLevel(0)
except Exception:
    pass
import numpy as np
from PIL import Image

# Activar OpenCL (aceleración GPU universal sin CUDA) si está disponible
if hasattr(cv2, "ocl") and cv2.ocl.haveOpenCL():
    cv2.ocl.setUseOpenCL(True)

def open_hw_capture(filepath):
    """Abre VideoCapture usando aceleración de hardware (D3D11/VAAPI/VideoToolbox) si existe."""
    if hasattr(cv2, "CAP_PROP_HW_ACCELERATION") and hasattr(cv2, "VIDEO_ACCELERATION_ANY"):
        try:
            cap = cv2.VideoCapture(filepath, cv2.CAP_FFMPEG, [
                cv2.CAP_PROP_HW_ACCELERATION, cv2.VIDEO_ACCELERATION_ANY
            ])
            if cap.isOpened():
                return cap
        except Exception:
            pass
    return cv2.VideoCapture(filepath)

VIDEO_EXTENSIONS = {'.mp4', '.mkv', '.avi', '.mov', '.wmv', '.flv', '.webm', '.m4v', '.ts'}

def extract_match_key(filename):
    base = os.path.splitext(filename)[0]
    patterns = [
        r'(?:^|[\s._\-\[\(])(?:s|t|temp|temporada|season)[\s._\-]*(\d{1,2})[\s._\-]*(?:e|ep|episodio|episode|c|cap|capitulo)[\s._\-]*(\d{1,3})(?:$|[\s._\-\]\)])',
        r'(?:^|[\s._\-\[\(])(\d{1,2})\s*[xX×]\s*(\d{1,3})(?:$|[\s._\-\]\)])'
    ]
    for pat in patterns:
        match = re.search(pat, base, re.IGNORECASE)
        if match:
            return f"S{int(match.group(1)):02d}E{int(match.group(2)):02d}"
    return base.strip().lower()

def format_timestamp(seconds):
    mins, secs = divmod(max(0.0, seconds), 60)
    return f"{int(mins):02d}:{secs:05.2f}"

def crop_black_bars(gray):
    """Recorta bandas negras (letterbox/pillarbox) para medir solo la imagen activa."""
    mask = gray > 16
    coords = np.argwhere(mask)
    if coords.size == 0:
        return gray
    y0, x0 = coords.min(axis=0)
    y1, x1 = coords.max(axis=0) + 1
    # Asegurar que el recorte tenga un tamaño razonable
    if (y1 - y0) > gray.shape[0] * 0.4 and (x1 - x0) > gray.shape[1] * 0.4:
        return gray[y0:y1, x0:x1]
    return gray

def analyze_frame_quality(frame_bgr):
    # Usar UMat para ejecutar conversión de color, resize y filtros en GPU (OpenCL)
    u_bgr = cv2.UMat(frame_bgr)
    u_gray = cv2.cvtColor(u_bgr, cv2.COLOR_BGR2GRAY)
    gray_orig = u_gray.get()

    gray_active = crop_black_bars(gray_orig)
    h, w = gray_active.shape
    pixels = float(w * h)

    target_h = 720
    scale = target_h / float(max(1, h))
    target_w = max(1, int(w * scale))
    interp = cv2.INTER_CUBIC if scale > 1.0 else cv2.INTER_AREA

    u_active = cv2.UMat(gray_active)
    u_norm = cv2.resize(u_active, (target_w, target_h), interpolation=interp)

    # 1. Nitidez en GPU (Laplaciano)
    u_lap = cv2.Laplacian(u_norm, cv2.CV_32F)
    lap = u_lap.get()
    sharpness = float(np.var(lap))

    # 2. Ruido / Grano en GPU (filter2D)
    kernel = np.array([[1, -2, 1], [-2, 4, -2], [1, -2, 1]], dtype=np.float32)
    u_sigma = cv2.filter2D(u_active, cv2.CV_32F, kernel)
    sigma = u_sigma.get()
    noise = float(np.mean(np.abs(sigma)) * np.sqrt(0.5 * np.pi) / 6.0)

    # 3. Bloques de compresión 8x8
    native_f = gray_active.astype(np.float32)
    diff_x = np.abs(native_f[:, 1:] - native_f[:, :-1])
    if diff_x.shape[1] >= 16:
        b_edges = np.mean(diff_x[:, 7::8])
        non_edges = np.mean(diff_x)
        blockiness = float(b_edges / (non_edges + 1e-5))
    else:
        blockiness = 1.0

    return sharpness, noise, blockiness, pixels

def summarize_quality(metrics_list, bitrate_kbps=0):
    if not metrics_list:
        return {"score": 0, "text": "Sin datos visuales", "is_best": False}

    avg_sharp = sum(m[0] for m in metrics_list) / len(metrics_list)
    avg_noise = sum(m[1] for m in metrics_list) / len(metrics_list)
    avg_block = sum(m[2] for m in metrics_list) / len(metrics_list)
    pixels = metrics_list[0][3]

    if avg_block > 1.18:
        block_lbl = "Alto (macroblocking)"
        verdict = "⚠️ Compresión agresiva"
    elif avg_block > 1.08:
        block_lbl = "Medio"
        verdict = "👌 Calidad aceptable"
    else:
        block_lbl = "Bajo"
        if avg_sharp < 70 and avg_noise < 2.5:
            verdict = "💧 Imagen suavizada / posible reescalado"
        elif avg_noise > 9.5:
            verdict = "🎞️ Grano intenso o ruido elevado"
        elif avg_sharp >= 160:
            verdict = "✨ Alta nitidez y buen detalle"
        else:
            verdict = "👌 Calidad equilibrada"

    # Puntuación realista:
    # 1. Descontar ruido y artefactos de bloque de la nitidez aparente
    clean_sharp = max(10.0, avg_sharp - (avg_noise * 18.0))
    block_penalty = max(1.0, 1.0 + max(0.0, avg_block - 1.04) * 18.0)

    # 2. Factor de resolución real (en megapíxeles, ej: 1080p = 2.07 MP, 360p = 0.18 MP)
    megapixels = max(0.1, pixels / 1_000_000.0)
    res_factor = megapixels ** 0.85

    # 3. Factor de bitrate (evita premiar archivos excesivamente comprimidos)
    br_factor = (max(200.0, float(bitrate_kbps)) / 1000.0) ** 0.45 if bitrate_kbps > 0 else 1.0

    score = (clean_sharp / block_penalty) * res_factor * br_factor

    text = f"🔬 Nitidez: {avg_sharp:.0f} | Grano/Ruido: {avg_noise:.1f} | Bloques: {block_lbl}  →  {verdict}"
    return {"score": score, "text": text, "is_best": False}

def get_media_metadata(filepath):
    info = {
        "size_mb": round(os.path.getsize(filepath) / (1024 * 1024), 2),
        "duration": "N/A",
        "bitrate": "N/A",
        "video": "Sin pista de vídeo",
        "audios": []
    }
    cmd = ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", "-show_streams", filepath]
    try:
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=True)
        data = json.loads(res.stdout)
        fmt = data.get("format", {})
        if "duration" in fmt:
            mins, secs = divmod(float(fmt["duration"]), 60)
            info["duration"] = f"{int(mins):02d}:{int(secs):02d}"
        if "bit_rate" in fmt:
            info["bitrate"] = f"{int(fmt['bit_rate']) // 1000} kbps"

        audio_idx = 1
        for stream in data.get("streams", []):
            ctype = stream.get("codec_type")
            cname = stream.get("codec_name", "desc.").upper()
            if ctype == "video" and info["video"] == "Sin pista de vídeo":
                w, h = stream.get("width", "?"), stream.get("height", "?")
                try:
                    num, den = map(int, stream.get("r_frame_rate", "0/1").split('/'))
                    fps = round(num / den, 2) if den else 0
                except Exception:
                    fps = "?"
                info["video"] = f"{cname} | {w}x{h} @ {fps}fps ({stream.get('pix_fmt', '')})"
            elif ctype == "audio":
                ch = stream.get("channels", "?")
                sr = stream.get("sample_rate", "?")
                lang = stream.get("tags", {}).get("language", "und")
                abr = stream.get("bit_rate")
                abr_str = f" {int(abr)//1000}kbps" if abr else ""
                info["audios"].append(f"Audio #{audio_idx} [{lang}]: {cname} ({ch}ch, {sr}Hz{abr_str})")
                audio_idx += 1
    except FileNotFoundError:
        info["video"] = "ERROR: ffprobe no encontrado en el sistema."
    except Exception as e:
        info["video"] = f"Error leyendo metadatos: {e}"
    return info

def compute_hist(frame_bgr):
    small = cv2.resize(frame_bgr, (160, 90))
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    hist = cv2.calcHist([hsv], [0, 1], None, [32, 32], [0, 180, 0, 256])
    cv2.normalize(hist, hist, 0, 1, cv2.NORM_MINMAX)
    return hist

def frame_to_pil(frame_bgr, max_size=(480, 270)):
    frame_rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
    img = Image.fromarray(frame_rgb)
    img.thumbnail(max_size, Image.Resampling.LANCZOS)
    return img

def get_sample_points(num_points):
    num_points = max(4, min(400, int(num_points)))
    if num_points == 4:
        return [0.01, 0.25, 0.50, 0.75], ["Inicio", "25%", "50%", "75%"]
    pcts = [0.01 + (0.94 * i / (num_points - 1)) for i in range(num_points)]
    lbls = ["Inicio" if i == 0 else f"{int(round(p * 100))}%" for i, p in enumerate(pcts)]
    return pcts, lbls

from content_sync import find_active_bounds_from_cap

def extract_raw_thumbnails(filepath, num_points=4, bitrate_kbps=0):
    thumbnails, q_metrics = [], []
    cap = open_hw_capture(filepath)
    if not cap.isOpened():
        return thumbnails, summarize_quality(q_metrics, bitrate_kbps=bitrate_kbps), (0.0, 0.0, 0.0)

    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    if total_frames <= 0:
        cap.release()
        return thumbnails, summarize_quality(q_metrics, bitrate_kbps=bitrate_kbps), (0.0, 0.0, 0.0)

    start_sec, end_sec, total_dur = find_active_bounds_from_cap(cap, fps, total_frames)
    active_span = max(10.0, end_sec - start_sec)

    pcts, lbls = get_sample_points(num_points)
    total_pts = len(pcts)
    display_indices = {0, total_pts // 3, (2 * total_pts) // 3, total_pts - 1} if total_pts > 4 else {0, 1, 2, 3}

    for idx, (pct, lbl) in enumerate(zip(pcts, lbls)):
        target_sec = start_sec + (active_span * pct)
        target_frame = max(0, min(total_frames - 1, int(target_sec * fps)))
        cap.set(cv2.CAP_PROP_POS_FRAMES, target_frame)
        ret, frame = cap.read()
        # Si el paquete H.264 está dañado en ese punto, intentar recuperar en los siguientes frames
        if not ret:
            fallback_f = min(total_frames - 1, target_frame + int(fps * 2))
            cap.set(cv2.CAP_PROP_POS_FRAMES, fallback_f)
            ret, frame = cap.read()
        if ret and frame is not None:
            q_metrics.append(analyze_frame_quality(frame))
            if idx in display_indices and len(thumbnails) < 4:
                has_credits = (total_dur - end_sec) > 15.0
                lbl_final = f"{lbl} [Sin créd.]" if (idx == total_pts - 1 and has_credits) else lbl
                thumbnails.append({
                    "label": lbl_final,
                    "pct": pct,
                    "pil_img": frame_to_pil(frame, max_size=(480, 270)),
                    "hist": compute_hist(frame),
                    "frame_idx": target_frame,
                    "timestamp_sec": target_frame / fps
                })
    cap.release()
    return thumbnails, summarize_quality(q_metrics, bitrate_kbps=bitrate_kbps), (start_sec, end_sec, total_dur)









