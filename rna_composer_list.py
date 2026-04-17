import pandas as pd
import os


def _detectar_columna(df, candidatos):
    """Busca la primera columna que coincida (case-insensitive, con o sin guion bajo)."""
    cols_lower = {c.lower().replace("_", ""): c for c in df.columns}
    for cand in candidatos:
        key = cand.lower().replace("_", "")
        if key in cols_lower:
            return cols_lower[key]
    return None


def generar_lista_rna_composer(csv_entrada, txt_salida):
    """
    Lee csv_entrada y genera txt_salida con el formato batch de RNA Composer.
    Devuelve (total_secuencias, ruta_salida).
    """
    df = pd.read_csv(csv_entrada)

    # Detectar columnas con nombres flexibles
    col_id   = _detectar_columna(df, ["idaptamero", "id", "aptamero"])
    col_seq  = _detectar_columna(df, ["secuencia", "sequence", "seq"])
    col_est  = _detectar_columna(df, ["estructura_secundaria", "estructurasecundaria",
                                       "estructura", "structure"])

    if not col_id:
        raise ValueError("No se encontro columna de ID (idaptamero).")
    if not col_seq:
        raise ValueError("No se encontro columna de secuencia.")
    if not col_est:
        raise ValueError("No se encontro columna de estructura secundaria.")

    total = len(df)

    with open(txt_salida, "w", encoding="utf-8") as f:
        for i, row in df.iterrows():
            f.write(f">{row[col_id]}\n")
            f.write(f"{row[col_seq]}\n")
            f.write(f"{row[col_est]}\n")

            es_ultimo = (i + 1) == total
            cada_diez = (i + 1) % 10 == 0

            if cada_diez and not es_ultimo:
                # Separador de bloque cada 10 secuencias
                f.write("\n" * 10)
            else:
                f.write("\n")

    return total, txt_salida
