import pandas as pd
import re
import glob
import os


# ── Calculo del G-Score ───────────────────────────────────────────────────────
def calcular_g_score(secuencia):
    if not isinstance(secuencia, str):
        return 0

    secuencia = secuencia.upper()

    # Patron: 4 islas de G (min 2 Gs) separadas por loops de 1-7 nts
    patron = re.compile(r'(G{2,})(.{1,7})(G{2,})(.{1,7})(G{2,})(.{1,7})(G{2,})')

    mejor_score = 0
    for match in patron.finditer(secuencia):
        grupos_g = [match.group(1), match.group(3), match.group(5), match.group(7)]
        loops    = [match.group(2), match.group(4), match.group(6)]

        num_tetradas = min(len(g) for g in grupos_g)
        largo_loops  = sum(len(loop) for loop in loops)

        score_actual = (num_tetradas * 10) + (21 - largo_loops)
        if score_actual > mejor_score:
            mejor_score = score_actual

    return mejor_score


# ── Busca el CSV de entrada (aptameros_filtradosN.csv mas reciente) ───────────
def encontrar_csv_filtrado(data_dir):
    patron = os.path.join(data_dir, "aptameros_filtrados*.csv")
    archivos = glob.glob(patron)
    if not archivos:
        return None
    # Devuelve el mas reciente por fecha de modificacion
    return max(archivos, key=os.path.getmtime)


# ── Procesamiento principal ───────────────────────────────────────────────────
def calcular_gscore_csv(csv_entrada, csv_salida, progress_callback=None):
    """
    Lee csv_entrada, calcula G-Score para cada secuencia y guarda csv_salida.
    progress_callback(actual, total) se llama periodicamente.
    Devuelve (total_filas, con_g4, sin_g4).
    """
    df = pd.read_csv(csv_entrada)

    if "secuencia" not in df.columns:
        raise ValueError("No se encontro la columna 'secuencia' en el CSV.")

    total = len(df)
    scores = []

    for i, seq in enumerate(df["secuencia"]):
        scores.append(calcular_g_score(seq))
        if progress_callback and (i + 1) % 500 == 0:
            progress_callback(i + 1, total)

    df["G_Score"] = scores

    # Ordenar de mayor a menor G-Score
    df = df.sort_values("G_Score", ascending=False).reset_index(drop=True)
    df.to_csv(csv_salida, index=False)

    if progress_callback:
        progress_callback(total, total)

    con_g4  = int((df["G_Score"] > 0).sum())
    sin_g4  = total - con_g4
    return total, con_g4, sin_g4
