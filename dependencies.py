"""
Gestion centralizada de dependencias.
Para agregar una nueva dependencia, agrega una entrada a DEPENDENCIES al final.
"""

import subprocess
import sys
import importlib
import shutil
import json


# ── Helper central de verificacion ───────────────────────────────────────────
# En bundle PyInstaller (.exe) sys.path es interno al bundle.
# Soluciones:
#   1. Verificar con UN solo subproceso (no uno por modulo) para ser rapido.
#   2. CREATE_NO_WINDOW para que no parpadee la consola en Windows.
#   3. Buscar python con multiples nombres (py, python, python3).

def _sys_python():
    """Devuelve la ruta al Python del sistema (no al bundle)."""
    for name in ("python", "python3", "py"):
        path = shutil.which(name)
        if path:
            # Verificar que sea un Python real y no el exe propio
            try:
                r = subprocess.run(
                    [path, "-c", "import sys; print(sys.version)"],
                    capture_output=True, text=True, timeout=5,
                    **_no_window(),
                )
                if r.returncode == 0 and r.stdout.strip():
                    return path
            except Exception:
                continue
    return None


def _no_window():
    """kwargs extra para ocultar ventana de consola en Windows."""
    if sys.platform == "win32":
        return {"creationflags": subprocess.CREATE_NO_WINDOW}
    return {}




# Modulos ligeros: se verifican todos juntos en un batch rapido (~5s)
_BATCH_MODULES_FAST = [
    "pandas", "selenium", "webdriver_manager",
    "Bio", "scipy", "tqdm", "bs4", "numpy", "RNA",
]

# Modulos pesados: cada uno se verifica en subproceso propio con timeout largo
# (torch puede tardar 10-15s en importar la primera vez)
_BATCH_MODULES_HEAVY = ["torch"]

_batch_cache_fast  = None
_batch_cache_heavy = None


def _invalidate_cache():
    global _batch_cache_fast, _batch_cache_heavy
    _batch_cache_fast  = None
    _batch_cache_heavy = None


def _batch_check_frozen(module_names, timeout=25):
    """Un solo subproceso que verifica todos los modulos dados. Devuelve {name: bool}."""
    py = _sys_python()
    if not py:
        return {m: False for m in module_names}

    checks = "\n".join(
        f"try:\n    import {m}\n    r[{repr(m)}]=True\nexcept Exception:\n    r[{repr(m)}]=False"
        for m in module_names
    )
    script = f"import json\nr={{}}\n{checks}\nprint(json.dumps(r))"

    try:
        result = subprocess.run(
            [py, "-c", script],
            capture_output=True, text=True, timeout=timeout,
            **_no_window(),
        )
        if result.returncode == 0 and result.stdout.strip():
            return json.loads(result.stdout.strip())
    except Exception:
        pass
    return {m: False for m in module_names}


def _check_import(module_name):
    """
    Verifica si 'module_name' es importable.
    - En desarrollo: importlib directo (rapido).
    - En bundle (.exe): batch separado ligero/pesado para evitar timeouts.
    """
    global _batch_cache_fast, _batch_cache_heavy

    if not getattr(sys, 'frozen', False):
        try:
            importlib.import_module(module_name)
            return True
        except (ImportError, OSError, Exception):
            return False

    if module_name in _BATCH_MODULES_HEAVY:
        if _batch_cache_heavy is None:
            _batch_cache_heavy = _batch_check_frozen(_BATCH_MODULES_HEAVY, timeout=60)
        return _batch_cache_heavy.get(module_name, False)

    if _batch_cache_fast is None:
        _batch_cache_fast = _batch_check_frozen(_BATCH_MODULES_FAST, timeout=30)
    return _batch_cache_fast.get(module_name, False)


# ── Funciones de verificacion ─────────────────────────────────────────────────

def _check_rnafold():
    try:
        subprocess.check_output(
            ["RNAfold", "--version"],
            stderr=subprocess.DEVNULL,
            timeout=4,
            **_no_window(),
        )
        return True
    except Exception:
        pass
    return _check_import("RNA")


def _check_pandas():
    return _check_import("pandas")


def _check_selenium():
    return _check_import("selenium")


def _check_webdriver_manager():
    return _check_import("webdriver_manager")


def _check_torch():
    return _check_import("torch")


def _check_biopython():
    return _check_import("Bio")


def _check_scipy():
    return _check_import("scipy")


def _check_tqdm():
    return _check_import("tqdm")


def _find_haddock3_bin():
    import shutil, sys, pathlib

    py_bin = pathlib.Path(sys.executable).parent
    candidate = py_bin / "haddock3"
    if candidate.is_file():
        return str(candidate)

    found = shutil.which("haddock3")
    if found:
        return found

    for base in (pathlib.Path.home() / "anaconda3" / "envs",
                 pathlib.Path.home() / "miniconda3" / "envs",
                 pathlib.Path.home() / "miniforge3" / "envs"):
        if base.is_dir():
            for env in sorted(base.iterdir()):
                candidate = env / "bin" / "haddock3"
                if candidate.is_file():
                    return str(candidate)

    return "haddock3"


def _check_haddock3():
    try:
        subprocess.check_output(
            [_find_haddock3_bin(), "--help"],
            stderr=subprocess.DEVNULL,
            timeout=10,
            **_no_window(),
        )
        return True
    except Exception:
        return False


def _check_beautifulsoup4():
    return _check_import("bs4")


def _check_numpy():
    return _check_import("numpy")


def _check_pillow():
    return _check_import("PIL")


# ── Lista de dependencias ─────────────────────────────────────────────────────
# Para agregar una nueva dependencia: crea su funcion _check_X arriba
# y agrega la entrada aqui. Eso es todo.
# ─────────────────────────────────────────────────────────────────────────────
DEPENDENCIES = [
    {
        "name": "ViennaRNA",
        "description": "Prediccion de estructura secundaria de ARN (RNAfold)",
        "pip_package": "viennarna",
        "check": _check_rnafold,
    },
    {
        "name": "Pillow",
        "description": "Carga de imagenes (logo e imagen de fondo de la interfaz)",
        "pip_package": "Pillow",
        "check": _check_pillow,
    },
    {
        "name": "pandas",
        "description": "Analisis y procesamiento de datos tabulares (G-Score)",
        "pip_package": "pandas",
        "check": _check_pandas,
    },
    {
        "name": "selenium",
        "description": "Automatizacion web para RNA Composer (limpieza y envio)",
        "pip_package": "selenium",
        "check": _check_selenium,
    },
    {
        "name": "webdriver-manager",
        "description": "Gestiona automaticamente el driver de Chrome para Selenium",
        "pip_package": "webdriver-manager",
        "check": _check_webdriver_manager,
    },
    # ── ITD DOCK ──────────────────────────────────────────────────────────────
    {
        "name": "numpy",
        "description": "Calculo numerico vectorizado (ITD DOCK)",
        "pip_package": "numpy",
        "check": _check_numpy,
    },
    {
        "name": "torch (PyTorch)",
        "description": "Scoring GPU acelerado para docking molecular (ITD DOCK)",
        "pip_package": "torch",
        "check": _check_torch,
    },
    {
        "name": "biopython",
        "description": "Lectura y escritura de archivos PDB (ITD DOCK)",
        "pip_package": "biopython",
        "check": _check_biopython,
    },
    {
        "name": "scipy",
        "description": "Rotaciones 3D via cuaterniones (ITD DOCK)",
        "pip_package": "scipy",
        "check": _check_scipy,
    },
    {
        "name": "tqdm",
        "description": "Barras de progreso en consola",
        "pip_package": "tqdm",
        "check": _check_tqdm,
    },
    # ── HADDOCK3 ──────────────────────────────────────────────────────────────
    {
        "name": "haddock3",
        "description": "Docking molecular dirigido por restricciones (HADDOCK3)",
        "pip_package": "haddock3",
        "check": _check_haddock3,
        "platforms": ["linux"],   # no disponible en Windows
    },
    {
        "name": "beautifulsoup4",
        "description": "Parseo de reportes HTML de HADDOCK3",
        "pip_package": "beautifulsoup4",
        "check": _check_beautifulsoup4,
    },
]


# ── API publica ───────────────────────────────────────────────────────────────

def _platform_ok(dep):
    """True si la dependencia aplica en la plataforma actual."""
    platforms = dep.get("platforms")
    if not platforms:
        return True   # sin restriccion
    current = "linux" if sys.platform.startswith("linux") else \
              "windows" if sys.platform == "win32" else "mac"
    return current in platforms


def check_all():
    """
    Devuelve dict { dep_name: bool } con el estado de cada dependencia.
    Deps marcadas como solo-Linux devuelven True en Windows (no requeridas).
    """
    result = {}
    for dep in DEPENDENCIES:
        if not _platform_ok(dep):
            result[dep["name"]] = True   # N/A en esta plataforma = no bloquea
        else:
            result[dep["name"]] = dep["check"]()
    return result


def any_missing():
    """True si al menos una dependencia requerida en esta plataforma no esta instalada."""
    return any(
        not dep["check"]()
        for dep in DEPENDENCIES
        if _platform_ok(dep)
    )


def _pip_command(pkg):
    """
    Devuelve el comando pip correcto segun el entorno.

    Problema: cuando el app corre como bundle PyInstaller (--onefile),
    sys.executable apunta al .exe del app, NO a python.exe.
    Usar [sys.executable, "-m", "pip", ...] lanzaria el app de nuevo
    en un loop infinito.

    Solucion: si estamos frozen, buscar pip/python real en el PATH.
    """
    import shutil

    if getattr(sys, 'frozen', False):
        # Buscar pip ejecutable en el PATH del sistema
        pip_bin = shutil.which("pip") or shutil.which("pip3")
        if pip_bin:
            return [pip_bin, "install", pkg, "--quiet", "--progress-bar", "off"]

        # Alternativa: python del PATH
        py_bin = shutil.which("python") or shutil.which("python3")
        if py_bin:
            return [py_bin, "-m", "pip", "install", pkg,
                    "--quiet", "--progress-bar", "off"]

        # No hay python en PATH — no se puede instalar
        return None

    # Entorno normal (desarrollo): usar el mismo Python que corre el script
    return [sys.executable, "-m", "pip", "install", pkg,
            "--quiet", "--progress-bar", "off"]


def install_dependency(dep, log_callback=None):
    """
    Instala una dependencia via pip.
    log_callback(line) se llama con cada linea de salida.
    Devuelve True si tuvo exito.
    """
    pkg = dep.get("pip_package")
    if not pkg:
        if log_callback:
            log_callback(f"[!] {dep['name']} no tiene paquete pip definido.")
        return False

    cmd = _pip_command(pkg)
    if cmd is None:
        if log_callback:
            log_callback(
                f"[ERROR] No se encontro Python/pip en el PATH del sistema.\n"
                f"        Instala manualmente: pip install {pkg}"
            )
        return False

    try:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            **_no_window(),
        )
        for line in proc.stdout:
            line = line.rstrip()
            if line and log_callback:
                log_callback(line)
        proc.wait()
        if proc.returncode == 0:
            _invalidate_cache()   # forzar re-check en la proxima verificacion
        return proc.returncode == 0
    except Exception as e:
        if log_callback:
            log_callback(f"[ERROR] {e}")
        return False


def install_missing(log_callback=None):
    """
    Instala todas las dependencias faltantes.
    Devuelve (lista_ok, lista_fallidas).

    NOTA: cuando el app corre como bundle (.exe), los modulos recien instalados
    no quedan disponibles en el proceso actual porque el bundle tiene su propio
    sys.path fijo. El usuario debe reiniciar el app para que surtan efecto.
    """
    ok, fail = [], []
    for dep in DEPENDENCIES:
        if not _platform_ok(dep):
            if log_callback:
                log_callback(f"[--] {dep['name']} no aplica en esta plataforma.")
            continue
        if dep["check"]():
            if log_callback:
                log_callback(f"[OK] {dep['name']} ya esta instalada.")
            continue
        if log_callback:
            log_callback(f"[>>] Instalando {dep['name']}...")
        exito = install_dependency(dep, log_callback)
        if exito:
            ok.append(dep["name"])
            if log_callback:
                log_callback(f"[OK] {dep['name']} instalada correctamente.")
        else:
            fail.append(dep["name"])
            if log_callback:
                log_callback(f"[!!] Error al instalar {dep['name']}.")

    if ok and getattr(sys, 'frozen', False):
        if log_callback:
            log_callback(
                "\n[!] App ejecutandose como ejecutable (.exe).\n"
                "    Cierra y vuelve a abrir AptaDock para que\n"
                "    las dependencias instaladas queden activas."
            )

    return ok, fail
