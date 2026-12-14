import os
from concurrent.futures import ThreadPoolExecutor, as_completed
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
    "episodio", "capitulo", "cap", "temporada", "season", "spanish", "espanol",
    "castellano", "latino", "english", "ingles", "dual", "sub", "subs", "vose",
    "x264", "x265", "h264", "h265", "hevc", "aac", "ac3", "mp3", "web", "webrip",
    "bluray", "bdrip", "dvdrip", "hdtv", "remastered", "uncut", "avi", "mkv", "mp4",
    "parte", "part", "pt"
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
    seq_ratio = SequenceMatcher(None, t1, t2).ratio()
    w1, w2 = set(t1.split()), set(t2.split())
    jaccard = len(w1 & w2) / max(1, len(w1 | w2))
    return max(seq_ratio, (seq_ratio * 0.45) + (jaccard * 0.55))

def get_video_fingerprint(filepath):
    cap = open_hw_capture(filepath)
    if not cap.isOpened():
        return []
    tot_f = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    if tot_f <= 0:
        cap.release()
        return []
    hists = []
    for i in range(8):
        pct = 0.15 + (0.70 * i / 7.0)
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(tot_f * pct))
        ret, frame = cap.read()
        if ret:
            small = cv2.resize(frame, (96, 54))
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

import re

def shift_episode_key(key, offset):
    if offset == 0:
        return key
    m = re.match(r'^S(\d{2})E(\d{2,3})$', key)
    if m:
        s, e = int(m.group(1)), int(m.group(2)) + offset
        if e > 0:
            return f"S{s:02d}E{e:02d}"
    return key

def build_matched_groups(paths, mode="nombre", progress_cb=None, episode_urls=None, fp_cache=None, ep_offset=0):
    fp_cache = fp_cache if fp_cache is not None else {}

    if mode == "nombre":
        file_map = {}
        for col_idx, folder in enumerate(paths):
            if not os.path.isdir(folder):
                continue
            for fname in sorted(os.listdir(folder)):
                if os.path.splitext(fname)[1].lower() in VIDEO_EXTENSIONS:
                    raw_key = extract_match_key(fname)
                    # Aplicar el offset a partir de la segunda columna (col_idx > 0)
                    key = shift_episode_key(raw_key, ep_offset) if col_idx > 0 else raw_key
                    file_map.setdefault(key, {}).setdefault(col_idx, []).append(os.path.join(folder, fname))
        return [(k, file_map[k]) for k in sorted(file_map.keys())]

    col_files = {i: [] for i in range(len(paths))}
    all_items = []
    for col_idx, folder in enumerate(paths):
        if not os.path.isdir(folder):
            continue
        v_names = [f for f in sorted(os.listdir(folder)) if os.path.splitext(f)[1].lower() in VIDEO_EXTENSIONS]
        clean_map = get_folder_clean_titles(v_names)
        for fname in v_names:
            item = {
                "col": col_idx, "path": os.path.join(folder, fname),
                "name": fname, "clean_title": clean_map[fname],
                "en_title": clean_map[fname], "fp": None, "used": False, "web_idx": None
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
                progress_cb((idx / len(all_items)) * 30.0, f"Traduciendo título [{idx+1}/{len(all_items)}]: {item['clean_title']}")
            item["en_title"] = translate_to_english(item["clean_title"])
    elif mode == "visual":
        to_compute = [it for it in all_items if it["path"] not in fp_cache]
        for it in all_items:
            if it["path"] in fp_cache:
                it["fp"] = fp_cache[it["path"]]

        if to_compute:
            workers = min(8, os.cpu_count() or 4)
            done_fp = 0
            with ThreadPoolExecutor(max_workers=workers) as ex:
                fut_map = {ex.submit(get_video_fingerprint, it["path"]): it for it in to_compute}
                for fut in as_completed(fut_map):
                    it = fut_map[fut]
                    fp = fut.result()
                    fp_cache[it["path"]] = fp
                    it["fp"] = fp
                    done_fp += 1
                    if progress_cb:
                        progress_cb((done_fp / len(to_compute)) * 45.0, f"Huella visual paralela [{done_fp}/{len(to_compute)}]: {it['name']}")

    anchor_cols = [c for c in range(len(paths)) if col_files[c]]
    rows = []
    threshold = 0.48 if mode in ("titulo", "web") else 0.42

    for base_col in anchor_cols:
        for item in col_files[base_col]:
            if item["used"]:
                continue
            item["used"] = True
            group = {base_col: [item["path"]]}
            base_lbl = item["clean_title"].title() if (mode in ("titulo", "web") and item["clean_title"]) else extract_match_key(item["name"]).upper()
            label_parts = [base_lbl]

            for other_col in range(len(paths)):
                if other_col == base_col:
                    continue
                best_cand, best_sim = None, threshold
                for cand in col_files[other_col]:
                    if cand["used"]:
                        continue
                    if mode == "web":
                        if item["web_idx"] is not None and item["web_idx"] == cand["web_idx"]:
                            sim = 1.0
                        else:
                            sim = title_similarity(item["clean_title"], cand["clean_title"])
                    elif mode == "titulo":
                        sim_orig = title_similarity(item["clean_title"], cand["clean_title"])
                        sim_trans = title_similarity(item["en_title"], cand["en_title"])
                        sim = max(sim_orig, sim_trans)
                    else:
                        sim = fingerprint_similarity(item["fp"], cand["fp"])

                    if sim > best_sim:
                        best_sim, best_cand = sim, cand

                if best_cand:
                    best_cand["used"] = True
                    group[other_col] = [best_cand["path"]]
                    other_lbl = best_cand["clean_title"].title() if (mode in ("titulo", "web") and best_cand["clean_title"]) else extract_match_key(best_cand["name"]).upper()
                    if other_lbl not in label_parts:
                        label_parts.append(f"{other_lbl} ({int(best_sim*100)}%)")

            rows.append(("  ↔  ".join(label_parts), group))
    return rows




