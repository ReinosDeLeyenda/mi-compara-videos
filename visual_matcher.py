import os
import re
import unicodedata
from collections import Counter
from difflib import SequenceMatcher
import cv2
import numpy as np
from media_analyzer import VIDEO_EXTENSIONS, extract_match_key, open_hw_capture
from episode_list_scraper import fetch_episode_entries, match_title_to_web_entry

try:
    from deep_translator import GoogleTranslator
    HAS_TRANSLATOR = True
except ImportError:
    HAS_TRANSLATOR = False

NOISE_WORDS = {
    "1080p", "720p", "480p", "360p", "2160p", "4k", "hd", "sd", "full", "episode",
    "episodes", "episodio", "capitulo", "cap", "temporada", "season", "spanish", "espanol",
    "castellano", "latino", "english", "ingles", "dual", "sub", "subs", "vose",
    "x264", "x265", "h264", "h265", "hevc", "aac", "ac3", "mp3", "web", "webrip",
    "bluray", "bdrip", "dvdrip", "hdtv", "remastered", "uncut", "avi", "mkv", "mp4",
    "parte", "part", "pt", "the", "of", "el", "la", "los", "las", "de", "del"
}

_translation_cache = {}

def translate_to_english(text):
    if not text or not HAS_TRANSLATOR:
        return text
    if text in _translation_cache:
        return _translation_cache[text]
    try:
        translated = GoogleTranslator(source='auto', target='en').translate(text)
        clean_trans = re.sub(r'[^a-z0-9\s]', '', translated.lower()).strip()
        _translation_cache[text] = clean_trans
        return clean_trans
    except Exception:
        _translation_cache[text] = text
        return text

def extract_raw_tokens(filename):
    base = os.path.splitext(filename)[0]
    base = unicodedata.normalize("NFKD", base).encode("ascii", "ignore").decode("ascii").lower()
    base = re.sub(r'\[[^\]]*\]|\([^\)]*\)', ' ', base)
    base = re.sub(r'(?:^|[\s._\-])(?:s|t|temp|temporada|season)?\s*\d{1,2}\s*(?:e|ep|c|cap|x|×)\s*\d{1,3}(?:$|[\s._\-])', ' ', base)
    base = re.sub(r'^\s*\d{1,3}\s*[\-._|]+\s*', ' ', base)
    return [t for t in re.split(r'[^a-z0-9]+', base) if len(t) > 1 and t not in NOISE_WORDS]

def get_folder_clean_titles(filenames):
    all_tokens = {f: extract_raw_tokens(f) for f in filenames}
    if len(filenames) >= 3:
        word_counts = Counter()
        for tokens in all_tokens.values():
            word_counts.update(set(tokens))
        common_words = {w for w, c in word_counts.items() if c / len(filenames) > 0.6}
    else:
        common_words = set()

    result = {}
    for f, tokens in all_tokens.items():
        filtered = [t for t in tokens if t not in common_words]
        result[f] = " ".join(filtered if filtered else tokens)
    return result

def title_similarity(t1, t2):
    if not t1 or not t2:
        return 0.0
    if t1 == t2:
        return 1.0
    seq_ratio = SequenceMatcher(None, t1, t2).ratio()
    w1, w2 = set(t1.split()), set(t2.split())
    jaccard = len(w1 & w2) / max(1, len(w1 | w2))
    return max(seq_ratio, (seq_ratio * 0.4) + (jaccard * 0.6))

def get_video_fingerprint(filepath):
    cap = open_hw_capture(filepath)
    if not cap.isOpened():
        return []
    tot_f = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    if tot_f <= 0:
        cap.release()
        return []
    hists = []
    for i in range(5):
        pct = 0.18 + (0.64 * i / 4.0)
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(tot_f * pct))
        ret, frame = cap.read()
        if ret:
            small = cv2.resize(frame, (64, 36))
            hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
            h = cv2.calcHist([hsv], [0, 1], None, [16, 16], [0, 180, 0, 256])
            cv2.normalize(h, h, 0, 1, cv2.NORM_MINMAX)
            hists.append(h)
    cap.release()
    return hists

def fingerprint_similarity(fp1, fp2):
    if not fp1 or not fp2:
        return -1.0
    n = min(len(fp1), len(fp2))
    return float(np.mean([cv2.compareHist(fp1[i], fp2[i], cv2.HISTCMP_CORREL) for i in range(n)]))

def shift_episode_key(key, offset):
    if offset == 0:
        return key
    m = re.match(r'^S(\d{2})E(\d{2,3})$', key)
    if m:
        s, e = int(m.group(1)), int(m.group(2)) + offset
        if e > 0:
            return f"S{s:02d}E{e:02d}"
    return key

def build_matched_groups(paths, mode="nombre", progress_cb=None, episode_urls=None, fp_cache=None, col_offsets=None, max_workers=8):
    fp_cache = fp_cache if fp_cache is not None else {}
    col_offsets = col_offsets or [0] * len(paths)

    if mode == "nombre":
        file_map = {}
        for col_idx, folder in enumerate(paths):
            if not os.path.isdir(folder):
                continue
            for fname in sorted(os.listdir(folder)):
                if os.path.splitext(fname)[1].lower() in VIDEO_EXTENSIONS:
                    raw_key = extract_match_key(fname)
                    off = col_offsets[col_idx] if col_idx < len(col_offsets) else 0
                    key = shift_episode_key(raw_key, off)
                    file_map.setdefault(key, {}).setdefault(col_idx, []).append(os.path.join(folder, fname))
        return [(k, file_map[k]) for k in sorted(file_map.keys())]

    col_files = {i: [] for i in range(len(paths))}
    all_items = []
    for col_idx, folder in enumerate(paths):
        if not os.path.isdir(folder):
            continue
        v_names = [f for f in sorted(os.listdir(folder)) if os.path.splitext(f)[1].lower() in VIDEO_EXTENSIONS]
        clean_map = get_folder_clean_titles(v_names)
        for idx_f, fname in enumerate(v_names):
            item = {
                "id": (col_idx, idx_f), "col": col_idx, "idx": idx_f,
                "path": os.path.join(folder, fname), "name": fname,
                "clean_title": clean_map[fname], "en_title": clean_map[fname],
                "fp": None, "web_idx": None
            }
            col_files[col_idx].append(item)
            all_items.append(item)

    if not all_items:
        return []

    web_entries = fetch_episode_entries(episode_urls or [], progress_cb) if mode == "web" else []
    if mode == "web":
        for item in all_items:
            w_idx, _ = match_title_to_web_entry(item["clean_title"], web_entries)
            item["web_idx"] = w_idx
    elif mode == "titulo":
        for idx, item in enumerate(all_items):
            if progress_cb and HAS_TRANSLATOR:
                progress_cb((idx / len(all_items)) * 30.0, f"Traduciendo [{idx+1}/{len(all_items)}]: {item['clean_title']}")
            item["en_title"] = translate_to_english(item["clean_title"])
    elif mode == "visual":
        for idx, item in enumerate(all_items):
            if progress_cb:
                progress_cb((idx / len(all_items)) * 45.0, f"Huella visual [{idx+1}/{len(all_items)}]: {item['name']}")
            if item["path"] not in fp_cache:
                fp_cache[item["path"]] = get_video_fingerprint(item["path"])
            item["fp"] = fp_cache[item["path"]]

    def compute_sim(a, b):
        if mode == "web":
            if a["web_idx"] is not None and a["web_idx"] == b["web_idx"]:
                return 1.0
            return title_similarity(a["clean_title"], b["clean_title"])
        elif mode == "titulo":
            return max(title_similarity(a["clean_title"], b["clean_title"]), title_similarity(a["en_title"], b["en_title"]))
        return fingerprint_similarity(a["fp"], b["fp"])

    # Emparejamiento Global Óptimo: evaluar todos los pares posibles y asignar primero los de mayor similitud
    threshold = 0.58 if mode in ("titulo", "web") else 0.45
    anchor_cols = [c for c in range(len(paths)) if col_files[c]]
    if not anchor_cols:
        return []

    base_col = anchor_cols[0]
    assigned_pairs = {}  # (base_idx, other_col) -> (cand_item, sim)

    for other_col in anchor_cols[1:]:
        candidates_scores = []
        for b_item in col_files[base_col]:
            for c_item in col_files[other_col]:
                s = compute_sim(b_item, c_item)
                if s >= threshold:
                    candidates_scores.append((s, b_item["idx"], c_item))

        # Ordenar de mayor similitud (1.0) a menor para evitar robos
        candidates_scores.sort(key=lambda x: x[0], reverse=True)
        used_b, used_c = set(), set()
        for s, b_idx, c_item in candidates_scores:
            if b_idx not in used_b and c_item["idx"] not in used_c:
                used_b.add(b_idx)
                used_c.add(c_item["idx"])
                assigned_pairs[(b_idx, other_col)] = (c_item, s)

    rows = []
    used_by_col = {c: set() for c in anchor_cols}

    # Construir filas siguiendo el orden limpio de la columna base
    for b_item in col_files[base_col]:
        used_by_col[base_col].add(b_item["idx"])
        group = {base_col: [b_item["path"]]}
        base_lbl = b_item["clean_title"].title() if (mode in ("titulo", "web") and b_item["clean_title"]) else extract_match_key(b_item["name"]).upper()
        label_parts = [base_lbl]

        for other_col in anchor_cols[1:]:
            match = assigned_pairs.get((b_item["idx"], other_col))
            if match:
                c_item, sim = match
                used_by_col[other_col].add(c_item["idx"])
                group[other_col] = [c_item["path"]]
                other_lbl = c_item["clean_title"].title() if (mode in ("titulo", "web") and c_item["clean_title"]) else extract_match_key(c_item["name"]).upper()
                if other_lbl not in label_parts:
                    label_parts.append(f"{other_lbl} ({int(sim*100)}%)")

        rows.append(("  ↔  ".join(label_parts), group))

    # Añadir al final los episodios que hayan quedado sin pareja en columnas secundarias
    for other_col in anchor_cols[1:]:
        for c_item in col_files[other_col]:
            if c_item["idx"] not in used_by_col[other_col]:
                lbl = c_item["clean_title"].title() if (mode in ("titulo", "web") and c_item["clean_title"]) else extract_match_key(c_item["name"]).upper()
                rows.append((lbl, {other_col: [c_item["path"]]}))

    return rows




