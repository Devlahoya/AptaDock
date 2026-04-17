"""
HDOCK — Docking molecular con HDOCK (solo Linux).
Binarios esperados en: {APP_DIR}/src/hdock/hdock  y  createpl
"""

import os
import csv
import shutil
import subprocess
import tempfile
import threading
import time
import concurrent.futures

# HDOCK Fortran binary has a ~60-char path limit; set single-thread to avoid RAM explosion
os.environ.setdefault("OMP_NUM_THREADS", "1")

# Ruta al directorio del software.
# En bundle PyInstaller --onefile los recursos estaticos estan en _MEIPASS.
import sys as _sys
APP_DIR = getattr(_sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))

_HDOCK_SRC    = os.path.join(APP_DIR, "src", "hdock", "hdock")
_CREATEPL_SRC = os.path.join(APP_DIR, "src", "hdock", "createpl")

NMAX         = 10
CSV_FILENAME = "hdock_scores.csv"
ERROR_LOG    = "execution_errors.log"

# Binarios resueltos al inicializar (pueden apuntar a /tmp si la FS es FAT)
HDOCK_BIN    = _HDOCK_SRC
CREATEPL_BIN = _CREATEPL_SRC


# =============================================================================
# UTILIDADES
# =============================================================================

def _is_noexec_fs(path):
    """Devuelve True si el sistema de archivos que contiene 'path' es FAT/exFAT
    u otro que no soporta bits de ejecucion."""
    try:
        result = subprocess.run(
            ["stat", "-f", "-c", "%T", path],
            capture_output=True, text=True
        )
        fstype = result.stdout.strip().lower()
        return fstype in ("msdos", "vfat", "exfat", "fat", "fat32")
    except Exception:
        return False


def _ensure_executable():
    """Garantiza que los binarios sean ejecutables.

    En sistemas de archivos FAT/exFAT (p.ej. USB con vfat) no es posible
    establecer el bit de ejecucion. En ese caso copiamos los binarios a /tmp
    donde si se puede hacer chmod +x, y actualizamos HDOCK_BIN / CREATEPL_BIN.
    """
    global HDOCK_BIN, CREATEPL_BIN

    if os.name == "nt":
        return

    if _is_noexec_fs(APP_DIR):
        tmp_dir = os.path.join("/tmp", "hdock_bins")
        os.makedirs(tmp_dir, exist_ok=True)
        for src, attr in ((_HDOCK_SRC, "HDOCK_BIN"), (_CREATEPL_SRC, "CREATEPL_BIN")):
            if not os.path.isfile(src):
                continue
            dst = os.path.join(tmp_dir, os.path.basename(src))
            if not os.path.isfile(dst):
                shutil.copy2(src, dst)
            os.chmod(dst, 0o755)
            if attr == "HDOCK_BIN":
                HDOCK_BIN = dst
            else:
                CREATEPL_BIN = dst
        return

    for path in (HDOCK_BIN, CREATEPL_BIN):
        if os.path.isfile(path):
            try:
                os.chmod(path, 0o755)
            except Exception:
                pass


def _check_binaries():
    """Devuelve lista de binarios faltantes (usa rutas ya resueltas por _ensure_executable)."""
    missing = []
    for path, name in ((HDOCK_BIN, "hdock"), (CREATEPL_BIN, "createpl")):
        if not os.path.isfile(path):
            missing.append(f"{name} ({_HDOCK_SRC if name == 'hdock' else _CREATEPL_SRC})")
    return missing


def _extract_score(out_path):
    """Lee score del .out de HDOCK (columna 7 de la primera linea numerica)."""
    if not os.path.isfile(out_path):
        return None
    try:
        with open(out_path) as f:
            for line in f:
                parts = line.split()
                if not parts:
                    continue
                try:
                    float(parts[0])
                    if len(parts) >= 7:
                        return float(parts[6])
                except ValueError:
                    continue
    except Exception:
        pass
    return None


# =============================================================================
# FUNCION PUBLICA
# =============================================================================

def run_hdock(enzyme_clean_path, aptamers_dir, output_dir,
              log_callback=None, progress_callback=None,
              stop_event=None, num_cores=4):
    """
    Ejecuta HDOCK en paralelo para todos los .pdb en aptamers_dir.
    Checkpoint: salta aptameros ya en output_dir/hdock_scores.csv.

    log_callback(str)
    progress_callback(procesados, total)
    stop_event: threading.Event

    Devuelve dict: {procesados, errores, saltados, csv_path}
    """
    def log(msg):
        if log_callback:
            log_callback(msg)

    def abortado():
        return stop_event and stop_event.is_set()

    # ── Validar binarios ───────────────────────────────────────────────────────
    _ensure_executable()
    missing = _check_binaries()
    if missing:
        log(f"ERROR: Binarios no encontrados:\n  " + "\n  ".join(missing))
        log(f"Coloca hdock y createpl en: {os.path.join(APP_DIR, 'src', 'hdock')}")
        return {'procesados': 0, 'errores': 0, 'saltados': 0, 'csv_path': ''}

    # ── Validar entradas ───────────────────────────────────────────────────────
    if not os.path.isfile(enzyme_clean_path):
        log(f"ERROR: Enzima no encontrada: {enzyme_clean_path}")
        return {'procesados': 0, 'errores': 0, 'saltados': 0, 'csv_path': ''}

    if not os.path.isdir(aptamers_dir):
        log(f"ERROR: Carpeta de aptameros no encontrada: {aptamers_dir}")
        return {'procesados': 0, 'errores': 0, 'saltados': 0, 'csv_path': ''}

    os.makedirs(output_dir, exist_ok=True)
    pdb_dir  = os.path.join(output_dir, "pdbs")
    os.makedirs(pdb_dir, exist_ok=True)

    csv_path  = os.path.join(output_dir, CSV_FILENAME)
    error_log = os.path.join(output_dir, ERROR_LOG)
    csv_lock  = threading.Lock()

    # ── Checkpoint ────────────────────────────────────────────────────────────
    processed_ids = set()
    if os.path.isfile(csv_path):
        try:
            with open(csv_path) as f:
                reader = csv.reader(f)
                next(reader, None)
                for row in reader:
                    if row:
                        processed_ids.add(row[0])
        except Exception:
            pass

    all_files  = sorted(f for f in os.listdir(aptamers_dir) if f.lower().endswith(".pdb"))
    pending    = [f for f in all_files if os.path.splitext(f)[0] not in processed_ids]

    total_all  = len(all_files)
    total_pend = len(pending)
    saltados   = len(processed_ids)

    log(f"Enzima:    {os.path.basename(enzyme_clean_path)}")
    log(f"Aptameros: {total_all} total  |  {saltados} saltados  |  {total_pend} pendientes")
    log(f"Cores:     {num_cores}")
    log(f"Salida:    {output_dir}")

    if total_pend == 0:
        log("Todos los aptameros ya fueron procesados (checkpoint).")
        return {'procesados': 0, 'errores': 0, 'saltados': saltados, 'csv_path': csv_path}

    if progress_callback:
        progress_callback(0, total_pend)

    # ── Helpers de escritura thread-safe ──────────────────────────────────────
    def append_csv(basename, score):
        with csv_lock:
            file_exists = os.path.isfile(csv_path)
            with open(csv_path, "a", newline="") as f:
                w = csv.writer(f)
                if not file_exists:
                    w.writerow(["Aptamero", "Hdock_Score"])
                w.writerow([basename, score])

    def write_error(identifier, cmd, stdout, stderr, retcode):
        with csv_lock:
            with open(error_log, "a") as f:
                f.write(f"\n--- Error en {identifier} ---\n")
                f.write(f"Exit Code: {retcode}\n")
                f.write(f"Comando: {' '.join(cmd)}\n")
                f.write(f"STDOUT:\n{stdout}\n")
                f.write(f"STDERR:\n{stderr}\n")

    # ── Worker ────────────────────────────────────────────────────────────────
    def process_one(apt_file):
        basename = os.path.splitext(apt_file)[0]
        apt_full = os.path.join(aptamers_dir, apt_file)

        # HDOCK y createpl (Fortran) tienen un limite de ~60 chars para rutas.
        # Todo corre en /tmp con nombres cortos; los resultados se mueven al final.
        tmp_dir = tempfile.mkdtemp(prefix="/tmp/hd_")
        try:
            tmp_receptor = os.path.join(tmp_dir, "r.pdb")
            tmp_aptamer  = os.path.join(tmp_dir, "a.pdb")
            shutil.copy2(enzyme_clean_path, tmp_receptor)
            shutil.copy2(apt_full, tmp_aptamer)

            # PASO 1: docking (cwd=tmp_dir, todas las rutas <= 22 chars)
            cmd_dock = [HDOCK_BIN, tmp_receptor, tmp_aptamer, "-out", "o.out"]
            try:
                res = subprocess.run(cmd_dock, cwd=tmp_dir,
                                     capture_output=True, text=True)
                if res.returncode != 0:
                    write_error(f"DOCK_{basename}", cmd_dock,
                                res.stdout, res.stderr, res.returncode)
                    append_csv(basename, "ERROR_DOCK")
                    return "error"
            except Exception:
                append_csv(basename, "ERROR_DOCK_EXCEPTION")
                return "error"

            # PASO 2: extraer score (antes de mover archivos)
            out_tmp = os.path.join(tmp_dir, "o.out")
            score = _extract_score(out_tmp)
            if score is None:
                append_csv(basename, "ERROR_PARSE")
                return "error"
            append_csv(basename, score)

            # PASO 3: createpl — corre desde tmp_dir donde r.pdb/a.pdb aun existen.
            # Salida a tmp_dir/p/ para mantener rutas cortas, luego se mueven.
            tmp_pdb_dir = os.path.join(tmp_dir, "p")
            os.makedirs(tmp_pdb_dir, exist_ok=True)
            cmd_pl = [CREATEPL_BIN, "o.out", os.path.join("p", "t"),
                      "-nmax", str(NMAX), "-complex"]
            try:
                res = subprocess.run(cmd_pl, cwd=tmp_dir,
                                     capture_output=True, text=True)
                if res.returncode != 0:
                    write_error(f"PDB_{basename}", cmd_pl,
                                res.stdout, res.stderr, res.returncode)
            except Exception:
                pass

            # Mover .out y PDBs generados al output_dir final
            out_dst = os.path.join(output_dir, f"{basename}.out")
            shutil.copy2(out_tmp, out_dst)
            # createpl -complex genera UN archivo con el nombre exacto del prefijo
            tmp_pdb = os.path.join(tmp_pdb_dir, "t")
            if os.path.isfile(tmp_pdb):
                shutil.move(tmp_pdb, os.path.join(pdb_dir, f"{basename}_top.pdb"))

        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

        return "ok"

    # ── Loop paralelo ─────────────────────────────────────────────────────────
    stats = {'procesados': 0, 'errores': 0, 'saltados': saltados}
    t0    = time.time()

    with concurrent.futures.ThreadPoolExecutor(max_workers=num_cores) as ex:
        futures = {ex.submit(process_one, f): f for f in pending}
        count   = 0
        for fut in concurrent.futures.as_completed(futures):
            if abortado():
                ex.shutdown(wait=False, cancel_futures=True)
                break
            fname = futures[fut]
            count += 1
            try:
                resultado = fut.result()
            except Exception as e:
                resultado = "error"
                log(f"  Excepcion Python en {fname}: {e}")

            if resultado == "ok":
                stats['procesados'] += 1
            else:
                stats['errores'] += 1

            # Log individual + resumen cada 10 archivos
            elapsed = time.time() - t0
            status = "OK" if resultado == "ok" else "ERROR"
            log(f"  [{count}/{total_pend}] {status}  {os.path.splitext(fname)[0]}")
            if count % 10 == 0 or count == total_pend:
                eta = (elapsed / count) * (total_pend - count) if count else 0
                log(f"    → OK={stats['procesados']}  ERR={stats['errores']}  "
                    f"Elapsed={time.strftime('%H:%M:%S', time.gmtime(elapsed))}  "
                    f"ETA={time.strftime('%H:%M:%S', time.gmtime(eta))}")

            if progress_callback:
                progress_callback(count, total_pend)

    stats['csv_path'] = csv_path
    log(f"\nHDOCK finalizado. Procesados={stats['procesados']}  "
        f"Errores={stats['errores']}  Saltados={stats['saltados']}")
    return stats
