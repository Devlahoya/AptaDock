# -*- mode: python ; coding: utf-8 -*-
"""
AptaDock — spec file para PyInstaller.
Funciona en Windows y Linux sin modificacion.

DEPENDENCIAS QUE NO SE EMPAQUETAN (demasiado grandes / herramientas de sistema):
  - torch / scipy / biopython  → el usuario las instala; el checker interno las verifica
  - ViennaRNA / RNAfold        → binario de sistema
  - haddock3                   → instalacion propia
  - Chrome / ChromeDriver      → gestionado por webdriver-manager en runtime

Para construir:
  Linux  : ./build.sh
  Windows: build_windows.bat
"""

import sys
import os

# ── Archivos de datos ─────────────────────────────────────────────────────────
# Formato: (origen, destino_dentro_del_bundle)
datas = [
    ('images',                    'images'),
    ('aptameros.py',              '.'),
    ('filtrado_termodinamico.py', '.'),
    ('dependencies.py',           '.'),
    ('filtrado_dg.py',            '.'),
    ('gscore.py',                 '.'),
    ('rna_composer_list.py',      '.'),
    ('limpiar_rna_composer.py',   '.'),
    ('enviar_rna_composer.py',    '.'),
    ('descargar_rna_composer.py', '.'),
    ('postprocesar_descargas.py', '.'),
    ('limpiar_pdb.py',            '.'),
    ('amber_params.py',           '.'),
    ('itd_dock.py',               '.'),
    ('hdock_dock.py',             '.'),
    ('haddock3_dock.py',          '.'),
]

# Binarios de HDOCK solo existen (y solo sirven) en Linux
if sys.platform != 'win32':
    hdock_src = os.path.join('src', 'hdock')
    if os.path.isdir(hdock_src):
        datas.append((hdock_src, os.path.join('src', 'hdock')))

# ── Imports que PyInstaller no detecta por ser cargados dinamicamente ─────────
hiddenimports = [
    # UI / imagenes
    'PIL', 'PIL.Image', 'PIL.ImageTk', 'PIL.ImageDraw', 'PIL.ImageFilter',
    # Numpy (requerido por pandas en import time)
    'numpy',
    'numpy.core',
    'numpy.core._multiarray_umath',
    'numpy.core._multiarray_tests',
    'numpy.core.multiarray',
    'numpy.core.umath',
    'numpy.lib',
    'numpy.lib.stride_tricks',
    'numpy.linalg',
    'numpy.fft',
    'numpy.random',
    'numpy.polynomial',
    # Pandas
    'pandas',
    'pandas._libs',
    'pandas._libs.tslibs',
    'pandas._libs.tslibs.base',
    'pandas._libs.tslibs.np_datetime',
    'pandas._libs.tslibs.nattype',
    'pandas._libs.tslibs.timedeltas',
    'pandas._libs.tslibs.timestamps',
    'pandas._libs.tslibs.offsets',
    'pandas._libs.tslibs.parsing',
    'pandas._libs.tslibs.period',
    'pandas._libs.tslibs.strptime',
    'pandas._libs.tslibs.timezones',
    'pandas._libs.tslibs.vectorized',
    'pandas._libs.tslibs.conversion',
    'pandas._libs.tslibs.fields',
    'pandas._libs.hashtable',
    'pandas._libs.lib',
    'pandas._libs.missing',
    'pandas._libs.reduction',
    'pandas._libs.skiplist',
    'pandas._libs.sparse',
    'pandas._libs.testing',
    'pandas._libs.writers',
    'pandas._libs.join',
    'pandas._libs.indexing',
    'pandas._libs.interval',
    'pandas._libs.window',
    'pandas._libs.window.aggregations',
    'pandas._libs.window.indexers',
    'pandas.io.formats.style',
    # Web scraping
    'selenium',
    'selenium.webdriver',
    'selenium.webdriver.chrome',
    'selenium.webdriver.chrome.service',
    'selenium.webdriver.chrome.options',
    'selenium.webdriver.common.by',
    'selenium.webdriver.support.ui',
    'selenium.webdriver.support.expected_conditions',
    'selenium.common.exceptions',
    'webdriver_manager',
    'webdriver_manager.chrome',
    # Parsing HTML
    'bs4',
    'bs4.builder._htmlparser',
    # Progreso
    'tqdm', 'tqdm.auto',
    # Tkinter extras (a veces no se detectan)
    'tkinter', 'tkinter.ttk', 'tkinter.filedialog', 'tkinter.messagebox',
]

# ── Analisis principal ────────────────────────────────────────────────────────
a = Analysis(
    ['main.py'],
    pathex=[os.path.abspath('.')],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # Excluir explicitamente los paquetes pesados para reducir tamano
        'torch', 'torchvision', 'torchaudio',
        'scipy', 'Bio', 'biopython',
        'matplotlib',
        'IPython', 'jupyter',
        'PyQt5', 'PyQt6', 'wx',
        'cv2', 'sklearn',
        'tensorflow', 'keras',
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=None,
    noarchive=False,
)

# ── Empaquetado ───────────────────────────────────────────────────────────────
pyz = PYZ(a.pure, a.zipped_data, cipher=None)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name='AptaDock',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,               # compresion UPX si esta disponible
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,          # sin ventana de consola
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    # icon='images/icon.ico',   # descomentar si tienes un .ico
)
