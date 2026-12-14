import tkinter as tk
from tkinter import ttk

def show_urls_dialog(app):
    dlg = tk.Toplevel(app.root)
    dlg.title("URLs de Listas de Capítulos (Castellano / Inglés / Latino)")
    dlg.geometry("680x360")

    ttk.Label(
        dlg,
        text="Pega una o varias URLs (una por línea) de Wikipedia, Wikis o guías de episodios:",
        padding=10
    ).pack(anchor="w")

    txt = tk.Text(dlg, height=11, width=75, font=("Segoe UI", 9))
    txt.pack(fill="both", expand=True, padx=10, pady=4)
    txt.insert("1.0", "\n".join(app.episode_urls))

    def save_and_close():
        raw_lines = txt.get("1.0", "end").splitlines()
        app.episode_urls = [u.strip() for u in raw_lines if u.strip()]
        app.save_config()
        dlg.destroy()
        app.status_var.set(f"{len(app.episode_urls)} URL(s) de listas guardadas.")

    ttk.Button(dlg, text="💾 Guardar URLs", command=save_and_close).pack(pady=10)
