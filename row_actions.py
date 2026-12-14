def move_cell_vertical(app, row_idx, col_idx, direction):
    """Intercambia el archivo de (row_idx, col_idx) con la fila superior (-1) o inferior (+1)."""
    target_row = row_idx + direction
    if target_row < 0 or target_row >= len(app.processed_rows):
        return

    c1 = app.processed_rows[row_idx]["cols"].get(col_idx)
    c2 = app.processed_rows[target_row]["cols"].get(col_idx)
    app.processed_rows[row_idx]["cols"][col_idx] = c2
    app.processed_rows[target_row]["cols"][col_idx] = c1

    for r_i in (row_idx, target_row):
        valid = [c for c in app.processed_rows[r_i]["cols"].values() if c and c["quality"]["score"] > 0]
        for c in valid:
            c["quality"]["is_best"] = False
        if len(valid) > 1:
            max(valid, key=lambda x: x["quality"]["score"])["quality"]["is_best"] = True

    app.redraw_all_rows()
