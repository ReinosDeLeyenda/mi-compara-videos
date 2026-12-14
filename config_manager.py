import os
import json

CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.conf")

def save_app_config(columns, num_points=4, episode_urls=None, thread_setting="Auto"):
    try:
        existing_urls = load_episode_urls() if episode_urls is None else episode_urls
        paths = [c.path_var.get().strip() for c in columns]
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump({
                "directories": paths,
                "num_points": int(num_points),
                "episode_urls": existing_urls,
                "threads": str(thread_setting)
            }, f, indent=4, ensure_ascii=False)
    except Exception:
        pass

def load_app_config():
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                return (
                    data.get("directories", []),
                    max(4, min(400, int(data.get("num_points", 4)))),
                    data.get("episode_urls", []),
                    str(data.get("threads", "Auto"))
                )
        except Exception:
            pass
    return [], 4, [], "Auto"

def load_episode_urls():
    _, _, urls, _ = load_app_config()
    return urls

def build_quality_summary_text(columns, processed_rows):
    num_cols = len(columns)
    wins = {i: 0 for i in range(num_cols)}
    compared = 0

    for row in processed_rows:
        valid = [c for c in row["cols"].values() if c is not None]
        if len(valid) > 1:
            compared += 1
            for col_idx, data in row["cols"].items():
                if data and data.get("quality", {}).get("is_best"):
                    wins[col_idx] = wins.get(col_idx, 0) + 1

    if compared == 0:
        return ""

    max_wins = max(wins.values()) if wins else 0
    parts = []
    for idx in range(num_cols):
        w_count = wins.get(idx, 0)
        pct = int(round((w_count / compared) * 100))
        crown = "🥇 " if (w_count == max_wins and max_wins > 0) else ""
        folder = os.path.basename(columns[idx].path_var.get().strip()) or f"Directorio {idx + 1}"
        parts.append(f"{crown}Dir {idx + 1} ({folder}): {w_count}/{compared} ({pct}%)")

    return "    |    ".join(parts)
