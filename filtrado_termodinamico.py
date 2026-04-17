#!/usr/bin/env python3
import subprocess
import csv
import os
import time
import math


# ── Lectura FASTA en streaming ────────────────────────────────────────────────
def leer_fasta_stream(filename):
    with open(filename) as f:
        id_ = None
        seq = []
        for line in f:
            line = line.strip()
            if not line:
                continue
            if line.startswith(">"):
                if id_ is not None:
                    yield id_, "".join(seq)
                id_ = line[1:]
                seq = []
            else:
                seq.append(line.upper().replace("T", "U"))
        if id_ is not None:
            yield id_, "".join(seq)


def contar_secuencias_fasta(filename):
    """Cuenta rapidamente cuantas secuencias hay en el FASTA."""
    count = 0
    with open(filename) as f:
        for line in f:
            if line.startswith(">"):
                count += 1
    return count


# ── Checkpoint ────────────────────────────────────────────────────────────────
def ids_ya_procesados(csv_out):
    ids = set()
    if not os.path.exists(csv_out):
        return ids
    with open(csv_out) as f:
        reader = csv.reader(f)
        try:
            next(reader)
        except StopIteration:
            return ids
        for row in reader:
            if row:
                ids.add(row[0])
    return ids


# ── RNAfold ───────────────────────────────────────────────────────────────────
def _rnafold_via_api(seq, temperature=25):
    """Usa el modulo Python de ViennaRNA si el binario no esta en PATH."""
    try:
        import RNA
        md = RNA.md()
        md.temperature = temperature
        fc = RNA.fold_compound(seq, md)
        estructura, dG = fc.mfe()
        return estructura, round(dG, 2)
    except Exception:
        return "", float("nan")


def ejecutar_rnafold(seq, temperature=25, timeout=5):
    # Intentar primero con el binario RNAfold
    try:
        out = subprocess.check_output(
            ["RNAfold", "--noPS", f"-T{temperature}"],
            input=seq,
            text=True,
            timeout=timeout,
            stderr=subprocess.DEVNULL,
        )
        lines = out.strip().split("\n")
        if len(lines) >= 2:
            estructura = lines[1].split()[0]
            try:
                dG = float(lines[1].split("(")[-1].strip(")"))
            except ValueError:
                dG = float("nan")
            return estructura, dG
    except subprocess.TimeoutExpired:
        return "", float("nan")
    except (subprocess.CalledProcessError, FileNotFoundError, OSError):
        pass  # binario no disponible, usar API Python

    return _rnafold_via_api(seq, temperature)


# ── Propiedades ───────────────────────────────────────────────────────────────
def calcular_carga(seq):
    return -len(seq)


def calcular_polaridad(seq):
    total = len(seq)
    if total == 0:
        return 0.0, 0.0
    purinas = seq.count("A") + seq.count("G")
    pirimidinas = seq.count("C") + seq.count("U")
    return purinas / total, pirimidinas / total


# ── Procesamiento principal ───────────────────────────────────────────────────
def procesar_aptameros(
    fasta_in,
    csv_out,
    total_secuencias,
    temperaturas=None,
    flush_every=10_000,
    progress_callback=None,
    stop_event=None,
):
    if temperaturas is None:
        temperaturas = [25]

    procesados = ids_ya_procesados(csv_out)
    ya_hechos = len(procesados)

    archivo_nuevo = not os.path.exists(csv_out) or ya_hechos == 0

    with open(csv_out, "a", newline="") as f:
        writer = csv.writer(f)

        if archivo_nuevo:
            header = ["idaptamero", "secuencia"]
            for T in temperaturas:
                header += [f"estructura_T{T}", f"deltaG_T{T}"]
            header += ["carga", "purinas_ratio", "pirimidinas_ratio"]
            writer.writerow(header)
            f.flush()

        contador = 0
        total_leidos = 0
        inicio = time.time()
        inicio_bloque = inicio

        for id_, seq in leer_fasta_stream(fasta_in):
            if stop_event and stop_event.is_set():
                break

            total_leidos += 1

            if id_ in procesados:
                continue

            row = [id_, seq]
            for T in temperaturas:
                estructura, dG = ejecutar_rnafold(seq, T)
                row += [estructura, dG if not math.isnan(dG) else ""]

            carga = calcular_carga(seq)
            pur, pir = calcular_polaridad(seq)
            row += [carga, f"{pur:.4f}", f"{pir:.4f}"]

            writer.writerow(row)
            contador += 1

            if contador % flush_every == 0:
                f.flush()

            if progress_callback and contador % 100 == 0:
                elapsed = time.time() - inicio
                rate = contador / elapsed if elapsed > 0 else 0
                progreso_total = ya_hechos + contador
                progress_callback(
                    nuevos=contador,
                    total_procesados=progreso_total,
                    total_secuencias=total_secuencias,
                    rate=rate,
                    elapsed=elapsed,
                )

        f.flush()

    return ya_hechos + contador


def verificar_rnafold():
    """True si RNAfold binario o API Python de ViennaRNA estan disponibles."""
    try:
        subprocess.check_output(
            ["RNAfold", "--version"],
            stderr=subprocess.DEVNULL,
            timeout=3,
        )
        return True
    except (FileNotFoundError, subprocess.CalledProcessError,
            subprocess.TimeoutExpired, OSError):
        pass
    # Fallback: API Python
    try:
        import RNA
        RNA.fold("AUGC")
        return True
    except Exception:
        return False
