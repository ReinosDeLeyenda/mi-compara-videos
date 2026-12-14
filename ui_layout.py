import tkinter as tk
from tkinter import ttk
from urls_dialog import show_urls_dialog
from session_storage import export_comparison_session, import_comparison_session

def build_main_ui(app):
    ctrl = ttk.Frame(app.root, padding=(10, 10, 10, 4))
    ctrl.pack(fill="x")

    # Botón Hamburguesa con menú desplegable
    menu_btn = ttk.Menubutton(ctrl, text="☰ Menú", direction="below")
    menu = tk.Menu(menu_btn, tearoff=0)
    menu.add_command(label="➕ Añadir Directorio", command=app.add_column)
    menu.add_command(label="🗑️ Borrar Directorios", command=app.clear_directories)
    menu.add_separator()
    menu.add_command(label="🌐 Listas URL (Episodios)", command=lambda: show_urls_dialog(app))
    menu.add_separator()
    menu.add_command(label="💾 Guardar Comparativa", command=lambda: export_comparison_session(app))
    menu.add_command(label="📂 Cargar Comparativa", command=lambda: import_comparison_session(app))
    menu_btn["menu"] = menu
    menu_btn.pack(side="left", padx=(2, 6))

    app.btn_compare = ttk.Button(ctrl, text="🔍 Comparar", command=app.start_comparison)
    app.btn_compare.pack(side="left", padx=(0, 8))

    # Checkbox para mostrar/ocultar filas ya emparejadas
    app.show_matched_var = tk.BooleanVar(value=True)
    ttk.Checkbutton(
        ctrl, text="👁️ Mostrar emparejados",
        variable=app.show_matched_var,
        command=app.redraw_all_rows
    ).pack(side="left", padx=(0, 10))

    ttk.Label(ctrl, text="Emparejar:").pack(side="left", padx=(4, 2))
    app.match_mode_var = tk.StringVar(value="Visual (Contenido)")
    match_cb = ttk.Combobox(
        ctrl, textvariable=app.match_mode_var,
        values=["Visual (Contenido)", "Lista Web (URLs)", "Título (Difuso)", "Nombre (S01E01 / 1x01)"],
        state="readonly", width=20
    )
    match_cb.pack(side="left")
    match_cb.bind("<<ComboboxSelected>>", app._on_match_mode_changed)

    ttk.Label(ctrl, text="Offset Ep:").pack(side="left", padx=(6, 2))
    app.ep_offset_var = tk.StringVar(value="0")
    off_sb = ttk.Spinbox(ctrl, from_=-100, to=100, increment=1, textvariable=app.ep_offset_var, width=4)
    off_sb.pack(side="left")
    off_sb.bind("<Return>", app._on_match_mode_changed)
    off_sb.bind("<FocusOut>", app._on_match_mode_changed)

    ttk.Label(ctrl, text="Puntos:").pack(side="left", padx=(6, 2))
    app.num_points_var = tk.StringVar(value="4")
    pts_sb = ttk.Spinbox(ctrl, from_=4, to=400, increment=4, textvariable=app.num_points_var, width=5, command=app.save_config)
    pts_sb.pack(side="left")
    pts_sb.bind("<FocusOut>", lambda e: app.save_config())

    ttk.Label(ctrl, text="Rango:").pack(side="left", padx=(6, 2))
    app.scan_range_var = tk.StringVar(value="±5s")
    ttk.Combobox(ctrl, textvariable=app.scan_range_var, values=["±5s", "±15s", "±30s", "±60s", "±90s"], state="readonly", width=5).pack(side="left")

    ttk.Label(ctrl, text="Hilos:").pack(side="left", padx=(6, 2))
    app.threads_var = tk.StringVar(value="Auto")
    th_cb = ttk.Combobox(ctrl, textvariable=app.threads_var, values=["Auto", "1", "2", "4", "6", "8", "12", "16"], state="readonly", width=5)
    th_cb.pack(side="left")
    th_cb.bind("<<ComboboxSelected>>", lambda e: app.save_config())

    app.status_var = tk.StringVar(value="Listo.")
    ttk.Label(ctrl, textvariable=app.status_var, foreground="gray").pack(side="left", padx=10)

    app.progress_frame = ttk.Frame(app.root, padding=(15, 2, 15, 6))
    app.progress_var = tk.DoubleVar(value=0.0)
    ttk.Progressbar(app.progress_frame, variable=app.progress_var, maximum=100.0).pack(side="left", fill="x", expand=True, padx=(0, 10))
    app.progress_pct_var = tk.StringVar(value="0%")
    ttk.Label(app.progress_frame, textvariable=app.progress_pct_var, width=6, font=("Segoe UI", 9, "bold")).pack(side="right")

    app.dirs_container = ttk.Frame(app.root, padding=(10, 4, 10, 6))
    app.dirs_container.pack(fill="x")

    app.summary_frame = ttk.LabelFrame(app.root, text="🏆 Resumen de Calidad Visual (Victorias por Directorio)", padding=(10, 4))
    app.summary_var = tk.StringVar(value="")
    ttk.Label(app.summary_frame, textvariable=app.summary_var, font=("Segoe UI", 9, "bold"), foreground="#0052cc").pack(anchor="w")

    wrapper = ttk.Frame(app.root)
    wrapper.pack(fill="both", expand=True, padx=10, pady=5)

    app.canvas = tk.Canvas(wrapper, bg="#f4f4f4")
    v_scroll = ttk.Scrollbar(wrapper, orient="vertical", command=app.canvas.yview)
    h_scroll = ttk.Scrollbar(wrapper, orient="horizontal", command=app.canvas.xview)

    app.scrollable_frame = ttk.Frame(app.canvas)
    app.canvas_window = app.canvas.create_window((0, 0), window=app.scrollable_frame, anchor="nw")
    app.scrollable_frame.bind("<Configure>", lambda e: app.canvas.configure(scrollregion=app.canvas.bbox("all")))
    app.canvas.bind("<Configure>", lambda e: app.canvas.itemconfig(app.canvas_window, width=max(e.width, len(app.columns) * 380)))
    app.canvas.configure(yscrollcommand=v_scroll.set, xscrollcommand=h_scroll.set)

    v_scroll.pack(side="right", fill="y")
    h_scroll.pack(side="bottom", fill="x")
    app.canvas.pack(side="left", fill="both", expand=True)
    app.canvas.bind_all("<MouseWheel>", lambda e: app.canvas.yview_scroll(int(-1 * (e.delta / 120)), "units"))

