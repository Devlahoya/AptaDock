import csv


def filtrar_top_aptameros_por_dg(csv_entrada, csv_salida, fasta_salida, top_n):
    aptameros = []

    with open(csv_entrada, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        fieldnames_orig = reader.fieldnames or []

        # Detecta dinamicamente la columna deltaG (puede llamarse "deltaG" o "deltaG_T25", etc.)
        dg_col = next(
            (c for c in fieldnames_orig if c.lower().startswith("deltag")), None
        )
        est_col = next(
            (c for c in fieldnames_orig
             if c.lower().startswith("estructura")), None
        )

        if dg_col is None:
            raise ValueError("No se encontro columna de deltaG en el CSV.")

        for row in reader:
            try:
                dg = float(row[dg_col])
                row["_dg_sort"] = dg
                aptameros.append(row)
            except (ValueError, TypeError):
                continue

    if not aptameros:
        raise ValueError("No se encontraron datos validos con deltaG en el CSV.")

    # Ordenar de mas negativo a mas positivo
    aptameros_ordenados = sorted(aptameros, key=lambda x: x["_dg_sort"])
    top_aptameros = aptameros_ordenados[:top_n]

    # Guardar CSV filtrado con nombres de columna normalizados
    fieldnames_out = ["idaptamero", "secuencia", "estructura_secundaria",
                      "deltaG", "carga", "purinas_ratio", "pirimidinas_ratio"]

    with open(csv_salida, 'w', newline='', encoding='utf-8') as f_out:
        writer = csv.DictWriter(f_out, fieldnames=fieldnames_out, extrasaction="ignore")
        writer.writeheader()
        for apt in top_aptameros:
            writer.writerow({
                "idaptamero":        apt.get("idaptamero", ""),
                "secuencia":         apt.get("secuencia", ""),
                "estructura_secundaria": apt.get(est_col, "") if est_col else "",
                "deltaG":            apt["_dg_sort"],
                "carga":             apt.get("carga", ""),
                "purinas_ratio":     apt.get("purinas_ratio", ""),
                "pirimidinas_ratio": apt.get("pirimidinas_ratio", ""),
            })

    # Guardar FASTA filtrado
    with open(fasta_salida, 'w', encoding='utf-8') as f_fasta:
        for apt in top_aptameros:
            f_fasta.write(f">{apt['idaptamero']}\n{apt['secuencia']}\n")

    dg_min = top_aptameros[0]["_dg_sort"]
    dg_max = top_aptameros[-1]["_dg_sort"]
    return len(top_aptameros), dg_min, dg_max
