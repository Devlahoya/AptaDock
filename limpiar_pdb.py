"""
Limpieza de archivos PDB en Python puro (sin pdbtools CLI ni sed).

Equivalente a la pipeline Docker:
  Enzima : pdb_delhetatm | pdb_chain -A | pdb_tidy | sed MSE->MET
  Aptamero: pdb_chain -B | pdb_delhetatm | pdb_tidy | sed RA->A, RG->G, RC->C, RU->U
"""

import os
import concurrent.futures

# ── Mapa de renombrado de residuos ────────────────────────────────────────────
RENAME_ENZIMA   = {"MSE": "MET"}
RENAME_APTAMERO = {"RA": "A", "RG": "G", "RC": "C", "RU": "U"}


# ── Core PDB processing ───────────────────────────────────────────────────────
def _procesar_pdb(lines, chain_id, rename_map):
    """
    Transforma lineas PDB:
      1. Elimina HETATM
      2. Fija chain ID (columna 22, 0-indexed: col 21)
      3. Renombra residuos (cols 17-19)
      4. Renumera atomos desde 1
      5. Agrega TER y END al final

    Devuelve lista de strings ya con \\n.
    """
    result = []
    atom_num = 1

    for raw in lines:
        line = raw.rstrip("\r\n").ljust(80)
        record = line[:6].strip()

        if record == "HETATM":
            continue                        # pdb_delhetatm

        if record == "ATOM":
            # pdb_chain: fijar chain ID en columna 21 (0-indexed)
            line = line[:21] + chain_id + line[22:]

            # Renombrar residuo (cols 17-19)
            res = line[17:20].strip()
            if res in rename_map:
                nuevo = rename_map[res].rjust(3)   # right-justify en 3 chars
                line = line[:17] + nuevo + line[20:]

            # pdb_tidy: renumerar atomo en cols 6-10
            line = f"{line[:6]}{atom_num:5d}{line[11:]}"
            atom_num += 1
            result.append(line.rstrip() + "\n")

        # Se descartan REMARK, HEADER, ANISOU, CONECT, etc.

    # Agregar TER y END
    if result:
        result.append("TER\n")
    result.append("END\n")

    return result


def _read_pdb(path):
    with open(path, "r", encoding="latin-1", errors="replace") as f:
        return f.readlines()


def _write_pdb(path, lines):
    with open(path, "w", encoding="latin-1") as f:
        f.writelines(lines)


# ── Limpieza de enzima ────────────────────────────────────────────────────────
def limpiar_enzima(enzima_raw_path, enzima_clean_path):
    """
    Limpia la enzima: Chain A, sin HETATM, MSE->MET.
    Si ya existe el archivo clean, lo omite.
    Devuelve (ok: bool, msg: str).
    """
    if os.path.exists(enzima_clean_path):
        return True, f"Ya existe: {os.path.basename(enzima_clean_path)}"

    if not os.path.exists(enzima_raw_path):
        return False, f"No encontrado: {enzima_raw_path}"

    try:
        lines = _read_pdb(enzima_raw_path)
        cleaned = _procesar_pdb(lines, chain_id="A", rename_map=RENAME_ENZIMA)
        _write_pdb(enzima_clean_path, cleaned)
        return True, f"Enzima limpia guardada: {os.path.basename(enzima_clean_path)}"
    except Exception as e:
        return False, f"Error limpiando enzima: {e}"


# ── Limpieza de un aptamero ───────────────────────────────────────────────────
def _limpiar_aptamero(args):
    """Worker para ThreadPoolExecutor."""
    src_path, dst_path = args
    nombre = os.path.basename(src_path)

    if os.path.exists(dst_path):
        return "skip", nombre

    try:
        lines   = _read_pdb(src_path)
        cleaned = _procesar_pdb(lines, chain_id="B", rename_map=RENAME_APTAMERO)
        _write_pdb(dst_path, cleaned)
        return "ok", nombre
    except Exception as e:
        return "error", f"{nombre}: {e}"


# ── Limpieza de todos los aptameros ──────────────────────────────────────────
def limpiar_aptameros(aptamer_dir, aptamer_out_dir,
                      log_callback=None, progress_callback=None,
                      stop_event=None, num_cores=None):
    """
    Limpia todos los .pdb de aptamer_dir en paralelo y los guarda en aptamer_out_dir.
    progress_callback(procesados, total)
    Devuelve (ok, skip, errores).
    """
    import glob as _glob

    def log(msg):
        if log_callback:
            log_callback(msg)

    def abortado():
        return stop_event and stop_event.is_set()

    os.makedirs(aptamer_out_dir, exist_ok=True)

    archivos = sorted(
        f for f in os.listdir(aptamer_dir)
        if f.lower().endswith(".pdb")
    )
    total = len(archivos)
    if total == 0:
        log("No hay archivos .pdb en la carpeta de aptameros.")
        return 0, 0, 0

    log(f"{total} aptameros a procesar...")

    tareas = [
        (os.path.join(aptamer_dir, f),
         os.path.join(aptamer_out_dir, f))
        for f in archivos
    ]

    cores = num_cores or max(1, (os.cpu_count() or 1))
    ok_count = skip_count = err_count = 0
    procesados = 0

    with concurrent.futures.ThreadPoolExecutor(max_workers=cores) as ex:
        futures = {ex.submit(_limpiar_aptamero, t): t for t in tareas}
        for fut in concurrent.futures.as_completed(futures):
            if abortado():
                ex.shutdown(wait=False, cancel_futures=True)
                break
            estado, msg = fut.result()
            procesados += 1
            if estado == "ok":
                ok_count += 1
            elif estado == "skip":
                skip_count += 1
            else:
                err_count += 1
                log(f"  Error: {msg}")

            if progress_callback:
                progress_callback(procesados, total)

    return ok_count, skip_count, err_count


# ── Funcion principal ─────────────────────────────────────────────────────────
def limpiar_enzima_y_aptameros(enzima_raw_path, enzima_clean_path,
                                aptamer_dir, aptamer_out_dir,
                                log_callback=None, progress_callback=None,
                                stop_event=None):
    """
    Pipeline completo:
      1. Limpiar enzima
      2. Limpiar aptameros en paralelo

    progress_callback(procesados, total)  — solo para aptameros (el total mayor)
    Devuelve dict con estadisticas.
    """
    def log(msg):
        if log_callback:
            log_callback(msg)

    def abortado():
        return stop_event and stop_event.is_set()

    stats = {"enzima_ok": False, "apt_ok": 0, "apt_skip": 0, "apt_err": 0}

    # ── Paso 1: Enzima ─────────────────────────────────────────────────────────
    log("── Limpiando enzima ──")
    ok, msg = limpiar_enzima(enzima_raw_path, enzima_clean_path)
    log(f"  {'OK' if ok else 'ERROR'}: {msg}")
    stats["enzima_ok"] = ok

    if abortado():
        return stats

    # ── Paso 2: Aptameros ──────────────────────────────────────────────────────
    log("\n── Limpiando aptameros ──")
    ok_n, skip_n, err_n = limpiar_aptameros(
        aptamer_dir, aptamer_out_dir,
        log_callback=log_callback,
        progress_callback=progress_callback,
        stop_event=stop_event,
    )
    stats["apt_ok"]   = ok_n
    stats["apt_skip"] = skip_n
    stats["apt_err"]  = err_n

    log(f"\n  Limpiados: {ok_n}  |  Saltados: {skip_n}  |  Errores: {err_n}")
    log(f"  Guardados en: {aptamer_out_dir}")
    return stats
