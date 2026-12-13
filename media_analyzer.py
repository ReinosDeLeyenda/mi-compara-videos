import os
import re
import json
import subprocess
import cv2
import numpy as np
from PIL import Image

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

def analyze_frame_quality(frame_bgr):
    gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape
    if w > 960:
        scale = 960.0 / w
        gray = cv2.resize(gray, (960, int(h * scale)), interpolation=cv2.INTER_AREA)

    gray_f = gray.astype(np.float32)

    # 1. Nitidez (Varianza del Laplaciano)
    lap = cv2.Laplacian(gray_f, cv2.CV_32F)
    sharpness = float(np.var(lap))

    # 2. Ruido / Grano (Immerkaer)
    kernel = np.array([[1, -2, 1], [-2, 4, -2], [1, -2, 1]], dtype=np.float32)
    sigma = cv2.filter2D(gray_f, -1, kernel)
    noise = float(np.mean(np.abs(sigma)) * np.sqrt(0.5 * np.pi) / 6.0)

    # 3. Bloques de compresión 8x8
    diff_x = np.abs(gray_f[:, 1:] - gray_f[:, :-1])
    if diff_x.shape[1] >= 16:
        b_edges = np.mean(diff_x[:, 7::8])
        non_edges = np.mean(diff_x)
        blockiness = float(b_edges / (non_edges + 1e-5))
    else:
        blockiness = 1.0

    return sharpness, noise, blockiness

def summarize_quality(metrics_list):
    if not metrics_list:
        return {"score": 0, "text": "Sin datos visuales", "is_best": False}

    avg_sharp = sum(m[0] for m in metrics_list) / len(metrics_list)
    avg_noise = sum(m[1] for m in metrics_list) / len(metrics_list)
    avg_block = sum(m[2] for m in metrics_list) / len(metrics_list)

    if avg_block > 1.18:
        block_lbl = "Alto (macroblocking)"
        verdict = "⚠️ Compresión agresiva"
    elif avg_block > 1.08:
        block_lbl = "Medio"
        verdict = "👌 Calidad aceptable"
    else:
        block_lbl = "Bajo"
        if avg_sharp < 90 and avg_noise < 2.5:
            verdict = "💧 Imagen suavizada / posible reescalado"
        elif avg_noise > 9.5:
            verdict = "🎞️ Grano intenso o ruido elevado"
        elif avg_sharp >= 220:
            verdict = "✨ Alta nitidez y buen detalle"
        else:
            verdict = "👌 Calidad equilibrada"

    net_sharp = max(1.0, avg_sharp - (avg_noise * 12.0))
    penalty = max(1.0, (avg_block - 1.0) * 10.0)
    score = net_sharp / penalty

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

def extract_raw_thumbnails(filepath, num_points=4):
    thumbnails, q_metrics = [], []
    cap = cv2.VideoCapture(filepath)
    if not cap.isOpened():
        return thumbnails, summarize_quality(q_metrics)

    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    if total_frames <= 0:
        cap.release()
        return thumbnails, summarize_quality(q_metrics)

    pcts, lbls = get_sample_points(num_points)
    total_pts = len(pcts)
    # Elegir exactamente 4 índices equidistantes para mostrar en la interfaz
    display_indices = {0, total_pts // 3, (2 * total_pts) // 3, total_pts - 1} if total_pts > 4 else {0, 1, 2, 3}

    for idx, (pct, lbl) in enumerate(zip(pcts, lbls)):
        target_frame = int(total_frames * pct)
        cap.set(cv2.CAP_PROP_POS_FRAMES, target_frame)
        ret, frame = cap.read()
        if ret:
            q_metrics.append(analyze_frame_quality(frame))
            if idx in display_indices and len(thumbnails) < 4:
                thumbnails.append({
                    "label": lbl,
                    "pct": pct,
                    "pil_img": frame_to_pil(frame, max_size=(480, 270)),
                    "hist": compute_hist(frame),
                    "frame_idx": target_frame,
                    "timestamp_sec": target_frame / fps
                })
    cap.release()
    return thumbnails, summarize_quality(q_metrics)


