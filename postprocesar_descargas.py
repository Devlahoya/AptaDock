import os
import shutil
import zipfile


def postprocesar_descargas(download_dir, aptamers_dir,
                           log_callback=None, progress_callback=None, stop_event=None):
    """
    Tras completar la descarga del workspace:
      1. Extrae todos los .zip en download_dir (plano, sin subcarpetas)
      2. Mueve los .pdb extraidos a aptamers_dir
      3. Elimina de download_dir todo lo que no sea .zip

    log_callback(str)
    progress_callback(paso_actual, total_pasos)  -- 3 pasos fijos
    stop_event: threading.Event para cancelacion
    Devuelve True si todo fue bien, False si hubo error critico.
    """

    def log(msg):
        if log_callback:
            log_callback(msg)

    def abortado():
        return stop_event and stop_event.is_set()

    os.makedirs(aptamers_dir, exist_ok=True)

    # ── Paso 1: Extraer ZIP ────────────────────────────────────────────────────
    log("\n── Post-proceso: extrayendo archivos ZIP ──")
    zips = [f for f in os.listdir(download_dir) if f.lower().endswith(".zip")]
    log(f"  {len(zips)} archivos .zip encontrados.")

    errores_zip = 0
    for i, zip_name in enumerate(zips, 1):
        if abortado():
            return False
        zip_path = os.path.join(download_dir, zip_name)
        try:
            with zipfile.ZipFile(zip_path, "r") as zf:
                for member in zf.namelist():
                    filename = os.path.basename(member)
                    if not filename:          # es carpeta interna
                        continue
                    with zf.open(member) as src:
                        dest = os.path.join(download_dir, filename)
                        with open(dest, "wb") as dst:
                            dst.write(src.read())
        except Exception as e:
            log(f"  Error al extraer {zip_name}: {e}")
            errores_zip += 1

    log(f"  Extraccion completada. Errores: {errores_zip}")
    if progress_callback:
        progress_callback(1, 3)

    # ── Paso 2: Mover .pdb a aptamers_dir ─────────────────────────────────────
    log("\n── Post-proceso: moviendo archivos .pdb ──")
    pdbs = [f for f in os.listdir(download_dir) if f.lower().endswith(".pdb")]
    log(f"  {len(pdbs)} archivos .pdb encontrados.")

    movidos = 0
    errores_pdb = 0
    for pdb in pdbs:
        if abortado():
            return False
        src = os.path.join(download_dir, pdb)
        dst = os.path.join(aptamers_dir, pdb)
        try:
            shutil.move(src, dst)
            movidos += 1
        except Exception as e:
            log(f"  Error al mover {pdb}: {e}")
            errores_pdb += 1

    log(f"  {movidos} archivos .pdb movidos a aptamers/. Errores: {errores_pdb}")
    if progress_callback:
        progress_callback(2, 3)

    # ── Paso 3: Eliminar no-.zip de download_dir ───────────────────────────────
    log("\n── Post-proceso: limpiando carpeta Descargas ──")
    no_zips = [
        f for f in os.listdir(download_dir)
        if os.path.isfile(os.path.join(download_dir, f))
        and not f.lower().endswith(".zip")
    ]
    log(f"  {len(no_zips)} archivos no-.zip a eliminar.")

    eliminados = 0
    errores_del = 0
    for f in no_zips:
        if abortado():
            return False
        try:
            os.remove(os.path.join(download_dir, f))
            eliminados += 1
        except Exception as e:
            log(f"  Error al eliminar {f}: {e}")
            errores_del += 1

    log(f"  {eliminados} archivos eliminados. Errores: {errores_del}")
    if progress_callback:
        progress_callback(3, 3)

    log("\nPost-proceso finalizado.")
    return True
