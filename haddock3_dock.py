"""
HADDOCK3 — Docking molecular dirigido con HADDOCK3 (solo Linux).
Requiere: pip install haddock3 beautifulsoup4
"""

import csv
import gzip
import json
import os
import shutil
import subprocess
import time

CSV_FILENAME = "haddock3_scores.csv"
ERROR_LOG    = "execution_errors.log"


def _generar_tbl(residuos, enzyme_chain):
    """
    Genera el contenido del archivo de restricciones AIR.

    residuos      : lista de enteros con los numeros de residuo del sitio activo.
    enzyme_chain  : cadena (segid) de la enzima en el PDB, p.ej. 'A'.
    El aptamero siempre es la cadena 'B' (segunda molecula en el config).
    """
    lineas = [f"! Restricciones AIR — sitio activo (cadena {enzyme_chain}) vs Aptamero (cadena B)"]
    for resi in residuos:
        lineas.append(
            f"assign (resi {resi} and segid {enzyme_chain}) (segid B) 2.0 2.0 0.0"
        )
    return "\n".join(lineas) + "\n"


# =============================================================================
# UTILIDADES INTERNAS
# =============================================================================

def _find_haddock3():
    """
    Devuelve la ruta al binario haddock3.
    Orden de busqueda:
      1. Mismo bin/ del Python que corre la app  (cubre pip install en cualquier env)
      2. PATH del sistema
      3. Entornos conda conocidos
    """
    import shutil, sys, pathlib

    # 1. bin/ del Python activo — cubre virtualenv, conda env, pip install --user, etc.
    py_bin = pathlib.Path(sys.executable).parent
    candidate = py_bin / "haddock3"
    if candidate.is_file():
        return str(candidate)

    # 2. PATH del sistema
    found = shutil.which("haddock3")
    if found:
        return found

    # 3. Todos los entornos conda del usuario
    for base in (pathlib.Path.home() / "anaconda3" / "envs",
                 pathlib.Path.home() / "miniconda3" / "envs",
                 pathlib.Path.home() / "miniforge3" / "envs"):
        if base.is_dir():
            for env in sorted(base.iterdir()):
                candidate = env / "bin" / "haddock3"
                if candidate.is_file():
                    return str(candidate)

    return "haddock3"


_HADDOCK3_BIN = None


def _get_haddock3_bin():
    global _HADDOCK3_BIN
    if _HADDOCK3_BIN is None:
        _HADDOCK3_BIN = _find_haddock3()
    return _HADDOCK3_BIN


def _check_haddock3():
    """True si el binario haddock3 esta disponible."""
    try:
        subprocess.run(
            [_get_haddock3_bin(), "--help"],
            capture_output=True, timeout=10,
        )
        return True
    except FileNotFoundError:
        return False
    except Exception:
        return False


def _check_bs4():
    try:
        import importlib
        importlib.import_module("bs4")
        return True
    except ImportError:
        return False


def _parsear_report(report_path):
    """Extrae metricas del Cluster Rank 1 desde el JSON embebido en el HTML."""
    try:
        from bs4 import BeautifulSoup
        with open(report_path, "r", encoding="utf-8") as f:
            soup = BeautifulSoup(f, "html.parser")
        script_tag = soup.find("script", id="datatable2")
        if not script_tag:
            return None
        data = json.loads(script_tag.string)
        for cluster in data.get("clusters", []):
            if cluster.get("cluster_rank") == 1:
                return {
                    "score":      cluster.get("score",  {}).get("mean", 0),
                    "vdw":        cluster.get("vdw",    {}).get("mean", 0),
                    "elec":       cluster.get("elec",   {}).get("mean", 0),
                    "restraints": cluster.get("air",    {}).get("mean", 0),
                    "desolv":     cluster.get("desolv", {}).get("mean", 0),
                    "bsa":        cluster.get("bsa",    {}).get("mean", 0),
                }
    except Exception:
        pass
    return None


def _buscar_archivo(directorio, nombre):
    """Busca un archivo por nombre de forma recursiva."""
    for root, _, files in os.walk(directorio):
        if nombre in files:
            return os.path.join(root, nombre)
    return None


def _crear_config(enzima, aptamero, run_dir, tbl_path, ncores):
    return f"""\
run_dir = "{run_dir}"
mode = "local"
ncores = {ncores}
molecules = ["{os.path.abspath(enzima)}", "{os.path.abspath(aptamero)}"]
clean = true

[topoaa]
autohis = true

[rigidbody]
ambig_fname = "{os.path.abspath(tbl_path)}"
sampling = 500
tolerance = 20
ranair = false
w_desolv = 0
epsilon = 78
dielec = "cdie"

[caprieval]

[seletop]
select = 25

[flexref]
ambig_fname = "{os.path.abspath(tbl_path)}"
tolerance = 20
dnarest_on = true
w_desolv = 0
epsilon = 78
dielec = "cdie"

[caprieval]

[mdref]
ambig_fname = "{os.path.abspath(tbl_path)}"
tolerance = 20
watersteps = 50
dnarest_on = true

[caprieval]

[clustfcc]

[seletopclusts]
top_models = 4

[caprieval]
allatoms = true
"""


# =============================================================================
# FUNCION PUBLICA
# =============================================================================

def run_haddock3(enzyme_clean_path, aptamers_dir, output_dir,
                 active_site_residues=None, enzyme_chain="A",
                 log_callback=None, progress_callback=None,
                 stop_event=None):
    """
    Ejecuta HADDOCK3 secuencialmente para todos los .pdb en aptamers_dir.
    Checkpoint: salta aptameros ya en output_dir/haddock3_scores.csv.

    active_site_residues : lista de int con los residuos del sitio activo
                           (p.ej. [177, 179, 234]).  Por defecto triada de ACC oxidasa.
    enzyme_chain         : cadena (segid) de la enzima en el PDB (default 'A').
    log_callback(str)
    progress_callback(procesados, total)
    stop_event: threading.Event

    Devuelve dict: {procesados, errores, saltados, csv_path}
    """
    if active_site_residues is None:
        active_site_residues = [177, 179, 234]  # triada ACC oxidasa como fallback
    # ncores internos: usa todos los nucleos disponibles por corrida
    # (HADDOCK3 paraleliza internamente; aqui solo corre 1 aptamero a la vez)
    ncores = os.cpu_count() or 4

    def log(msg):
        if log_callback:
            log_callback(msg)

    def abortado():
        return stop_event and stop_event.is_set()

    # ── Verificar dependencias ────────────────────────────────────────────────
    if not _check_haddock3():
        log("ERROR: haddock3 no esta instalado o no esta en el PATH.")
        log("Instala con:  pip install haddock3")
        return {"procesados": 0, "errores": 0, "saltados": 0, "csv_path": ""}

    if not _check_bs4():
        log("ERROR: beautifulsoup4 no esta instalado.")
        log("Instala con:  pip install beautifulsoup4")
        return {"procesados": 0, "errores": 0, "saltados": 0, "csv_path": ""}

    # ── Validar entradas ──────────────────────────────────────────────────────
    if not os.path.isfile(enzyme_clean_path):
        log(f"ERROR: Enzima no encontrada: {enzyme_clean_path}")
        return {"procesados": 0, "errores": 0, "saltados": 0, "csv_path": ""}

    if not os.path.isdir(aptamers_dir):
        log(f"ERROR: Carpeta de aptameros no encontrada: {aptamers_dir}")
        return {"procesados": 0, "errores": 0, "saltados": 0, "csv_path": ""}

    # ── Preparar directorios de salida ────────────────────────────────────────
    os.makedirs(output_dir, exist_ok=True)
    runs_dir    = os.path.join(output_dir, "runs")
    configs_dir = os.path.join(output_dir, "configs")
    reports_dir = os.path.join(output_dir, "reports")
    pdbs_dir    = os.path.join(output_dir, "pdbs")
    for d in (runs_dir, configs_dir, reports_dir, pdbs_dir):
        os.makedirs(d, exist_ok=True)

    csv_path  = os.path.join(output_dir, CSV_FILENAME)
    error_log = os.path.join(output_dir, ERROR_LOG)
    tbl_path  = os.path.join(output_dir, "sitio_activo.tbl")

    # ── Generar archivo de restricciones AIR ──────────────────────────────────
    with open(tbl_path, "w") as f:
        f.write(_generar_tbl(active_site_residues, enzyme_chain))
    log(f"Restricciones AIR generadas: {len(active_site_residues)} residuo(s) "
        f"en cadena '{enzyme_chain}' → {os.path.basename(tbl_path)}")

    # ── Reparar CSV si hubo corte de energia ──────────────────────────────────
    if os.path.isfile(csv_path):
        try:
            with open(csv_path, "r", encoding="utf-8") as f:
                lines = f.readlines()
            if lines and not lines[-1].endswith("\n"):
                with open(csv_path, "w", encoding="utf-8") as f:
                    f.writelines(lines[:-1])
                log("Linea incompleta en CSV reparada.")
        except Exception:
            pass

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
    saltados   = len(processed_ids)
    total_pend = len(pending)
    total_all  = len(all_files)

    # Limpiar carpetas residuales de ejecuciones anteriores interrumpidas
    residuales = [d for d in os.listdir(runs_dir)
                  if os.path.isdir(os.path.join(runs_dir, d))]
    if residuales:
        log(f"Limpiando {len(residuales)} carpeta(s) residual(es) en runs/...")
        for d in residuales:
            shutil.rmtree(os.path.join(runs_dir, d), ignore_errors=True)

    log(f"Enzima:    {os.path.basename(enzyme_clean_path)}")
    log(f"Aptameros: {total_all} total  |  {saltados} saltados  |  {total_pend} pendientes")
    log(f"Cores por corrida: {ncores}")
    log(f"Salida:    {output_dir}")

    if total_pend == 0:
        log("Todos los aptameros ya fueron procesados (checkpoint).")
        return {"procesados": 0, "errores": 0, "saltados": saltados, "csv_path": csv_path}

    if progress_callback:
        progress_callback(0, total_pend)

    # ── Abrir CSV en modo append ──────────────────────────────────────────────
    write_header = not os.path.isfile(csv_path) or os.path.getsize(csv_path) == 0
    csv_fh = open(csv_path, "a", newline="", encoding="utf-8")
    csv_writer = csv.writer(csv_fh)
    if write_header:
        csv_writer.writerow(["aptamero", "HADDOCK_score", "VdW", "Elec",
                              "Restraints", "Desolv", "BSA"])

    stats = {"procesados": 0, "errores": 0, "saltados": saltados}
    t0 = time.time()

    try:
        for count, apt_file in enumerate(pending, 1):
            if abortado():
                break

            basename = os.path.splitext(apt_file)[0]
            apt_full = os.path.join(aptamers_dir, apt_file)
            log(f"  [{count}/{total_pend}] Iniciando: {basename}")

            # Limpiar run_dir previo si existe
            run_dir = os.path.join(runs_dir, f"run_{basename}")
            if os.path.exists(run_dir):
                shutil.rmtree(run_dir, ignore_errors=True)

            # Escribir config temporal
            cfg_content = _crear_config(enzyme_clean_path, apt_full,
                                        run_dir, tbl_path, ncores)
            cfg_path = os.path.join(configs_dir, f"haddock_{basename}.cfg")
            with open(cfg_path, "w") as f:
                f.write(cfg_content)

            # Ejecutar haddock3
            try:
                res = subprocess.run(
                    [_get_haddock3_bin(), cfg_path],
                    capture_output=True, text=True, env=os.environ,
                )
                if res.returncode != 0:
                    log(f"    ERROR — haddock3 termino con codigo {res.returncode}")
                    detalle = (res.stderr or "")[-300:].strip()
                    if detalle:
                        log(f"    {detalle}")
                    with open(error_log, "a") as ef:
                        ef.write(f"\n--- Error en {basename} ---\n")
                        ef.write(f"Exit Code: {res.returncode}\n")
                        ef.write(f"STDERR:\n{res.stderr}\n")
                    stats["errores"] += 1
                    if os.path.exists(run_dir):
                        shutil.rmtree(run_dir, ignore_errors=True)
                    if progress_callback:
                        progress_callback(count, total_pend)
                    continue
            except Exception as e:
                log(f"    EXCEPCION ejecutando haddock3: {e}")
                stats["errores"] += 1
                if os.path.exists(run_dir):
                    shutil.rmtree(run_dir, ignore_errors=True)
                if progress_callback:
                    progress_callback(count, total_pend)
                continue

            # Localizar reporte HTML (ultimo caprieval en analysis/)
            rep = None
            analysis_path = os.path.join(run_dir, "analysis")
            if os.path.isdir(analysis_path):
                capris = sorted(
                    [d for d in os.listdir(analysis_path) if "caprieval" in d],
                    reverse=True,
                )
                if capris:
                    p_rep = os.path.join(analysis_path, capris[0], "report.html")
                    if os.path.isfile(p_rep):
                        rep = p_rep

            if rep:
                d = _parsear_report(rep)
                if d:
                    csv_writer.writerow([
                        basename,
                        d["score"], d["vdw"], d["elec"],
                        d["restraints"], d["desolv"], d["bsa"],
                    ])
                    csv_fh.flush()
                    try:
                        os.fsync(csv_fh.fileno())
                    except Exception:
                        pass

                    shutil.copy(rep, os.path.join(reports_dir, f"{basename}_report.html"))

                    pdb_gz = _buscar_archivo(run_dir, "cluster_1_model_1.pdb.gz")
                    if pdb_gz:
                        out_pdb = os.path.join(pdbs_dir, f"{basename}_top.pdb")
                        with gzip.open(pdb_gz, "rb") as fi, open(out_pdb, "wb") as fo:
                            shutil.copyfileobj(fi, fo)

                    stats["procesados"] += 1
                    log(f"    OK — Score: {d['score']:.2f}  BSA: {d['bsa']:.2f}")
                else:
                    log(f"    AVISO: no se pudo parsear el reporte HTML")
                    stats["errores"] += 1
            else:
                log(f"    AVISO: no se genero reporte HTML para {basename}")
                stats["errores"] += 1

            # Borrar run_dir al terminar para liberar espacio
            if os.path.exists(run_dir):
                shutil.rmtree(run_dir, ignore_errors=True)

            elapsed = time.time() - t0
            eta = (elapsed / count) * (total_pend - count) if count else 0
            log(f"    Elapsed={time.strftime('%H:%M:%S', time.gmtime(elapsed))}  "
                f"ETA={time.strftime('%H:%M:%S', time.gmtime(eta))}")

            if progress_callback:
                progress_callback(count, total_pend)

    finally:
        csv_fh.close()

    stats["csv_path"] = csv_path
    log(f"\nHADDOCK3 finalizado. Procesados={stats['procesados']}  "
        f"Errores={stats['errores']}  Saltados={stats['saltados']}")
    return stats
