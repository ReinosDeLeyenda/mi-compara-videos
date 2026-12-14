import re
import urllib.request
import unicodedata
from html.parser import HTMLParser
from difflib import SequenceMatcher

class _TableAndLineParser(HTMLParser):
    """Extrae filas de tablas HTML y elementos de lista como bloques de texto unificados."""
    def __init__(self):
        super().__init__()
        self.in_row = False
        self.in_cell = False
        self.current_row = []
        self.current_cell = []
        self.entries = []

    def handle_starttag(self, tag, attrs):
        if tag in ("tr", "li"):
            self.in_row = True
            self.current_row = []
        elif tag in ("td", "th") and self.in_row:
            self.in_cell = True
            self.current_cell = []

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.in_cell:
            self.in_cell = False
            txt = " ".join("".join(self.current_cell).split())
            if txt:
                self.current_row.append(txt)
        elif tag in ("tr", "li") and self.in_row:
            self.in_row = False
            if self.current_row:
                joined = " | ".join(self.current_row)
                if 6 <= len(joined) <= 450:
                    self.entries.append(joined)
            elif self.current_cell:
                txt = " ".join("".join(self.current_cell).split())
                if 6 <= len(txt) <= 450:
                    self.entries.append(txt)
            self.current_cell = []

    def handle_data(self, data):
        if self.in_cell or self.in_row:
            self.current_cell.append(data)

def _clean_for_match(text):
    t = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r'[^a-z0-9\s]', ' ', t)

def fetch_episode_entries(urls, progress_cb=None):
    """Descarga una lista de URLs y devuelve líneas/filas limpias de episodios."""
    all_entries = []
    valid_urls = [u.strip() for u in urls if u.strip().startswith("http")]
    for idx, url in enumerate(valid_urls):
        if progress_cb:
            progress_cb((idx / max(1, len(valid_urls))) * 25.0, f"Descargando lista [{idx+1}/{len(valid_urls)}]...")
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=12) as resp:
                html = resp.read().decode("utf-8", errors="ignore")
            parser = _TableAndLineParser()
            parser.feed(html)
            for raw_line in parser.entries:
                all_entries.append({
                    "raw": raw_line,
                    "clean": _clean_for_match(raw_line)
                })
        except Exception as e:
            print(f"Error leyendo URL {url}: {e}")
    return all_entries

def match_title_to_web_entry(clean_title, web_entries):
    """Busca la fila de la guía web que mejor contiene el título del archivo."""
    if not clean_title or not web_entries:
        return None, 0.0
    title_words = set(clean_title.split())
    if not title_words:
        return None, 0.0

    best_idx = None
    best_score = 0.0
    for idx, entry in enumerate(web_entries):
        entry_clean = entry["clean"]
        if clean_title in entry_clean:
            score = 0.95
        else:
            entry_words = set(entry_clean.split())
            overlap = len(title_words & entry_words) / len(title_words)
            seq = SequenceMatcher(None, clean_title, entry_clean).ratio()
            score = (overlap * 0.75) + (seq * 0.25)

        if score > best_score and score >= 0.55:
            best_score = score
            best_idx = idx

    return best_idx, best_score
