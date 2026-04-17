# -*- coding: utf-8 -*-
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import json
import os
import threading
import queue

try:
    from aptameros import generar_lista_aptameros_unicos, guardar_csv, guardar_fasta
    from filtrado_termodinamico import (
        procesar_aptameros, verificar_rnafold, contar_secuencias_fasta
    )
    from dependencies import DEPENDENCIES, check_all, any_missing, install_missing, _platform_ok
    from filtrado_dg import filtrar_top_aptameros_por_dg
    from gscore import calcular_gscore_csv, encontrar_csv_filtrado
    from rna_composer_list import generar_lista_rna_composer
    from limpiar_rna_composer import limpiar_workspace
    from enviar_rna_composer import enviar_a_rna_composer, leer_secuencias, BATCH_SIZE
    from descargar_rna_composer import descargar_workspace
    from postprocesar_descargas import postprocesar_descargas
    from limpiar_pdb import limpiar_enzima_y_aptameros
    from itd_dock import run_itd_dock
    from hdock_dock import run_hdock
    from haddock3_dock import run_haddock3
except ImportError as _e:
    import tkinter as _tk
    from tkinter import messagebox as _mb
    _r = _tk.Tk()
    _r.withdraw()
    _mb.showerror(
        "Dependencia faltante",
        f"No se pudo iniciar AptaDock:\n\n{_e}\n\n"
        "Instala las dependencias con:\n"
        "    pip install pandas selenium webdriver-manager\n\n"
        "Para ViennaRNA y PyTorch usa conda:\n"
        "    conda install -c bioconda viennarna\n"
        "    conda install pytorch -c pytorch"
    )
    raise SystemExit(1)

# ── Rutas de configuracion ────────────────────────────────────────────────────
# sys._MEIPASS existe cuando el app corre desde un bundle PyInstaller (--onefile).
# En ese caso los recursos estaticos (images, etc.) estan en _MEIPASS.
# Los archivos de datos del usuario (config, projects) van junto al ejecutable real.
import sys as _sys
_BUNDLE_DIR = getattr(_sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))
APP_DIR     = os.path.dirname(os.path.abspath(_sys.executable if getattr(_sys, 'frozen', False) else __file__))
CONFIG_FILE   = os.path.join(APP_DIR, "config.json")
PROJECTS_FILE = os.path.join(APP_DIR, "projects.json")
IMAGES_DIR    = os.path.join(_BUNDLE_DIR, "images")

# ── Paleta de colores ─────────────────────────────────────────────────────────
C_BG      = "#eef1f6"
C_CARD    = "#ffffff"
C_HEADER  = "#0f1f35"        # azul marino mas profundo
C_ACCENT  = "#2563eb"
C_SUCCESS = "#16a34a"
C_WARN    = "#d97706"
C_DISABLED = "#cbd5e1"
C_TEXT    = "#0f172a"
C_SUBTEXT = "#64748b"
C_BORDER  = "#dde3ec"
C_SHADOW  = "#c8d0dc"        # color sombra para cards

# ── Textos ────────────────────────────────────────────────────────────────────
FOOTER_TEXT = "Ing. Héctor Ramón Martínez de la Hoya  |  Todos los derechos reservados"

# ── Cache de imagenes (evitar GC) ─────────────────────────────────────────────
_IMG_CACHE = {}


# ── Utilidades de persistencia ────────────────────────────────────────────────
def load_json(path, default):
    if os.path.exists(path):
        try:
            with open(path, "r") as f:
                return json.load(f)
        except Exception:
            pass
    return default


def save_json(path, data):
    with open(path, "w") as f:
        json.dump(data, f, indent=2)


# ── Carga de imagenes ────────────────────────────────────────────────────────
def _load_img(filename, size=None):
    """Carga imagen con PIL, reescala si size=(w,h). Cachea para evitar GC."""
    key = (filename, size)
    if key in _IMG_CACHE:
        return _IMG_CACHE[key]
    try:
        from PIL import Image, ImageTk
        path = os.path.join(IMAGES_DIR, filename)
        img  = Image.open(path).convert("RGBA")
        if size:
            img = img.resize(size, Image.LANCZOS)
        photo = ImageTk.PhotoImage(img)
        _IMG_CACHE[key] = photo
        return photo
    except Exception:
        return None


def _add_logo(parent, bg_color, size=(90, 60)):
    """Agrega logo_itd.png al widget parent (alineado a la derecha)."""
    photo = _load_img("logo_itd.png", size)
    if photo:
        lbl = tk.Label(parent, image=photo, bg=bg_color, bd=0)
        lbl.image = photo   # ref extra contra GC
        lbl.pack(side=tk.RIGHT, padx=14, pady=6)


def _add_footer(parent):
    """Footer con creditos, fijo al fondo."""
    footer = tk.Frame(parent, bg=C_HEADER, height=28)
    footer.pack(side=tk.BOTTOM, fill=tk.X)
    footer.pack_propagate(False)
    tk.Label(footer, text=FOOTER_TEXT,
             font=(_FONT, 8), fg="#94a3b8", bg=C_HEADER).pack(
        side=tk.RIGHT, padx=16, pady=5)


# ── Fuente por plataforma ─────────────────────────────────────────────────────
# Linux: "DejaVu Sans" tiene cobertura amplia de Unicode/simbolos
# Windows/Mac: Helvetica/Arial funcionan bien
import platform as _platform
_FONT = "DejaVu Sans" if _platform.system() == "Linux" else "Helvetica"


# ── Widget helpers ────────────────────────────────────────────────────────────
def label(parent, text, font_size=10, bold=False, color=C_TEXT, bg=C_BG, **kw):
    weight = "bold" if bold else "normal"
    return tk.Label(parent, text=text, font=(_FONT, font_size, weight),
                    fg=color, bg=bg, **kw)


def flat_btn(parent, text, command, bg=C_ACCENT, fg="white", font_size=10,
             padx=18, pady=7, **kw):
    return tk.Button(parent, text=text, command=command, bg=bg, fg=fg,
                     relief=tk.FLAT, font=(_FONT, font_size, "bold"),
                     padx=padx, pady=pady, cursor="hand2",
                     activebackground=bg, activeforeground=fg, **kw)


def card(parent, **kw):
    frame = tk.Frame(parent, bg=C_CARD, bd=0, relief=tk.FLAT,
                     highlightbackground=C_SHADOW, highlightthickness=2, **kw)
    return frame


# ═════════════════════════════════════════════════════════════════════════════
# PANTALLA: BIENVENIDA
# ═════════════════════════════════════════════════════════════════════════════
class WelcomeScreen(tk.Frame):
    def __init__(self, master, on_project_ready):
        super().__init__(master, bg=C_BG)
        self.on_project_ready = on_project_ready
        self.projects = load_json(PROJECTS_FILE, [])
        self._build()

    def _build(self):
        # Footer (pack BOTTOM antes del contenido)
        _add_footer(self)

        # Header
        HEADER_H = 86
        header = tk.Frame(self, bg=C_HEADER, height=HEADER_H)
        header.pack(fill=tk.X)
        header.pack_propagate(False)
        title_frame = tk.Frame(header, bg=C_HEADER)
        title_frame.pack(side=tk.LEFT, padx=24, pady=12)
        label(title_frame, "AptaDock", 20, bold=True, color="white",
              bg=C_HEADER).pack(anchor="w")
        label(title_frame, "Docking Tripartito de ARN", 9,
              color="#94a3b8", bg=C_HEADER).pack(anchor="w")
        _add_logo(header, C_HEADER, size=(130, 70))

        # Fondo decorativo (detras del contenido, entre header y footer)
        bg_photo = _load_img("fondo.png")
        if bg_photo:
            bg_lbl = tk.Label(self, image=bg_photo, bd=0, anchor="nw")
            bg_lbl.image = bg_photo
            bg_lbl.place(x=0, y=HEADER_H, relwidth=1, relheight=1)
            bg_lbl.lower()   # manda al fondo z-order

        # Contenido centrado
        center = tk.Frame(self, bg=C_BG)
        center.pack(expand=True)

        label(center, "Bienvenido", 22, bold=True, color=C_TEXT
              ).grid(row=0, column=0, columnspan=2, pady=(0, 4))
        label(center, "Crea un proyecto nuevo o retoma uno existente.",
              11, color=C_SUBTEXT).grid(row=1, column=0, columnspan=2, pady=(0, 30))

        # ── Card: Nuevo proyecto ──────────────────────────────────────────────
        new_card = card(center, padx=28, pady=24)
        new_card.grid(row=2, column=0, padx=14, sticky="n")

        label(new_card, "Nuevo Proyecto", 13, bold=True, bg=C_CARD
              ).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 16))

        label(new_card, "Nombre:", bg=C_CARD).grid(row=1, column=0, sticky="w", pady=4)
        self.name_var = tk.StringVar()
        tk.Entry(new_card, textvariable=self.name_var, width=30,
                 font=("Helvetica", 10)).grid(row=1, column=1, padx=(8, 0), pady=4)

        label(new_card, "Carpeta:", bg=C_CARD).grid(row=2, column=0, sticky="w", pady=4)
        folder_row = tk.Frame(new_card, bg=C_CARD)
        folder_row.grid(row=2, column=1, padx=(8, 0), pady=4)
        self.folder_var = tk.StringVar()
        tk.Entry(folder_row, textvariable=self.folder_var, width=22,
                 state="readonly", font=("Helvetica", 10)).pack(side=tk.LEFT)
        flat_btn(folder_row, "...", self._pick_folder, bg=C_HEADER,
                 font_size=9, padx=8, pady=4).pack(side=tk.LEFT, padx=(6, 0))

        flat_btn(new_card, "Crear Proyecto", self._create_project,
                 bg=C_ACCENT).grid(row=3, column=0, columnspan=2, pady=(20, 0))

        # ── Divisor ────────────────────────────────────────────────────────────
        tk.Frame(center, bg=C_BORDER, width=2).grid(
            row=2, column=1, padx=0, pady=0, sticky="ns", rowspan=2)

        # ── Card: Proyectos recientes ─────────────────────────────────────────
        rec_card = card(center, padx=28, pady=24)
        rec_card.grid(row=2, column=2, padx=14, sticky="n")

        # Encabezado con boton "Abrir proyecto"
        rec_header = tk.Frame(rec_card, bg=C_CARD)
        rec_header.pack(fill=tk.X, pady=(0, 12))
        label(rec_header, "Proyectos Recientes", 13, bold=True,
              bg=C_CARD).pack(side=tk.LEFT)
        flat_btn(rec_header, "+ Abrir carpeta", self._open_existing_project,
                 bg="#334155", font_size=8, padx=8, pady=3).pack(side=tk.RIGHT)

        if not self.projects:
            label(rec_card, "No hay proyectos guardados.",
                  color=C_SUBTEXT, bg=C_CARD).pack()
        else:
            list_frame = tk.Frame(rec_card, bg=C_CARD)
            list_frame.pack(fill=tk.BOTH)
            for proj in reversed(self.projects[-8:]):
                self._project_row(list_frame, proj)

    def _project_row(self, parent, proj):
        row = tk.Frame(parent, bg=C_CARD)
        row.pack(fill=tk.X, pady=3)

        # Columna de texto (clickeable para abrir)
        info = tk.Frame(row, bg=C_CARD, cursor="hand2")
        info.pack(side=tk.LEFT, fill=tk.X, expand=True)
        label(info, proj["name"], 10, bold=True, bg=C_CARD,
              color=C_ACCENT).pack(anchor="w")
        label(info, proj["path"], 8, color=C_SUBTEXT, bg=C_CARD
              ).pack(anchor="w")

        # Boton eliminar
        tk.Button(
            row, text="✕", font=("Helvetica", 9), bg=C_CARD, fg="#ef4444",
            relief=tk.FLAT, cursor="hand2", padx=6,
            activebackground="#fef2f2", activeforeground="#ef4444",
            command=lambda p=proj: self._delete_project(p),
        ).pack(side=tk.RIGHT, padx=(4, 0))

        ttk.Separator(parent, orient="horizontal").pack(fill=tk.X, pady=2)

        info.bind("<Button-1>", lambda e, p=proj: self._load_project(p))
        for child in info.winfo_children():
            child.bind("<Button-1>", lambda e, p=proj: self._load_project(p))

    def _pick_folder(self):
        path = filedialog.askdirectory(title="Selecciona carpeta del proyecto")
        if path:
            self.folder_var.set(path)

    def _create_project(self):
        name = self.name_var.get().strip()
        folder = self.folder_var.get().strip()
        if not name:
            messagebox.showwarning("Falta nombre", "Por favor ingresa un nombre para el proyecto.")
            return
        if not folder:
            messagebox.showwarning("Falta carpeta", "Por favor selecciona una carpeta.")
            return

        project_path = os.path.join(folder, name)
        os.makedirs(os.path.join(project_path, "Data"), exist_ok=True)

        proj = {"name": name, "path": project_path}
        self.projects = [p for p in self.projects if p["path"] != project_path]
        self.projects.append(proj)
        save_json(PROJECTS_FILE, self.projects)

        self.on_project_ready(proj, is_new=True)

    def _load_project(self, proj):
        if not os.path.isdir(proj["path"]):
            messagebox.showerror("Proyecto no encontrado",
                                 f"La carpeta no existe:\n{proj['path']}")
            return
        os.makedirs(os.path.join(proj["path"], "Data"), exist_ok=True)
        self.on_project_ready(proj, is_new=False)

    def _delete_project(self, proj):
        resp = messagebox.askyesno(
            "Eliminar proyecto",
            f"¿Eliminar '{proj['name']}' de la lista?\n\n"
            f"Esto solo lo quita de los recientes.\n"
            f"Los archivos en disco NO se borran.",
            icon="warning",
        )
        if not resp:
            return
        self.projects = [p for p in self.projects if p["path"] != proj["path"]]
        save_json(PROJECTS_FILE, self.projects)
        self._rebuild()

    def _open_existing_project(self):
        """Permite abrir una carpeta de proyecto existente (de otro equipo o
        que fue eliminada de la lista) y la agrega a Proyectos Recientes."""
        path = filedialog.askdirectory(
            title="Selecciona la carpeta del proyecto existente"
        )
        if not path:
            return

        # Validar que tenga al menos la carpeta Data (estructura minima)
        data_dir = os.path.join(path, "Data")
        if not os.path.isdir(data_dir):
            respuesta = messagebox.askyesno(
                "Carpeta sin estructura",
                f"La carpeta seleccionada no tiene una subcarpeta 'Data'.\n\n"
                f"¿Deseas agregarla de todas formas?\n"
                f"(Se creara la carpeta Data automaticamente)",
            )
            if not respuesta:
                return
            os.makedirs(data_dir, exist_ok=True)

        # Usar el nombre de la carpeta como nombre del proyecto
        name = os.path.basename(path)

        # Si ya esta en la lista, solo abrirlo directamente
        ya_existe = next((p for p in self.projects if p["path"] == path), None)
        if ya_existe:
            messagebox.showinfo(
                "Proyecto encontrado",
                f"'{name}' ya estaba en la lista.\nAbriendo...",
            )
            self.on_project_ready(ya_existe, is_new=False)
            return

        # Agregar a la lista y abrir
        proj = {"name": name, "path": path}
        self.projects = [p for p in self.projects if p["path"] != path]
        self.projects.append(proj)
        save_json(PROJECTS_FILE, self.projects)

        messagebox.showinfo(
            "Proyecto agregado",
            f"'{name}' se agrego a Proyectos Recientes.",
        )
        self.on_project_ready(proj, is_new=False)

    def _rebuild(self):
        """Reconstruye la pantalla de bienvenida en su lugar."""
        for w in self.winfo_children():
            w.destroy()
        self._build()


# ═════════════════════════════════════════════════════════════════════════════
# PANTALLA: DASHBOARD PRINCIPAL
# ═════════════════════════════════════════════════════════════════════════════
class DashboardScreen(tk.Frame):
    def __init__(self, master, project, on_back, config_data):
        super().__init__(master, bg=C_BG)
        self.project = project
        self.on_back = on_back
        self.config_data = config_data
        # Datos persistentes del proyecto
        self._state = self._load_state()
        # Estado de pasos: se detecta desde los archivos existentes
        self.steps_done = self._detect_steps_done()
        self._build()

    def _build(self):
        # Footer (pack BOTTOM antes del contenido)
        _add_footer(self)

        # ── Header ─────────────────────────────────────────────────────────────
        header = tk.Frame(self, bg=C_HEADER, height=80)
        header.pack(fill=tk.X)
        header.pack_propagate(False)

        left = tk.Frame(header, bg=C_HEADER)
        left.pack(side=tk.LEFT, padx=20, pady=10)
        label(left, "AptaDock", 15, bold=True, color="white",
              bg=C_HEADER).pack(anchor="w")
        label(left, f"Proyecto: {self.project['name']}", 9,
              color="#94a3b8", bg=C_HEADER).pack(anchor="w")

        right = tk.Frame(header, bg=C_HEADER)
        right.pack(side=tk.RIGHT, padx=16)
        _add_logo(right, C_HEADER, size=(120, 60))
        flat_btn(right, "Configuracion", self._open_config,
                 bg="#334155", font_size=9, padx=12, pady=6).pack(side=tk.RIGHT, padx=4)
        flat_btn(right, "Cambiar Proyecto", self.on_back,
                 bg="#334155", font_size=9, padx=12, pady=6).pack(side=tk.RIGHT, padx=4)
        self._deps_btn = flat_btn(right, "Dependencias", self._open_deps,
                 bg="#334155", font_size=9, padx=12, pady=6)
        self._deps_btn.pack(side=tk.RIGHT, padx=4)

        # ── Subtitulo (dinamico) ───────────────────────────────────────────────
        self._sub_frame = tk.Frame(self, bg=C_BG)
        self._sub_frame.pack(fill=tk.X, padx=32, pady=(28, 8))

        # ── Grid de tarjetas (con scroll) ─────────────────────────────────────
        wrapper = tk.Frame(self, bg=C_BG)
        wrapper.pack(fill=tk.BOTH, expand=True)

        canvas = tk.Canvas(wrapper, bg=C_BG, highlightthickness=0)
        scrollbar = ttk.Scrollbar(wrapper, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=scrollbar.set)

        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.grid_frame = tk.Frame(canvas, bg=C_BG)
        self._canvas_window = canvas.create_window((0, 0), window=self.grid_frame, anchor="nw")

        def _on_frame_configure(e):
            canvas.configure(scrollregion=canvas.bbox("all"))

        def _on_canvas_configure(e):
            canvas.itemconfig(self._canvas_window, width=e.width)

        def _on_mousewheel(e):
            canvas.yview_scroll(int(-1 * (e.delta / 120)), "units")

        self.grid_frame.bind("<Configure>", _on_frame_configure)
        canvas.bind("<Configure>", _on_canvas_configure)
        canvas.bind_all("<MouseWheel>", _on_mousewheel)
        canvas.bind_all("<Button-4>", lambda e: canvas.yview_scroll(-1, "units"))
        canvas.bind_all("<Button-5>", lambda e: canvas.yview_scroll(1, "units"))

        # Vista activa: "main" | "aptameros" | "simuladores"
        self._view = "main"
        self._render_steps()

    # ── Subtitulo + boton Volver ───────────────────────────────────────────────
    def _set_sub_header(self, titulo, desc, show_back=False):
        for w in self._sub_frame.winfo_children():
            w.destroy()
        row = tk.Frame(self._sub_frame, bg=C_BG)
        row.pack(fill=tk.X)
        if show_back:
            flat_btn(row, "← Volver", self._go_main,
                     bg="#334155", font_size=9, padx=10, pady=4).pack(side=tk.LEFT, padx=(0, 16))
        label(row, titulo, 16, bold=True, bg=C_BG).pack(side=tk.LEFT, anchor="w")
        label(self._sub_frame, desc, 10, color=C_SUBTEXT).pack(anchor="w")

    def _go_main(self):
        self._view = "main"
        self._render_steps()

    def _render_steps(self):
        for w in self.grid_frame.winfo_children():
            w.destroy()

        if self._view == "main":
            self._render_main_menu()
        elif self._view == "aptameros":
            self._render_aptameros_menu()
        elif self._view == "simuladores":
            self._render_simuladores_menu()

    # ── Vista: Menu Principal ──────────────────────────────────────────────────
    def _render_main_menu(self):
        self._set_sub_header(
            "Menu Principal",
            "Selecciona un modulo para continuar.",
            show_back=False,
        )
        enzima = self._state.get("enzyme_name")
        enzima_desc = (f"Enzima: {enzima}" if enzima
                       else "Selecciona el archivo .pdb de tu enzima objetivo.")
        step1 = {
            "num": 1,
            "title": "Proyecto + Enzima",
            "desc": enzima_desc,
            "icon": "✓" if enzima else "⬡",
            "action": self._open_elegir_enzima,
            "btn_label": "Cambiar enzima" if enzima else "Elegir Enzima",
            "force_show_btn": True,
        }
        done1 = self.steps_done.get(1, False)
        self._step_card(self.grid_frame, step1, done1, unlocked=True, row=0, col=0)

        # Contar pasos completados en cada submodulo para el resumen
        apt_steps  = list(range(2, 11))   # pasos 2-10
        apt_done   = sum(1 for n in apt_steps if self.steps_done.get(n, False))

        self._submenu_card(
            self.grid_frame,
            titulo="Procesamiento de Aptameros",
            desc="Generacion, filtrado, envio y\nlimpieza de aptameros 3D.",
            icon="⬡",
            progreso=f"{apt_done}/{len(apt_steps)} pasos completados",
            action=lambda: self._go_view("aptameros"),
            row=0, col=1,
        )
        sim_steps = [11, 12, 13]
        sim_done  = sum(1 for n in sim_steps if self.steps_done.get(n, False))
        self._submenu_card(
            self.grid_frame,
            titulo="Simuladores de Acoplamiento",
            desc="Docking molecular entre\naptameros y enzima objetivo.",
            icon="⚙",
            progreso=f"{sim_done}/{len(sim_steps)} pasos completados",
            action=lambda: self._go_view("simuladores"),
            row=0, col=2,
        )

        for c in range(4):
            self.grid_frame.columnconfigure(c, weight=1)

    # ── Vista: Procesamiento de Aptameros (pasos 2-10) ─────────────────────────
    def _render_aptameros_menu(self):
        self._set_sub_header(
            "Procesamiento de Aptameros",
            "Generacion, filtrado, envio a RNA Composer y limpieza de estructuras 3D.",
            show_back=True,
        )
        steps = [
            {
                "num": 2,
                "title": "Generar Aptameros",
                "desc": "Genera secuencias aleatorias de ARN\ny las guarda en CSV y FASTA.",
                "icon": "⬡",
                "action": self._open_generar_aptameros,
            },
            {
                "num": 3,
                "title": "Filtrado Termodinamico",
                "desc": "Calcula estructura secundaria y\nenergia libre (dG) con RNAfold.",
                "icon": "⟁",
                "action": self._open_filtrado_termodinamico,
            },
            {
                "num": 4,
                "title": "Filtrado por dG",
                "desc": "Selecciona los N aptameros\ncon menor energia libre (dG).",
                "icon": "▽",
                "action": self._open_filtrado_dg,
            },
            {
                "num": 5,
                "title": "Calcular G-Score",
                "desc": "Detecta potencial de cuadruplex G\nen cada aptamero filtrado.",
                "icon": "G",
                "action": self._open_gscore,
            },
            {
                "num": 6,
                "title": "Lista RNA Composer",
                "desc": "Genera el archivo batch .txt\nlisto para subir a RNA Composer.",
                "icon": "↗",
                "action": self._open_rna_composer_list,
            },
            {
                "num": 7,
                "title": "Limpiar RNA Composer",
                "desc": "Elimina todos los archivos del workspace. Opcional.",
                "icon": "⚠",
                "action": self._open_limpiar_rna_composer,
                "btn_label": "Limpiar cuenta",
                "force_show_btn": True,
                "optional": True,
            },
            {
                "num": 8,
                "title": "Enviar a RNA Composer",
                "desc": "Envia los lotes al servidor de RNA Composer.",
                "icon": "▶",
                "action": self._open_enviar_rna_composer,
                "requires": 6,
            },
            {
                "num": 9,
                "title": "Descargar resultados",
                "desc": "Descarga los archivos .pdb\ndel workspace de RNA Composer.",
                "icon": "↓",
                "action": self._open_descargar_rna_composer,
                "requires": 8,
            },
            {
                "num": 10,
                "title": "Limpiar Enzima y Aptameros",
                "desc": "Limpia los PDB: cadena, HETATM\ny renombrado de residuos.",
                "icon": "✦",
                "action": self._open_limpiar_pdb,
                "requires": 9,
                "force_show_btn": True,
                "btn_label": "Re-ejecutar" if self.steps_done.get(10) else "Iniciar",
            },
        ]
        cols = 4
        for idx, step in enumerate(steps):
            row, col = divmod(idx, cols)
            done     = self.steps_done.get(step["num"], False)
            optional = step.get("optional", False)
            req      = step.get("requires", step["num"] - 1)
            prev_done = step["num"] == 2 or optional or self.steps_done.get(req, False)
            unlocked  = prev_done and step["action"] is not None
            self._step_card(self.grid_frame, step, done, unlocked, row, col)
        for c in range(cols):
            self.grid_frame.columnconfigure(c, weight=1)

    # ── Vista: Simuladores de Acoplamiento ─────────────────────────────────────
    def _render_simuladores_menu(self):
        self._set_sub_header(
            "Simuladores de Acoplamiento",
            "Herramientas de docking molecular entre aptameros y enzima objetivo.",
            show_back=True,
        )
        # Pasos 11, 12, 13 requieren paso 10 pero son independientes entre si
        paso10 = self.steps_done.get(10, False)
        steps = [
            {
                "num": 11,
                "title": "ITD DOCK",
                "desc": "Docking FFT+GPU de aptameros\nvs enzima. Checkpoint incluido.",
                "icon": "⚙",
                "action": self._open_itd_dock,
            },
            {
                "num": 12,
                "title": "HDOCK",
                "desc": "Docking con HDOCK (solo Linux).\nCheckpoint incluido.",
                "icon": "H",
                "action": self._open_hdock,
            },
            {
                "num": 13,
                "title": "HADDOCK3",
                "desc": "Docking dirigido por restricciones\n(AIR). Checkpoint incluido.",
                "icon": "H3",
                "action": self._open_haddock3,
            },
        ]
        cols = 4
        for idx, step in enumerate(steps):
            row, col = divmod(idx, cols)
            done     = self.steps_done.get(step["num"], False)
            unlocked = paso10 and step["action"] is not None
            self._step_card(self.grid_frame, step, done, unlocked, row, col)
        for c in range(cols):
            self.grid_frame.columnconfigure(c, weight=1)

    # ── Helpers de navegacion ──────────────────────────────────────────────────
    def _go_view(self, view):
        self._view = view
        self._render_steps()

    def _step_card(self, parent, step, done, unlocked, row, col):
        c = card(parent, padx=16, pady=16)
        c.grid(row=row, column=col, padx=8, pady=8, sticky="nsew")

        force_btn = step.get("force_show_btn", False)

        # Color de estado
        if done:
            icon_bg, icon_fg = "#dcfce7", C_SUCCESS
            title_color = C_SUCCESS
            desc_color = C_SUBTEXT
        elif unlocked or force_btn:
            icon_bg, icon_fg = "#dbeafe", C_ACCENT
            title_color = C_ACCENT
            desc_color = C_SUBTEXT
        else:
            icon_bg, icon_fg = C_BORDER, C_DISABLED
            title_color = C_DISABLED
            desc_color = C_DISABLED

        # Fila superior: icono + numero + tacha (solo si completado y sin force_btn)
        top_row = tk.Frame(c, bg=C_CARD)
        top_row.pack(fill=tk.X, anchor="w")
        tk.Label(top_row, text=step["icon"], bg=icon_bg, fg=icon_fg,
                 font=("Helvetica", 13, "bold"),
                 width=3, padx=4, pady=2, relief=tk.FLAT).pack(side=tk.LEFT)

        if done and not force_btn:
            tk.Button(
                top_row, text="✕", font=(_FONT, 8), bg=C_CARD, fg="#ef4444",
                relief=tk.FLAT, cursor="hand2", padx=4, pady=0, bd=0,
                activebackground="#fef2f2", activeforeground="#ef4444",
                command=lambda n=step["num"]: self._unmark_step_done(n),
            ).pack(side=tk.RIGHT, padx=(0, 2))

        label(top_row, f"Paso {step['num']}", 8, color="#94a3b8",
              bg=C_CARD).pack(side=tk.RIGHT, padx=(0, 2))

        label(c, step["title"], 11, bold=True, color=title_color,
              bg=C_CARD).pack(anchor="w", pady=(8, 2))
        label(c, step["desc"], 8, color=desc_color,
              bg=C_CARD, justify=tk.LEFT, wraplength=160).pack(anchor="w")

        # Boton / estado
        if force_btn and step["action"]:
            btn_label = step.get("btn_label", "Iniciar")
            btn_bg = "#334155" if done else C_ACCENT
            flat_btn(c, btn_label, step["action"],
                     bg=btn_bg, font_size=8, padx=8, pady=3).pack(anchor="w", pady=(10, 0))
        elif unlocked and not done:
            flat_btn(c, "Iniciar", step["action"],
                     bg=C_ACCENT, font_size=8, padx=8, pady=3).pack(anchor="w", pady=(10, 0))
        elif done:
            label(c, "Completado", 8, color=C_SUCCESS, bold=True,
                  bg=C_CARD).pack(anchor="w", pady=(8, 0))

    def _submenu_card(self, parent, titulo, desc, icon, progreso, action, row, col):
        """Tarjeta grande de submenu — lleva al usuario a una sub-vista."""
        c = card(parent, padx=20, pady=20)
        c.grid(row=row, column=col, padx=8, pady=8, sticky="nsew")

        top_row = tk.Frame(c, bg=C_CARD)
        top_row.pack(fill=tk.X, anchor="w")
        tk.Label(top_row, text=icon, bg="#ede9fe", fg="#7c3aed",
                 font=("Helvetica", 14, "bold"),
                 width=3, padx=4, pady=2, relief=tk.FLAT).pack(side=tk.LEFT)

        label(c, titulo, 12, bold=True, color="#7c3aed",
              bg=C_CARD).pack(anchor="w", pady=(10, 2))
        label(c, desc, 9, color=C_SUBTEXT,
              bg=C_CARD, justify=tk.LEFT, wraplength=170).pack(anchor="w")
        label(c, progreso, 8, color=C_SUBTEXT,
              bg=C_CARD, bold=True).pack(anchor="w", pady=(6, 0))

        flat_btn(c, "Abrir →", action,
                 bg="#7c3aed", font_size=8, padx=10, pady=3).pack(anchor="w", pady=(10, 0))

    # ── Generar Aptameros ──────────────────────────────────────────────────────
    def _open_generar_aptameros(self):
        AptamerosDialog(self, self.project["path"], self._on_aptameros_done)

    def _on_aptameros_done(self):
        self._mark_step_done(2)

    def _mark_step_done(self, num):
        """Guarda el paso como completado en estado persistente y refresca."""
        completed = self._state.get("completed_steps", [])
        if num not in completed:
            completed.append(num)
        self._state["completed_steps"] = completed
        self._save_state()
        self.steps_done[num] = True
        self._render_steps()

    def _unmark_step_done(self, num):
        """Desbloquea un paso y en cascada todos los que dependen de el."""
        # Calcular que pasos se van a resetear
        if num <= 10:
            # Cadena secuencial 2-10 + simuladores dependen de 10
            cascade = [n for n in range(num, 14) if n != 1]
        else:
            # Pasos 11/12/13 son independientes entre si
            cascade = [num]

        cascade_str = ", ".join(str(n) for n in cascade)
        resp = messagebox.askyesno(
            "Desbloquear paso",
            f"¿Desbloquear el Paso {num}?\n\n"
            f"Los siguientes pasos tambien se resetearan:\n"
            f"Pasos: {cascade_str}\n\n"
            "Cada paso debera ejecutarse de nuevo en orden.\n\n"
            "ADVERTENCIA: Asegurate de que esto es lo que deseas.\n"
            "Si el cambio que necesitas hacer es mayor (nueva enzima,\n"
            "nuevos parametros desde cero), se recomienda crear un\n"
            "proyecto nuevo en lugar de reutilizar este.",
            icon="warning",
        )
        if not resp:
            return

        completed = self._state.get("completed_steps", [])
        self._state["completed_steps"] = [n for n in completed if n not in cascade]
        self._save_state()
        for n in cascade:
            self.steps_done[n] = False
        self._render_steps()

    # ── Filtrado Termodinamico ─────────────────────────────────────────────────
    def _open_filtrado_termodinamico(self):
        data_dir = os.path.join(self.project["path"], "Data")
        fasta_path = os.path.join(data_dir, "aptameros.fasta")
        if not os.path.exists(fasta_path):
            messagebox.showerror(
                "Archivo no encontrado",
                "No se encontro aptameros.fasta.\nCompleta primero el Paso 2.",
            )
            return
        FiltradoDialog(self, data_dir, self._on_filtrado_done)

    def _on_filtrado_done(self):
        self._mark_step_done(3)

    # ── Filtrado por dG ───────────────────────────────────────────────────────
    def _open_filtrado_dg(self):
        data_dir = os.path.join(self.project["path"], "Data")
        csv_path = os.path.join(data_dir, "aptameros_con_estructura.csv")
        if not os.path.exists(csv_path):
            messagebox.showerror(
                "Archivo no encontrado",
                "No se encontro aptameros_con_estructura.csv.\nCompleta primero el Paso 3.",
            )
            return
        FiltradoDGDialog(self, data_dir, self._on_filtrado_dg_done)

    def _on_filtrado_dg_done(self):
        self._mark_step_done(4)

    # ── G-Score ────────────────────────────────────────────────────────────────
    def _open_gscore(self):
        data_dir = os.path.join(self.project["path"], "Data")
        csv_in = encontrar_csv_filtrado(data_dir)
        if not csv_in:
            messagebox.showerror(
                "Archivo no encontrado",
                "No se encontro ningun archivo aptameros_filtrados*.csv.\n"
                "Completa primero el Paso 4.",
            )
            return
        GScoreDialog(self, data_dir, csv_in, self._on_gscore_done)

    def _on_gscore_done(self):
        self._mark_step_done(5)

    # ── Lista RNA Composer ─────────────────────────────────────────────────────
    def _open_rna_composer_list(self):
        data_dir = os.path.join(self.project["path"], "Data")
        csv_in   = os.path.join(data_dir, "aptameros_con_gscore.csv")
        if not os.path.exists(csv_in):
            messagebox.showerror(
                "Archivo no encontrado",
                "No se encontro aptameros_con_gscore.csv.\nCompleta primero el Paso 5.",
            )
            return
        RNAComposerListDialog(self, data_dir, csv_in, self._on_rna_composer_list_done)

    def _on_rna_composer_list_done(self):
        self._mark_step_done(6)

    # ── Limpiar RNA Composer ───────────────────────────────────────────────────
    def _open_limpiar_rna_composer(self):
        user = self.config_data.get("rna_user", "").strip()
        pw   = self.config_data.get("rna_password", "").strip()
        if not user or not pw:
            messagebox.showwarning(
                "Credenciales no configuradas",
                "Configura tu usuario y contrasena de RNA Composer\n"
                "en el menu de Configuracion antes de continuar.",
            )
            return
        LimpiarRNAComposerDialog(self, user, pw, self._on_limpiar_rna_composer_done)

    def _on_limpiar_rna_composer_done(self):
        self._state["rna_composer_limpiado"] = True
        self._mark_step_done(7)

    # ── Enviar a RNA Composer ──────────────────────────────────────────────────
    def _open_enviar_rna_composer(self):
        user = self.config_data.get("rna_user", "").strip()
        pw   = self.config_data.get("rna_password", "").strip()
        if not user or not pw:
            messagebox.showwarning(
                "Credenciales no configuradas",
                "Configura tu usuario y contrasena de RNA Composer\n"
                "en el menu de Configuracion antes de continuar.",
            )
            return
        data_dir = os.path.join(self.project["path"], "Data")
        txt_path = os.path.join(data_dir, "aptamers_batch_input.txt")
        if not os.path.exists(txt_path):
            messagebox.showerror(
                "Archivo no encontrado",
                "No se encontro aptamers_batch_input.txt.\nCompleta primero el Paso 6.",
            )
            return
        EnviarRNAComposerDialog(self, user, pw, txt_path, self._on_enviar_rna_composer_done)

    def _on_enviar_rna_composer_done(self):
        self._state["rna_composer_enviado"] = True
        self._mark_step_done(8)

    # ── Descargar desde RNA Composer ───────────────────────────────────────────
    def _open_descargar_rna_composer(self):
        user = self.config_data.get("rna_user", "").strip()
        pw   = self.config_data.get("rna_password", "").strip()
        if not user or not pw:
            messagebox.showwarning(
                "Credenciales no configuradas",
                "Configura tu usuario y contrasena de RNA Composer\n"
                "en el menu de Configuracion antes de continuar.",
            )
            return
        download_dir = os.path.join(self.project["path"], "Data", "Descargas")
        DescargarRNAComposerDialog(self, user, pw, download_dir,
                                   self._on_descargar_rna_composer_done)

    def _on_descargar_rna_composer_done(self):
        self._mark_step_done(9)

    # ── Limpiar Enzima y Aptameros ─────────────────────────────────────────────
    def _open_limpiar_pdb(self):
        enzyme_file = self._state.get("enzyme_file", "")
        enzyme_name = self._state.get("enzyme_name", "")

        if not enzyme_file or not os.path.exists(enzyme_file):
            messagebox.showwarning(
                "Enzima no encontrada",
                "No se encontro el archivo .pdb de la enzima.\n"
                "Asegurate de haber completado el Paso 1 (Elegir Enzima).",
            )
            return

        aptamer_dir = os.path.join(self.project["path"], "Data", "aptamers")
        if not os.path.isdir(aptamer_dir) or not any(
            f.lower().endswith(".pdb") for f in os.listdir(aptamer_dir)
        ):
            messagebox.showwarning(
                "Aptameros no encontrados",
                "No se encontraron archivos .pdb en Data/aptamers.\n"
                "Asegurate de haber completado el Paso 9 (Descargar resultados).",
            )
            return

        # Ruta del archivo limpio: mismo directorio que _raw, nombre _clean
        enzima_clean = enzyme_file.replace("_raw.pdb", "_clean.pdb")
        aptamer_out  = os.path.join(self.project["path"], "Data", "aptamers_limpios")

        LimpiarPDBDialog(
            self,
            enzyme_raw=enzyme_file,
            enzyme_clean=enzima_clean,
            enzyme_name=enzyme_name,
            aptamer_dir=aptamer_dir,
            aptamer_out_dir=aptamer_out,
            on_done=self._on_limpiar_pdb_done,
        )

    def _on_limpiar_pdb_done(self):
        self._mark_step_done(10)

    # ── ITD DOCK ───────────────────────────────────────────────────────────────
    def _open_itd_dock(self):
        enzyme_file = self._state.get("enzyme_file", "")
        enzyme_name = self._state.get("enzyme_name", "")

        if not enzyme_file or not os.path.exists(enzyme_file):
            messagebox.showwarning(
                "Enzima no encontrada",
                "No se encontro el archivo .pdb de la enzima.\n"
                "Completa el Paso 1 (Elegir Enzima).",
            )
            return

        enzyme_clean = enzyme_file.replace("_raw.pdb", "_clean.pdb")
        if not os.path.exists(enzyme_clean):
            messagebox.showwarning(
                "Enzima limpia no encontrada",
                f"No se encontro el archivo limpio:\n{enzyme_clean}\n\n"
                "Completa el Paso 10 (Limpiar Enzima y Aptameros).",
            )
            return

        aptamers_dir = os.path.join(self.project["path"], "Data", "aptamers_limpios")
        if not os.path.isdir(aptamers_dir) or not any(
            f.lower().endswith(".pdb") for f in os.listdir(aptamers_dir)
        ):
            messagebox.showwarning(
                "Aptameros limpios no encontrados",
                "No hay .pdb en Data/aptamers_limpios.\n"
                "Completa el Paso 10 (Limpiar Enzima y Aptameros).",
            )
            return

        csv_input = os.path.join(self.project["path"], "Data", "aptameros_con_gscore.csv")
        if not os.path.exists(csv_input):
            messagebox.showwarning(
                "CSV no encontrado",
                f"No se encontro:\n{csv_input}\n\n"
                "Completa el Paso 5 (Calcular G-Score).",
            )
            return

        output_dir = os.path.join(self.project["path"], "Resultados", "ITD_DOCK")

        ITDDockDialog(
            self,
            enzyme_clean=enzyme_clean,
            enzyme_name=enzyme_name,
            aptamers_dir=aptamers_dir,
            csv_input=csv_input,
            output_dir=output_dir,
            on_done=self._on_itd_dock_done,
        )

    def _on_itd_dock_done(self):
        self._mark_step_done(11)

    # ── HDOCK ──────────────────────────────────────────────────────────────────
    def _open_hdock(self):
        if os.name == "nt":
            messagebox.showwarning(
                "Solo Linux",
                "HDOCK requiere Linux.\nEste paso no esta disponible en Windows.",
            )
            return

        enzyme_file = self._state.get("enzyme_file", "")
        enzyme_name = self._state.get("enzyme_name", "")
        if not enzyme_file or not os.path.exists(enzyme_file):
            messagebox.showwarning("Enzima no encontrada",
                                   "Completa el Paso 1 (Elegir Enzima).")
            return

        enzyme_clean = enzyme_file.replace("_raw.pdb", "_clean.pdb")
        if not os.path.exists(enzyme_clean):
            messagebox.showwarning("Enzima limpia no encontrada",
                                   "Completa el Paso 10 (Limpiar Enzima y Aptameros).")
            return

        aptamers_dir = os.path.join(self.project["path"], "Data", "aptamers_limpios")
        if not os.path.isdir(aptamers_dir) or not any(
            f.lower().endswith(".pdb") for f in os.listdir(aptamers_dir)
        ):
            messagebox.showwarning("Aptameros no encontrados",
                                   "Completa el Paso 10 (Limpiar Enzima y Aptameros).")
            return

        output_dir = os.path.join(self.project["path"], "Resultados", "HDOCK")

        HDockDialog(
            self,
            enzyme_clean=enzyme_clean,
            enzyme_name=enzyme_name,
            aptamers_dir=aptamers_dir,
            output_dir=output_dir,
            on_done=self._on_hdock_done,
        )

    def _on_hdock_done(self):
        self._mark_step_done(12)

    # ── HADDOCK3 ───────────────────────────────────────────────────────────────
    def _open_haddock3(self):
        if os.name == "nt":
            messagebox.showwarning(
                "Solo Linux",
                "HADDOCK3 requiere Linux.\nEste paso no esta disponible en Windows.",
            )
            return

        enzyme_file = self._state.get("enzyme_file", "")
        enzyme_name = self._state.get("enzyme_name", "")
        if not enzyme_file or not os.path.exists(enzyme_file):
            messagebox.showwarning("Enzima no encontrada",
                                   "Completa el Paso 1 (Elegir Enzima).")
            return

        enzyme_clean = enzyme_file.replace("_raw.pdb", "_clean.pdb")
        if not os.path.exists(enzyme_clean):
            messagebox.showwarning("Enzima limpia no encontrada",
                                   "Completa el Paso 10 (Limpiar Enzima y Aptameros).")
            return

        aptamers_dir = os.path.join(self.project["path"], "Data", "aptamers_limpios")
        if not os.path.isdir(aptamers_dir) or not any(
            f.lower().endswith(".pdb") for f in os.listdir(aptamers_dir)
        ):
            messagebox.showwarning("Aptameros no encontrados",
                                   "Completa el Paso 10 (Limpiar Enzima y Aptameros).")
            return

        output_dir = os.path.join(self.project["path"], "Resultados", "HADDOCK3")

        Haddock3Dialog(
            self,
            enzyme_clean=enzyme_clean,
            enzyme_name=enzyme_name,
            aptamers_dir=aptamers_dir,
            output_dir=output_dir,
            on_done=self._on_haddock3_done,
        )

    def _on_haddock3_done(self):
        self._mark_step_done(13)

    # ── Elegir Enzima ──────────────────────────────────────────────────────────
    def _open_elegir_enzima(self):
        # Pasar la ruta de la enzima actual para que pueda borrarse al cambiar
        current_file = self._state.get("enzyme_file", "")
        EnzimaDialog(self, self.project["path"], self._on_enzima_selected,
                     current_enzyme_file=current_file)

    def _on_enzima_selected(self, enzyme_name, enzyme_file):
        self._state["enzyme_name"] = enzyme_name
        self._state["enzyme_file"] = enzyme_file
        self._save_state()
        self.steps_done[1] = True
        self._render_steps()

    # ── Estado del proyecto ────────────────────────────────────────────────────
    def _state_path(self):
        return os.path.join(self.project["path"], ".rna_state.json")

    def _load_state(self):
        return load_json(self._state_path(), {})

    def _save_state(self):
        save_json(self._state_path(), self._state)

    def _detect_steps_done(self):
        """
        Fuente de verdad: lista 'completed_steps' en .rna_state.json.
        Solo se marca un paso como completo cuando el usuario lo termina
        correctamente — nunca por la mera existencia de archivos intermedios.

        Fallback para proyectos creados antes de esta version: si
        'completed_steps' no existe aun, se usa deteccion por archivos
        SOLO para pasos que no pueden quedar a medias (2, 6).
        Los pasos que pueden interrumpirse (3, 4, 5) ya NO se deducen
        de archivos para evitar falsos positivos.
        """
        import glob as _glob

        data_dir   = os.path.join(self.project["path"], "Data")
        completed  = set(self._state.get("completed_steps", []))
        has_state  = "completed_steps" in self._state
        done       = {1: True}

        # ── Pasos con flag persistido ──────────────────────────────────────────
        for num in completed:
            done[num] = True

        # ── Flags legacy del estado ────────────────────────────────────────────
        if self._state.get("rna_composer_limpiado"):
            done[7] = True
        if self._state.get("rna_composer_enviado"):
            done[8] = True

        # ── Fallback por archivos (solo si aun no hay estado guardado) ─────────
        # Aplica unicamente a pasos atomicos que no pueden quedar a medias.
        if not has_state:
            def existe_con_datos(path, min_lineas=2):
                if not os.path.exists(path):
                    return False
                try:
                    with open(path, encoding="utf-8", errors="ignore") as f:
                        for i, _ in enumerate(f, 1):
                            if i >= min_lineas:
                                return True
                except Exception:
                    pass
                return False

            # Paso 2 — archivos generados de golpe, no pueden quedar a medias
            if (existe_con_datos(os.path.join(data_dir, "aptameros.fasta")) and
                    existe_con_datos(os.path.join(data_dir, "aptameros.csv"))):
                done[2] = True

            # Paso 6 — txt generado de golpe
            if os.path.exists(os.path.join(data_dir, "aptamers_batch_input.txt")):
                done[6] = True

            # Pasos 3, 4, 5 NO se deducen de archivos: pueden estar incompletos.

        return done

    # ── Dependencias ───────────────────────────────────────────────────────────
    def _open_deps(self):
        DepsDialog(self, on_close=self._refresh_deps_btn)

    def _refresh_deps_btn(self):
        if any_missing():
            self._deps_btn.config(bg="#b45309", text="Dependencias ⚠")
        else:
            self._deps_btn.config(bg="#334155", text="Dependencias ✓")

    # ── Configuracion ──────────────────────────────────────────────────────────
    def _open_config(self):
        ConfigWindow(self, self.config_data)


# ═════════════════════════════════════════════════════════════════════════════
# DIALOGO: GENERAR APTAMEROS
# ═════════════════════════════════════════════════════════════════════════════
class AptamerosDialog(tk.Toplevel):
    def __init__(self, master, project_path, on_done):
        super().__init__(master)
        self.project_path = project_path
        self.on_done = on_done
        self.title("Generar Aptameros")
        self.geometry("420x340")
        self.resizable(False, False)
        self.grab_set()
        self.configure(bg=C_BG)
        self._q = queue.Queue()
        self._stop = threading.Event()
        self._build_params()

    def _build_params(self):
        self._clear()
        label(self, "Generar Aptameros", 14, bold=True).pack(pady=(24, 4))
        label(self, "Configura los parametros para la generacion.",
              10, color=C_SUBTEXT).pack(pady=(0, 20))

        form = tk.Frame(self, bg=C_BG)
        form.pack()

        fields = [
            ("Cantidad de aptameros:", "cantidad", "10000000"),
            ("Longitud minima:", "min_len", "20"),
            ("Longitud maxima:", "max_len", "80"),
        ]
        self._vars = {}
        for i, (lbl, key, default) in enumerate(fields):
            label(form, lbl, 10, bg=C_BG).grid(row=i, column=0, sticky="e",
                                                 padx=(0, 10), pady=8)
            var = tk.StringVar(value=default)
            self._vars[key] = var
            tk.Entry(form, textvariable=var, width=16,
                     font=("Helvetica", 10)).grid(row=i, column=1, sticky="w")

        btn_row = tk.Frame(self, bg=C_BG)
        btn_row.pack(pady=24)
        flat_btn(btn_row, "Cancelar", self.destroy,
                 bg="#64748b", padx=14).pack(side=tk.LEFT, padx=8)
        flat_btn(btn_row, "Generar", self._start_generation,
                 bg=C_ACCENT, padx=14).pack(side=tk.LEFT, padx=8)

    def _start_generation(self):
        try:
            n = int(self._vars["cantidad"].get())
            min_len = int(self._vars["min_len"].get())
            max_len = int(self._vars["max_len"].get())
        except ValueError:
            messagebox.showerror("Error", "Los valores deben ser numeros enteros.", parent=self)
            return
        if min_len > max_len:
            messagebox.showerror("Error", "La longitud minima no puede superar la maxima.", parent=self)
            return
        if n <= 0:
            messagebox.showerror("Error", "La cantidad debe ser mayor a 0.", parent=self)
            return

        self._build_progress(n)
        self._stop.clear()
        t = threading.Thread(target=self._run_generation, args=(n, min_len, max_len), daemon=True)
        t.start()
        self._poll_queue()

    def _build_progress(self, n):
        self._clear()
        label(self, "Generando Aptameros...", 14, bold=True).pack(pady=(28, 6))

        self._prog_label = label(self, "Iniciando...", 10, color=C_SUBTEXT)
        self._prog_label.pack()

        self._pbar = ttk.Progressbar(self, length=340, mode="determinate",
                                     maximum=n)
        self._pbar.pack(pady=16)

        flat_btn(self, "Cancelar", self._cancel,
                 bg="#ef4444", padx=14).pack(pady=4)

    def _run_generation(self, n, min_len, max_len):
        def progress(found, total):
            self._q.put(("progress", found, total))

        try:
            aptameros = generar_lista_aptameros_unicos(
                n, min_len, max_len, progress_callback=progress, stop_event=self._stop
            )
            if self._stop.is_set():
                self._q.put(("cancelled",))
                return

            data_dir = os.path.join(self.project_path, "Data")
            self._q.put(("saving",))
            guardar_csv(aptameros, os.path.join(data_dir, "aptameros.csv"))
            guardar_fasta(aptameros, os.path.join(data_dir, "aptameros.fasta"))
            self._q.put(("done", len(aptameros)))
        except Exception as e:
            self._q.put(("error", str(e)))

    def _poll_queue(self):
        try:
            while True:
                msg = self._q.get_nowait()
                if msg[0] == "progress":
                    _, found, total = msg
                    self._pbar["value"] = found
                    pct = found / total * 100
                    self._prog_label.config(
                        text=f"{found:,} / {total:,} aptameros  ({pct:.1f}%)"
                    )
                elif msg[0] == "saving":
                    self._prog_label.config(text="Guardando archivos CSV y FASTA...")
                elif msg[0] == "done":
                    self._finish(msg[1])
                    return
                elif msg[0] == "cancelled":
                    self.destroy()
                    return
                elif msg[0] == "error":
                    messagebox.showerror("Error", msg[1], parent=self)
                    self.destroy()
                    return
        except queue.Empty:
            pass
        self.after(200, self._poll_queue)

    def _finish(self, count):
        self._clear()
        label(self, "¡Generacion Completa!", 14, bold=True,
              color=C_SUCCESS).pack(pady=(30, 8))
        label(self, f"{count:,} aptameros generados correctamente.",
              10, color=C_SUBTEXT).pack()
        data_dir = os.path.join(self.project_path, "Data")
        label(self, f"Archivos guardados en:\n{data_dir}",
              9, color=C_SUBTEXT, justify=tk.CENTER).pack(pady=10)
        flat_btn(self, "Cerrar", self._close_done,
                 bg=C_SUCCESS, padx=20).pack(pady=20)

    def _close_done(self):
        self.destroy()
        self.on_done()

    def _cancel(self):
        self._stop.set()

    def _clear(self):
        for w in self.winfo_children():
            w.destroy()


# ═════════════════════════════════════════════════════════════════════════════
# DIALOGO: FILTRADO TERMODINAMICO
# ═════════════════════════════════════════════════════════════════════════════
class FiltradoDialog(tk.Toplevel):
    def __init__(self, master, data_dir, on_done):
        super().__init__(master)
        self.data_dir = data_dir
        self.on_done = on_done
        self.title("Filtrado Termodinamico")
        self.geometry("480x400")
        self.resizable(False, False)
        self.grab_set()
        self.configure(bg=C_BG)
        self._q = queue.Queue()
        self._stop = threading.Event()
        self._total = 0
        self._build_check()

    # ── Verificacion y parametros ──────────────────────────────────────────────
    def _build_check(self):
        self._clear()

        if not verificar_rnafold():
            label(self, "RNAfold no encontrado", 14, bold=True,
                  color="#ef4444").pack(pady=(30, 8))
            label(self, "Instala ViennaRNA para continuar:", 10,
                  color=C_SUBTEXT).pack()
            msg = "pip install viennarna\n\no en Ubuntu/Debian:\nsudo apt install vienna-rna"
            tk.Label(self, text=msg, font=("Courier", 10), bg="#1e293b",
                     fg="#94a3b8", justify=tk.LEFT, padx=14, pady=10).pack(pady=12)
            flat_btn(self, "Cerrar", self.destroy, bg="#64748b", padx=14).pack(pady=8)
            return

        self._build_params()

    def _build_params(self):
        self._clear()
        label(self, "Filtrado Termodinamico", 14, bold=True).pack(pady=(24, 4))
        label(self, "Calcula estructura secundaria y ΔG usando RNAfold.",
              10, color=C_SUBTEXT).pack(pady=(0, 18))

        form = tk.Frame(self, bg=C_BG)
        form.pack()

        label(form, "Temperatura (°C):", bg=C_BG).grid(
            row=0, column=0, sticky="e", padx=(0, 10), pady=8)
        self._temp_var = tk.StringVar(value="25")
        tk.Entry(form, textvariable=self._temp_var, width=10,
                 font=("Helvetica", 10)).grid(row=0, column=1, sticky="w")

        # Info de archivos
        fasta = os.path.join(self.data_dir, "aptameros.fasta")
        csv_out = os.path.join(self.data_dir, "aptameros_con_estructura.csv")
        info_lines = [f"Entrada:  {fasta}"]
        if os.path.exists(csv_out):
            import csv as csv_mod
            with open(csv_out) as f:
                count = sum(1 for _ in f) - 1
            info_lines.append(f"Salida:   {csv_out}  ({count:,} ya procesadas — se reanuda)")
        else:
            info_lines.append(f"Salida:   {csv_out}")

        info_frame = tk.Frame(self, bg="#1e293b", padx=14, pady=10)
        info_frame.pack(fill=tk.X, padx=24, pady=14)
        for line in info_lines:
            tk.Label(info_frame, text=line, font=("Courier", 8),
                     bg="#1e293b", fg="#94a3b8", anchor="w").pack(fill=tk.X)

        btn_row = tk.Frame(self, bg=C_BG)
        btn_row.pack(pady=8)
        flat_btn(btn_row, "Cancelar", self.destroy,
                 bg="#64748b", padx=14).pack(side=tk.LEFT, padx=8)
        flat_btn(btn_row, "Iniciar", self._start,
                 bg=C_ACCENT, padx=14).pack(side=tk.LEFT, padx=8)

    # ── Inicio del procesamiento ───────────────────────────────────────────────
    def _start(self):
        try:
            temp = int(self._temp_var.get())
        except ValueError:
            messagebox.showerror("Error", "La temperatura debe ser un numero entero.", parent=self)
            return

        self._build_running()
        self._stop.clear()

        t = threading.Thread(
            target=self._run_filtrado,
            args=(temp, 10_000),
            daemon=True,
        )
        t.start()
        self._poll_queue()

    def _build_running(self):
        self._clear()
        label(self, "Filtrado en progreso...", 14, bold=True).pack(pady=(24, 6))

        self._pbar = ttk.Progressbar(self, length=400, mode="indeterminate")
        self._pbar.pack(pady=8)
        self._pbar.start(12)

        stats = tk.Frame(self, bg=C_BG)
        stats.pack(fill=tk.X, padx=30, pady=10)

        self._lbl_procesados = label(stats, "Procesadas: 0", 10, color=C_TEXT)
        self._lbl_procesados.pack(anchor="w")
        self._lbl_rate = label(stats, "Velocidad: —", 10, color=C_SUBTEXT)
        self._lbl_rate.pack(anchor="w")
        self._lbl_elapsed = label(stats, "Tiempo: 0s", 10, color=C_SUBTEXT)
        self._lbl_elapsed.pack(anchor="w")
        self._lbl_eta = label(stats, "ETA: calculando...", 10, color=C_SUBTEXT)
        self._lbl_eta.pack(anchor="w")

        # Log en vivo
        log_frame = tk.Frame(self, bg="#1e293b")
        log_frame.pack(fill=tk.X, padx=24, pady=6)
        self._log = tk.Text(log_frame, height=5, bg="#1e293b", fg="#94a3b8",
                            font=("Courier", 8), state=tk.DISABLED, relief=tk.FLAT)
        self._log.pack(fill=tk.X)

        flat_btn(self, "Cancelar (guarda checkpoint)", self._cancel,
                 bg="#ef4444", padx=14, font_size=9).pack(pady=8)

    def _run_filtrado(self, temp, flush_every):
        fasta_in = os.path.join(self.data_dir, "aptameros.fasta")
        csv_out = os.path.join(self.data_dir, "aptameros_con_estructura.csv")

        try:
            self._q.put(("log", "Contando secuencias en FASTA..."))
            total = contar_secuencias_fasta(fasta_in)
            self._q.put(("total", total))
            self._q.put(("log", f"Total de secuencias: {total:,}"))

            def progress(nuevos, total_procesados, total_secuencias, rate, elapsed):
                eta_s = (total_secuencias - total_procesados) / rate if rate > 0 else 0
                self._q.put(("progress", nuevos, total_procesados,
                             total_secuencias, rate, elapsed, eta_s))

            resultado = procesar_aptameros(
                fasta_in=fasta_in,
                csv_out=csv_out,
                total_secuencias=total,
                temperaturas=[temp],
                flush_every=flush_every,
                progress_callback=progress,
                stop_event=self._stop,
            )

            if self._stop.is_set():
                self._q.put(("cancelled", resultado))
            else:
                self._q.put(("done", resultado))

        except Exception as e:
            self._q.put(("error", str(e)))

    def _poll_queue(self):
        try:
            while True:
                msg = self._q.get_nowait()
                kind = msg[0]

                if kind == "log":
                    self._append_log(msg[1])

                elif kind == "total":
                    self._total = msg[1]
                    if self._total > 0:
                        self._pbar.stop()
                        self._pbar.config(mode="determinate", maximum=self._total)

                elif kind == "progress":
                    _, nuevos, total_proc, total_seq, rate, elapsed, eta_s = msg
                    self._pbar["value"] = total_proc
                    self._lbl_procesados.config(
                        text=f"Procesadas: {total_proc:,} / {total_seq:,}"
                              f"  ({total_proc/total_seq*100:.1f}%)"
                        if total_seq else f"Procesadas: {total_proc:,}"
                    )
                    self._lbl_rate.config(text=f"Velocidad: {rate:.1f} seq/s")
                    self._lbl_elapsed.config(text=f"Tiempo: {self._fmt_time(elapsed)}")
                    self._lbl_eta.config(
                        text=f"ETA: {self._fmt_time(eta_s)}" if eta_s > 0 else "ETA: —"
                    )
                    self._append_log(
                        f"{total_proc:,} procesadas | {rate:.1f} seq/s | "
                        f"transcurrido {self._fmt_time(elapsed)}"
                    )

                elif kind == "cancelled":
                    self._finish_cancelled(msg[1])
                    return

                elif kind == "done":
                    self._finish_ok(msg[1])
                    return

                elif kind == "error":
                    messagebox.showerror("Error", msg[1], parent=self)
                    self.destroy()
                    return

        except queue.Empty:
            pass
        self.after(300, self._poll_queue)

    # ── Pantallas de resultado ─────────────────────────────────────────────────
    def _finish_ok(self, total):
        self._clear()
        label(self, "¡Filtrado Completo!", 14, bold=True,
              color=C_SUCCESS).pack(pady=(30, 8))
        label(self, f"{total:,} aptameros procesados correctamente.",
              10, color=C_SUBTEXT).pack()
        csv_out = os.path.join(self.data_dir, "aptameros_con_estructura.csv")
        label(self, f"Resultado guardado en:\n{csv_out}",
              9, color=C_SUBTEXT, justify=tk.CENTER).pack(pady=10)
        flat_btn(self, "Cerrar", self._close_done,
                 bg=C_SUCCESS, padx=20).pack(pady=20)

    def _finish_cancelled(self, total_hasta_ahora):
        self._clear()
        label(self, "Procesamiento cancelado", 13, bold=True,
              color=C_WARN).pack(pady=(28, 8))
        label(self, f"{total_hasta_ahora:,} aptameros guardados hasta el momento.",
              10, color=C_SUBTEXT).pack()
        label(self, "Puedes retomar desde donde quedaste\nvolviendo a ejecutar este paso.",
              9, color=C_SUBTEXT, justify=tk.CENTER).pack(pady=8)
        flat_btn(self, "Cerrar", self.destroy, bg="#64748b", padx=20).pack(pady=12)

    def _close_done(self):
        self.destroy()
        self.on_done()

    # ── Helpers ───────────────────────────────────────────────────────────────
    def _cancel(self):
        self._stop.set()

    def _append_log(self, text):
        self._log.config(state=tk.NORMAL)
        self._log.insert(tk.END, text + "\n")
        self._log.see(tk.END)
        self._log.config(state=tk.DISABLED)

    @staticmethod
    def _fmt_time(seconds):
        seconds = int(seconds)
        if seconds < 60:
            return f"{seconds}s"
        elif seconds < 3600:
            return f"{seconds//60}m {seconds%60}s"
        else:
            h = seconds // 3600
            m = (seconds % 3600) // 60
            return f"{h}h {m}m"

    def _clear(self):
        for w in self.winfo_children():
            w.destroy()


# ═════════════════════════════════════════════════════════════════════════════
# DIALOGO: ELEGIR ENZIMA
# ═════════════════════════════════════════════════════════════════════════════
class EnzimaDialog(tk.Toplevel):
    def __init__(self, master, project_path, on_done, current_enzyme_file=""):
        super().__init__(master)
        self.project_path        = project_path
        self.on_done             = on_done
        self.current_enzyme_file = current_enzyme_file  # ruta _raw actual (puede ser "")
        self.title("Elegir Enzima")
        self.geometry("460x280")
        self.resizable(False, False)
        self.grab_set()
        self.configure(bg=C_BG)
        self._build()

    def _build(self):
        label(self, "Elegir Enzima Objetivo", 14, bold=True).pack(pady=(22, 4))
        label(self, "Selecciona el archivo .pdb de tu enzima y asignale un nombre.",
              10, color=C_SUBTEXT).pack(pady=(0, 18))

        form = tk.Frame(self, bg=C_BG)
        form.pack(padx=30)

        # Nombre de la enzima
        label(form, "Nombre de la enzima:", bg=C_BG).grid(
            row=0, column=0, sticky="e", padx=(0, 10), pady=8)
        self._name_var = tk.StringVar()
        tk.Entry(form, textvariable=self._name_var, width=28,
                 font=("Helvetica", 10)).grid(row=0, column=1, columnspan=2, sticky="w")

        # Archivo PDB
        label(form, "Archivo .pdb:", bg=C_BG).grid(
            row=1, column=0, sticky="e", padx=(0, 10), pady=8)
        self._file_var = tk.StringVar()
        tk.Entry(form, textvariable=self._file_var, width=20, state="readonly",
                 font=("Helvetica", 9)).grid(row=1, column=1, sticky="w")
        flat_btn(form, "...", self._pick_pdb, bg=C_HEADER,
                 font_size=9, padx=8, pady=4).grid(row=1, column=2, padx=(6, 0))

        btn_row = tk.Frame(self, bg=C_BG)
        btn_row.pack(pady=24)
        flat_btn(btn_row, "Cancelar", self.destroy,
                 bg="#64748b", padx=14).pack(side=tk.LEFT, padx=8)
        flat_btn(btn_row, "Confirmar", self._confirm,
                 bg=C_ACCENT, padx=14).pack(side=tk.LEFT, padx=8)

    def _pick_pdb(self):
        path = filedialog.askopenfilename(
            title="Selecciona archivo PDB",
            filetypes=[("Archivos PDB", "*.pdb"), ("Todos", "*.*")],
        )
        if path:
            self._file_var.set(path)
            # Sugiere el nombre a partir del nombre del archivo
            if not self._name_var.get():
                base = os.path.splitext(os.path.basename(path))[0]
                self._name_var.set(base)

    def _confirm(self):
        name = self._name_var.get().strip()
        src = self._file_var.get().strip()

        if not name:
            messagebox.showwarning("Falta nombre", "Ingresa un nombre para la enzima.", parent=self)
            return
        if not src:
            messagebox.showwarning("Falta archivo", "Selecciona un archivo .pdb.", parent=self)
            return
        if not src.lower().endswith(".pdb"):
            messagebox.showwarning("Formato incorrecto",
                                   "El archivo debe tener extension .pdb.", parent=self)
            return

        # Si hay enzima anterior, advertir y borrar _raw + _clean
        import shutil
        prev = self.current_enzyme_file  # ruta _raw anterior
        if prev and os.path.exists(prev):
            prev_clean = prev.replace("_raw.pdb", "_clean.pdb")
            confirmar = messagebox.askyesno(
                "Cambiar enzima",
                "Esto borrara la enzima anterior y su version limpia.\n"
                f"  RAW:   {os.path.basename(prev)}\n"
                + (f"  CLEAN: {os.path.basename(prev_clean)}\n" if os.path.exists(prev_clean) else "")
                + "\n¿Continuar?",
                parent=self,
            )
            if not confirmar:
                return
            try:
                os.remove(prev)
            except Exception:
                pass
            if os.path.exists(prev_clean):
                try:
                    os.remove(prev_clean)
                except Exception:
                    pass

        # Copiar nueva enzima
        enzima_dir = os.path.join(self.project_path, "Enzima")
        os.makedirs(enzima_dir, exist_ok=True)

        dest = os.path.join(enzima_dir, f"{name}_raw.pdb")
        shutil.copy2(src, dest)

        messagebox.showinfo(
            "Enzima guardada",
            f"Copia guardada como:\n{dest}",
            parent=self,
        )
        self.destroy()
        self.on_done(name, dest)


# ═════════════════════════════════════════════════════════════════════════════
# DIALOGO: FILTRADO POR dG
# ═════════════════════════════════════════════════════════════════════════════
class FiltradoDGDialog(tk.Toplevel):
    def __init__(self, master, data_dir, on_done):
        super().__init__(master)
        self.data_dir = data_dir
        self.on_done = on_done
        self.title("Filtrado por dG")
        self.geometry("440x320")
        self.resizable(False, False)
        self.grab_set()
        self.configure(bg=C_BG)
        self._q = queue.Queue()
        self._build_params()

    def _build_params(self):
        self._clear()
        label(self, "Filtrado por Energia Libre (dG)", 14, bold=True).pack(pady=(22, 4))
        label(self, "Selecciona los N aptameros con el dG mas bajo (mas estables).",
              10, color=C_SUBTEXT, justify=tk.CENTER).pack(pady=(0, 18))

        form = tk.Frame(self, bg=C_BG)
        form.pack()

        label(form, "Cantidad a conservar:", bg=C_BG).grid(
            row=0, column=0, sticky="e", padx=(0, 10), pady=8)
        self._top_var = tk.StringVar(value="30000")
        tk.Entry(form, textvariable=self._top_var, width=14,
                 font=("Helvetica", 10)).grid(row=0, column=1, sticky="w")

        # Info archivos
        csv_in = os.path.join(self.data_dir, "aptameros_con_estructura.csv")
        info_frame = tk.Frame(self, bg="#1e293b", padx=14, pady=10)
        info_frame.pack(fill=tk.X, padx=24, pady=14)
        tk.Label(info_frame, text=f"Entrada: {csv_in}",
                 font=("Courier", 8), bg="#1e293b", fg="#94a3b8", anchor="w").pack(fill=tk.X)
        tk.Label(info_frame, text="Salida:  aptameros_filtrados<N>.csv / .fasta",
                 font=("Courier", 8), bg="#1e293b", fg="#94a3b8", anchor="w").pack(fill=tk.X)

        btn_row = tk.Frame(self, bg=C_BG)
        btn_row.pack(pady=8)
        flat_btn(btn_row, "Cancelar", self.destroy,
                 bg="#64748b", padx=14).pack(side=tk.LEFT, padx=8)
        flat_btn(btn_row, "Filtrar", self._start,
                 bg=C_ACCENT, padx=14).pack(side=tk.LEFT, padx=8)

    def _start(self):
        try:
            top_n = int(self._top_var.get())
            if top_n <= 0:
                raise ValueError
        except ValueError:
            messagebox.showerror("Error", "Ingresa un numero entero mayor a 0.", parent=self)
            return

        self._build_running(top_n)
        threading.Thread(target=self._run, args=(top_n,), daemon=True).start()
        self._poll_queue()

    def _build_running(self, top_n):
        self._clear()
        label(self, "Filtrando aptameros...", 14, bold=True).pack(pady=(28, 8))
        label(self, f"Ordenando por dG y seleccionando los {top_n:,} mejores.",
              10, color=C_SUBTEXT).pack()
        self._pbar = ttk.Progressbar(self, length=360, mode="indeterminate")
        self._pbar.pack(pady=20)
        self._pbar.start(12)

    def _run(self, top_n):
        try:
            csv_in = os.path.join(self.data_dir, "aptameros_con_estructura.csv")
            csv_out = os.path.join(self.data_dir, f"aptameros_filtrados{top_n}.csv")
            fasta_out = os.path.join(self.data_dir, f"aptameros_filtrados{top_n}.fasta")

            count, dg_min, dg_max = filtrar_top_aptameros_por_dg(
                csv_in, csv_out, fasta_out, top_n
            )
            self._q.put(("done", count, dg_min, dg_max, csv_out))
        except Exception as e:
            self._q.put(("error", str(e)))

    def _poll_queue(self):
        try:
            while True:
                msg = self._q.get_nowait()
                if msg[0] == "done":
                    self._finish(*msg[1:])
                    return
                elif msg[0] == "error":
                    messagebox.showerror("Error", msg[1], parent=self)
                    self.destroy()
                    return
        except queue.Empty:
            pass
        self.after(200, self._poll_queue)

    def _finish(self, count, dg_min, dg_max, csv_out):
        self._clear()
        label(self, "¡Filtrado Completo!", 14, bold=True, color=C_SUCCESS).pack(pady=(28, 8))
        label(self, f"{count:,} aptameros seleccionados.", 10, color=C_SUBTEXT).pack()
        label(self, f"Rango de dG: {dg_min:.2f} → {dg_max:.2f} kcal/mol",
              10, color=C_SUBTEXT).pack(pady=4)
        label(self, f"Guardado en:\n{csv_out}",
              9, color=C_SUBTEXT, justify=tk.CENTER).pack(pady=6)
        flat_btn(self, "Cerrar", self._close_done, bg=C_SUCCESS, padx=20).pack(pady=16)

    def _close_done(self):
        self.destroy()
        self.on_done()

    def _clear(self):
        for w in self.winfo_children():
            w.destroy()


# ═════════════════════════════════════════════════════════════════════════════
# DIALOGO: ENVIAR A RNA COMPOSER
# ═════════════════════════════════════════════════════════════════════════════
class EnviarRNAComposerDialog(tk.Toplevel):
    def __init__(self, master, username, password, txt_path, on_done):
        super().__init__(master)
        self.username = username
        self.password = password
        self.txt_path = txt_path
        self.on_done  = on_done
        self.title("Enviar a RNA Composer")
        self.geometry("520x440")
        self.resizable(False, False)
        self.grab_set()
        self.configure(bg=C_BG)
        self._q    = queue.Queue()
        self._stop = threading.Event()
        self._build_params()

    # ── Pantalla de parametros / resumen ───────────────────────────────────────
    def _build_params(self):
        self._clear()
        label(self, "Enviar a RNA Composer", 14, bold=True).pack(pady=(22, 4))
        label(self, "Enviara los lotes de secuencias automaticamente al servidor.",
              10, color=C_SUBTEXT).pack()

        # Info del archivo
        info_frame = tk.Frame(self, bg="#1e293b", padx=14, pady=12)
        info_frame.pack(fill=tk.X, padx=24, pady=16)

        try:
            seqs = leer_secuencias(self.txt_path)
            n_seqs    = len(seqs)
            n_batches = (n_seqs + BATCH_SIZE - 1) // BATCH_SIZE
            lineas = [
                f"Archivo:    {os.path.basename(self.txt_path)}",
                f"Secuencias: {n_seqs:,}",
                f"Batches:    {n_batches}  (de {BATCH_SIZE} secuencias c/u)",
                f"Usuario:    {self.username}",
            ]
        except Exception as e:
            lineas = [f"Error al leer archivo: {e}"]

        for linea in lineas:
            tk.Label(info_frame, text=linea, font=("Courier", 9),
                     bg="#1e293b", fg="#94a3b8", anchor="w").pack(fill=tk.X)

        label(self,
              "El navegador se abrira automaticamente y enviara\n"
              "cada lote. No lo cierres durante el proceso.",
              9, color=C_SUBTEXT, justify=tk.CENTER).pack(pady=(4, 6))

        btn_row = tk.Frame(self, bg=C_BG)
        btn_row.pack(pady=14)
        flat_btn(btn_row, "Cancelar", self.destroy,
                 bg="#64748b", padx=14).pack(side=tk.LEFT, padx=8)
        flat_btn(btn_row, "Iniciar envio", self._start,
                 bg=C_ACCENT, padx=14).pack(side=tk.LEFT, padx=8)

    # ── Inicio ─────────────────────────────────────────────────────────────────
    def _start(self):
        self._build_running()
        self._stop.clear()
        threading.Thread(target=self._run, daemon=True).start()
        self._poll_queue()

    def _build_running(self):
        self._clear()
        label(self, "Enviando a RNA Composer...", 14, bold=True).pack(pady=(22, 4))
        label(self, "No cierres esta ventana hasta que el proceso termine.",
              9, color=C_SUBTEXT).pack()

        self._pbar = ttk.Progressbar(self, length=440, mode="determinate",
                                     maximum=100)
        self._pbar.pack(pady=10)

        stats = tk.Frame(self, bg=C_BG)
        stats.pack()
        self._lbl_prog = label(stats, "Iniciando...", 10, color=C_TEXT)
        self._lbl_prog.pack()

        log_frame = tk.Frame(self, bg="#1e293b")
        log_frame.pack(fill=tk.BOTH, expand=True, padx=22, pady=8)
        self._log = tk.Text(log_frame, bg="#1e293b", fg="#94a3b8",
                            font=("Courier", 8), state=tk.DISABLED, relief=tk.FLAT)
        self._log.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)

        flat_btn(self, "Cancelar", self._cancel,
                 bg="#64748b", padx=14, font_size=9).pack(pady=6)

    def _run(self):
        def log(msg):
            self._q.put(("log", msg))

        def progress(batch_num, total_batches, seqs_env, total_seqs):
            self._q.put(("progress", batch_num, total_batches, seqs_env, total_seqs))

        ok, fail = enviar_a_rna_composer(
            self.username, self.password, self.txt_path,
            log_callback=log,
            progress_callback=progress,
            stop_event=self._stop,
        )
        if self._stop.is_set():
            self._q.put(("cancelled", ok, fail))
        else:
            self._q.put(("done", ok, fail))

    def _poll_queue(self):
        try:
            while True:
                msg = self._q.get_nowait()
                if msg[0] == "log":
                    self._append_log(msg[1])
                elif msg[0] == "progress":
                    _, batch_num, total_batches, seqs_env, total_seqs = msg
                    pct = batch_num / total_batches * 100 if total_batches else 0
                    self._pbar["value"] = pct
                    self._lbl_prog.config(
                        text=f"Batch {batch_num}/{total_batches}  |  "
                             f"{seqs_env:,}/{total_seqs:,} secuencias  ({pct:.0f}%)"
                    )
                elif msg[0] == "done":
                    self._finish(msg[1], msg[2], cancelado=False)
                    return
                elif msg[0] == "cancelled":
                    self._finish(msg[1], msg[2], cancelado=True)
                    return
        except queue.Empty:
            pass
        self.after(200, self._poll_queue)

    # ── Resultado ──────────────────────────────────────────────────────────────
    def _finish(self, ok, fail, cancelado):
        self._clear()
        if cancelado:
            titulo  = "Envio cancelado"
            color   = C_WARN
            btn_bg  = "#64748b"
            on_cerrar = self.destroy
        elif fail == 0:
            titulo  = "Envio completado"
            color   = C_SUCCESS
            btn_bg  = C_SUCCESS
            on_cerrar = self._close_done
        else:
            titulo  = "Envio completado con errores"
            color   = C_WARN
            btn_bg  = C_WARN
            on_cerrar = self._close_done

        label(self, titulo, 14, bold=True, color=color).pack(pady=(28, 10))

        datos = [
            ("Batches enviados OK:", f"{ok}"),
            ("Batches con error:",   f"{fail}"),
        ]
        resumen = tk.Frame(self, bg=C_BG)
        resumen.pack(pady=4)
        for titulo_d, valor in datos:
            fila = tk.Frame(resumen, bg=C_BG)
            fila.pack(anchor="w", pady=2)
            label(fila, titulo_d, 10, color=C_SUBTEXT, bg=C_BG).pack(side=tk.LEFT)
            label(fila, valor, 10, bold=True, color=C_TEXT,
                  bg=C_BG).pack(side=tk.LEFT, padx=(8, 0))

        if cancelado:
            label(self, "Los batches ya enviados quedan guardados\nen tu workspace de RNA Composer.",
                  9, color=C_SUBTEXT, justify=tk.CENTER).pack(pady=8)

        flat_btn(self, "Cerrar", on_cerrar, bg=btn_bg, padx=20).pack(pady=18)

    def _close_done(self):
        self.destroy()
        self.on_done()

    # ── Helpers ───────────────────────────────────────────────────────────────
    def _cancel(self):
        self._stop.set()

    def _append_log(self, text):
        self._log.config(state=tk.NORMAL)
        self._log.insert(tk.END, text + "\n")
        self._log.see(tk.END)
        self._log.config(state=tk.DISABLED)

    def _clear(self):
        for w in self.winfo_children():
            w.destroy()


# ═════════════════════════════════════════════════════════════════════════════
# DIALOGO: LIMPIAR RNA COMPOSER
# ═════════════════════════════════════════════════════════════════════════════
class LimpiarRNAComposerDialog(tk.Toplevel):
    def __init__(self, master, username, password, on_done):
        super().__init__(master)
        self.username = username
        self.password = password
        self.on_done  = on_done
        self.title("Limpiar cuenta RNA Composer")
        self.geometry("500x480")
        self.resizable(False, False)
        self.grab_set()
        self.configure(bg=C_BG)
        self._q    = queue.Queue()
        self._stop = threading.Event()
        self._build_warning()

    # ── Pantalla de advertencia ────────────────────────────────────────────────
    def _build_warning(self):
        self._clear()

        # Franja roja de alerta
        alerta = tk.Frame(self, bg="#ef4444", height=6)
        alerta.pack(fill=tk.X)

        label(self, "Advertencia", 15, bold=True, color="#ef4444").pack(pady=(22, 6))

        aviso = tk.Frame(self, bg="#fef2f2", bd=0,
                         highlightbackground="#fca5a5", highlightthickness=1)
        aviso.pack(fill=tk.X, padx=28, pady=4)
        tk.Label(
            aviso,
            text=(
                "Esta accion eliminara PERMANENTEMENTE todos\n"
                "los archivos almacenados en tu cuenta de\n"
                "RNA Composer. Esta operacion no se puede deshacer."
            ),
            font=("Helvetica", 10),
            bg="#fef2f2", fg="#b91c1c",
            justify=tk.CENTER,
            pady=14,
        ).pack()

        label(self,
              f"Se usara la cuenta:  {self.username}",
              10, color=C_SUBTEXT).pack(pady=(10, 4))

        label(self,
              "Asegurate de haber descargado cualquier resultado\n"
              "que necesites antes de continuar.",
              9, color=C_SUBTEXT, justify=tk.CENTER).pack()

        # Aviso de tiempo de espera
        tiempo_frame = tk.Frame(self, bg="#fefce8", bd=0,
                                highlightbackground="#fde68a", highlightthickness=1)
        tiempo_frame.pack(fill=tk.X, padx=28, pady=(10, 4))
        tk.Label(
            tiempo_frame,
            text="Tiempo recomendado de espera tras la limpieza:\n"
                 "aprox. 30 minutos por cada 10,000 aptameros\n"
                 "para que el servidor termine de procesar el borrado.",
            font=("Helvetica", 9),
            bg="#fefce8", fg="#92400e",
            justify=tk.CENTER,
            pady=10,
        ).pack()

        btn_row = tk.Frame(self, bg=C_BG)
        btn_row.pack(pady=16)
        flat_btn(btn_row, "Cancelar", self.destroy,
                 bg="#64748b", padx=16).pack(side=tk.LEFT, padx=10)
        flat_btn(btn_row, "Si, limpiar cuenta", self._start,
                 bg="#ef4444", padx=16).pack(side=tk.LEFT, padx=10)

    # ── Ejecucion ──────────────────────────────────────────────────────────────
    def _start(self):
        self._build_running()
        self._stop.clear()
        threading.Thread(target=self._run, daemon=True).start()
        self._poll_queue()

    def _build_running(self):
        self._clear()
        label(self, "Limpiando cuenta...", 14, bold=True).pack(pady=(26, 6))
        label(self, "No cierres esta ventana hasta que el proceso termine.",
              9, color=C_SUBTEXT).pack()

        self._pbar = ttk.Progressbar(self, length=420, mode="indeterminate")
        self._pbar.pack(pady=14)
        self._pbar.start(10)

        log_frame = tk.Frame(self, bg="#1e293b")
        log_frame.pack(fill=tk.BOTH, expand=True, padx=22, pady=4)
        self._log = tk.Text(log_frame, bg="#1e293b", fg="#94a3b8",
                            font=("Courier", 8), state=tk.DISABLED, relief=tk.FLAT)
        self._log.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)

        flat_btn(self, "Cancelar", self._cancel,
                 bg="#64748b", padx=14, font_size=9).pack(pady=8)

    def _run(self):
        def log(msg):
            self._q.put(("log", msg))

        ok = limpiar_workspace(
            self.username, self.password,
            log_callback=log,
            stop_event=self._stop,
        )
        if self._stop.is_set():
            self._q.put(("cancelled",))
        else:
            self._q.put(("done", ok))

    def _poll_queue(self):
        try:
            while True:
                msg = self._q.get_nowait()
                if msg[0] == "log":
                    self._append_log(msg[1])
                elif msg[0] == "done":
                    self._finish(msg[1])
                    return
                elif msg[0] == "cancelled":
                    self._finish_cancelled()
                    return
        except queue.Empty:
            pass
        self.after(200, self._poll_queue)

    # ── Resultados ─────────────────────────────────────────────────────────────
    def _finish(self, ok):
        self._clear()
        if ok:
            label(self, "Cuenta limpiada", 14, bold=True,
                  color=C_SUCCESS).pack(pady=(30, 8))
            label(self, "Todos los archivos del workspace\nfueron eliminados correctamente.",
                  10, color=C_SUBTEXT, justify=tk.CENTER).pack()
            flat_btn(self, "Cerrar", self._close_done,
                     bg=C_SUCCESS, padx=20).pack(pady=24)
        else:
            label(self, "No se pudo completar", 14, bold=True,
                  color="#ef4444").pack(pady=(30, 8))
            label(self, "Revisa tus credenciales en Configuracion\n"
                        "y que tengas conexion a internet.",
                  10, color=C_SUBTEXT, justify=tk.CENTER).pack()
            flat_btn(self, "Cerrar", self.destroy,
                     bg="#64748b", padx=20).pack(pady=20)

    def _finish_cancelled(self):
        self._clear()
        label(self, "Operacion cancelada", 13, bold=True,
              color=C_WARN).pack(pady=(30, 8))
        label(self, "Es posible que algunos archivos hayan sido eliminados\ny otros no.",
              9, color=C_SUBTEXT, justify=tk.CENTER).pack()
        flat_btn(self, "Cerrar", self.destroy, bg="#64748b", padx=20).pack(pady=20)

    def _close_done(self):
        self.destroy()
        self.on_done()

    # ── Helpers ───────────────────────────────────────────────────────────────
    def _cancel(self):
        self._stop.set()

    def _append_log(self, text):
        self._log.config(state=tk.NORMAL)
        self._log.insert(tk.END, text + "\n")
        self._log.see(tk.END)
        self._log.config(state=tk.DISABLED)

    def _clear(self):
        for w in self.winfo_children():
            w.destroy()


# ═════════════════════════════════════════════════════════════════════════════
# DIALOGO: LISTA RNA COMPOSER
# ═════════════════════════════════════════════════════════════════════════════
class RNAComposerListDialog(tk.Toplevel):
    def __init__(self, master, data_dir, csv_in, on_done):
        super().__init__(master)
        self.data_dir = data_dir
        self.csv_in   = csv_in
        self.on_done  = on_done
        self.title("Generar lista para RNA Composer")
        self.geometry("480x310")
        self.resizable(False, False)
        self.grab_set()
        self.configure(bg=C_BG)
        self._q = queue.Queue()
        self._build_params()

    def _build_params(self):
        self._clear()
        label(self, "Generar lista para RNA Composer", 14, bold=True).pack(pady=(22, 4))
        label(self, "Crea el archivo batch .txt listo para subir a RNA Composer.",
              10, color=C_SUBTEXT).pack()

        # Info de archivos
        info_frame = tk.Frame(self, bg="#1e293b", padx=14, pady=12)
        info_frame.pack(fill=tk.X, padx=24, pady=18)

        nombre_in  = os.path.basename(self.csv_in)
        nombre_out = "aptamers_batch_input.txt"
        txt_out    = os.path.join(self.data_dir, nombre_out)

        try:
            import pandas as _pd
            n = len(_pd.read_csv(self.csv_in))
            entrada_txt = f"Entrada:  {nombre_in}  ({n:,} aptameros)"
            bloques     = f"          Generara {(n + 9) // 10} bloques de hasta 10 secuencias."
        except Exception:
            entrada_txt = f"Entrada:  {nombre_in}"
            bloques     = ""

        lineas = [entrada_txt, f"Salida:   {nombre_out}"]
        if bloques:
            lineas.append(bloques)
        if os.path.exists(txt_out):
            lineas.append("          [ya existe — se sobreescribira]")

        for linea in lineas:
            tk.Label(info_frame, text=linea, font=("Courier", 8),
                     bg="#1e293b", fg="#94a3b8", anchor="w",
                     justify=tk.LEFT).pack(fill=tk.X)

        label(self,
              "Formato: >id / secuencia / estructura / separador cada 10.",
              9, color=C_SUBTEXT).pack(pady=(0, 6))

        btn_row = tk.Frame(self, bg=C_BG)
        btn_row.pack(pady=14)
        flat_btn(btn_row, "Cancelar", self.destroy,
                 bg="#64748b", padx=14).pack(side=tk.LEFT, padx=8)
        flat_btn(btn_row, "Generar", self._start,
                 bg=C_ACCENT, padx=14).pack(side=tk.LEFT, padx=8)

    def _start(self):
        self._build_running()
        threading.Thread(target=self._run, daemon=True).start()
        self._poll_queue()

    def _build_running(self):
        self._clear()
        label(self, "Generando archivo...", 14, bold=True).pack(pady=(40, 12))
        self._pbar = ttk.Progressbar(self, length=380, mode="indeterminate")
        self._pbar.pack()
        self._pbar.start(12)

    def _run(self):
        try:
            txt_out = os.path.join(self.data_dir, "aptamers_batch_input.txt")
            total, ruta = generar_lista_rna_composer(self.csv_in, txt_out)
            self._q.put(("done", total, ruta))
        except Exception as e:
            self._q.put(("error", str(e)))

    def _poll_queue(self):
        try:
            while True:
                msg = self._q.get_nowait()
                if msg[0] == "done":
                    self._finish(msg[1], msg[2])
                    return
                elif msg[0] == "error":
                    messagebox.showerror("Error", msg[1], parent=self)
                    self.destroy()
                    return
        except queue.Empty:
            pass
        self.after(150, self._poll_queue)

    def _finish(self, total, ruta):
        self._clear()
        label(self, "Archivo generado", 14, bold=True, color=C_SUCCESS).pack(pady=(28, 8))

        datos = [
            ("Secuencias incluidas:", f"{total:,}"),
            ("Bloques de 10:",        f"{(total + 9) // 10:,}"),
        ]
        resumen = tk.Frame(self, bg=C_BG)
        resumen.pack(pady=4)
        for titulo, valor in datos:
            fila = tk.Frame(resumen, bg=C_BG)
            fila.pack(anchor="w", pady=2)
            label(fila, titulo, 10, color=C_SUBTEXT, bg=C_BG).pack(side=tk.LEFT)
            label(fila, valor,  10, bold=True, color=C_TEXT,
                  bg=C_BG).pack(side=tk.LEFT, padx=(8, 0))

        label(self, f"Guardado en:\n{ruta}", 9, color=C_SUBTEXT,
              justify=tk.CENTER).pack(pady=10)
        flat_btn(self, "Cerrar", self._close_done, bg=C_SUCCESS, padx=20).pack(pady=12)

    def _close_done(self):
        self.destroy()
        self.on_done()

    def _clear(self):
        for w in self.winfo_children():
            w.destroy()


# ═════════════════════════════════════════════════════════════════════════════
# DIALOGO: G-SCORE
# ═════════════════════════════════════════════════════════════════════════════
class GScoreDialog(tk.Toplevel):
    def __init__(self, master, data_dir, csv_in, on_done):
        super().__init__(master)
        self.data_dir = data_dir
        self.csv_in   = csv_in
        self.on_done  = on_done
        self.title("Calcular G-Score")
        self.geometry("480x340")
        self.resizable(False, False)
        self.grab_set()
        self.configure(bg=C_BG)
        self._q = queue.Queue()
        self._build_params()

    # ── Pantalla de parametros ─────────────────────────────────────────────────
    def _build_params(self):
        self._clear()
        label(self, "Calcular G-Score", 14, bold=True).pack(pady=(22, 4))
        label(self, "Detecta aptameros con potencial de formar cuadruplex G (G4).",
              10, color=C_SUBTEXT).pack()

        # Info del archivo de entrada
        info_frame = tk.Frame(self, bg="#1e293b", padx=14, pady=10)
        info_frame.pack(fill=tk.X, padx=24, pady=18)

        nombre_in  = os.path.basename(self.csv_in)
        nombre_out = "aptameros_con_gscore.csv"
        csv_out    = os.path.join(self.data_dir, nombre_out)

        try:
            import pandas as pd_tmp
            n_filas = len(pd_tmp.read_csv(self.csv_in))
            info_entrada = f"Entrada:  {nombre_in}  ({n_filas:,} aptameros)"
        except Exception:
            info_entrada = f"Entrada:  {nombre_in}"

        resumen = "Salida:   aptameros_con_gscore.csv  (ordenado por G-Score desc.)"
        if os.path.exists(csv_out):
            resumen += "\n          [ya existe — se sobreescribira]"

        for linea in [info_entrada, resumen]:
            tk.Label(info_frame, text=linea, font=("Courier", 8),
                     bg="#1e293b", fg="#94a3b8", anchor="w",
                     justify=tk.LEFT).pack(fill=tk.X)

        label(self,
              "Criterio: secuencias con 4 grupos de GG+ separados\n"
              "por loops de 1-7 nt. Mayor G-Score = mayor potencial G4.",
              9, color=C_SUBTEXT, justify=tk.CENTER).pack(pady=(0, 6))

        btn_row = tk.Frame(self, bg=C_BG)
        btn_row.pack(pady=12)
        flat_btn(btn_row, "Cancelar", self.destroy,
                 bg="#64748b", padx=14).pack(side=tk.LEFT, padx=8)
        flat_btn(btn_row, "Calcular", self._start,
                 bg=C_ACCENT, padx=14).pack(side=tk.LEFT, padx=8)

    # ── Inicio ─────────────────────────────────────────────────────────────────
    def _start(self):
        self._build_running()
        threading.Thread(target=self._run, daemon=True).start()
        self._poll_queue()

    def _build_running(self):
        self._clear()
        label(self, "Calculando G-Score...", 14, bold=True).pack(pady=(26, 6))

        self._pbar = ttk.Progressbar(self, length=400, mode="determinate",
                                     maximum=100)
        self._pbar.pack(pady=8)

        stats = tk.Frame(self, bg=C_BG)
        stats.pack(pady=4)
        self._lbl_prog = label(stats, "Iniciando...", 10, color=C_SUBTEXT)
        self._lbl_prog.pack()

        log_frame = tk.Frame(self, bg="#1e293b")
        log_frame.pack(fill=tk.X, padx=24, pady=10)
        self._log = tk.Text(log_frame, height=4, bg="#1e293b", fg="#94a3b8",
                            font=("Courier", 8), state=tk.DISABLED, relief=tk.FLAT)
        self._log.pack(fill=tk.X, padx=6, pady=6)

    def _run(self):
        try:
            csv_out = os.path.join(self.data_dir, "aptameros_con_gscore.csv")

            def progress(actual, total):
                pct = actual / total * 100 if total else 0
                self._q.put(("progress", actual, total, pct))

            total, con_g4, sin_g4 = calcular_gscore_csv(
                self.csv_in, csv_out, progress_callback=progress
            )
            self._q.put(("done", total, con_g4, sin_g4, csv_out))
        except Exception as e:
            self._q.put(("error", str(e)))

    def _poll_queue(self):
        try:
            while True:
                msg = self._q.get_nowait()
                if msg[0] == "progress":
                    _, actual, total, pct = msg
                    self._pbar["value"] = pct
                    self._lbl_prog.config(
                        text=f"{actual:,} / {total:,} aptameros  ({pct:.1f}%)"
                    )
                    self._append_log(f"{actual:,} procesados ({pct:.1f}%)")
                elif msg[0] == "done":
                    self._finish(*msg[1:])
                    return
                elif msg[0] == "error":
                    messagebox.showerror("Error", msg[1], parent=self)
                    self.destroy()
                    return
        except queue.Empty:
            pass
        self.after(200, self._poll_queue)

    # ── Resultado ──────────────────────────────────────────────────────────────
    def _finish(self, total, con_g4, sin_g4, csv_out):
        self._clear()
        label(self, "G-Score calculado", 14, bold=True,
              color=C_SUCCESS).pack(pady=(28, 8))

        resumen = tk.Frame(self, bg=C_BG)
        resumen.pack(pady=4)

        datos = [
            ("Total procesados:",       f"{total:,}"),
            ("Con potencial G4 (>0):",  f"{con_g4:,}  ({con_g4/total*100:.1f}%)"),
            ("Sin potencial G4:",       f"{sin_g4:,}  ({sin_g4/total*100:.1f}%)"),
        ]
        for titulo, valor in datos:
            fila = tk.Frame(resumen, bg=C_BG)
            fila.pack(anchor="w", pady=2)
            label(fila, titulo, 10, color=C_SUBTEXT, bg=C_BG).pack(side=tk.LEFT)
            label(fila, valor,  10, bold=True, color=C_TEXT,
                  bg=C_BG).pack(side=tk.LEFT, padx=(6, 0))

        label(self, f"Guardado en:\n{csv_out}",
              9, color=C_SUBTEXT, justify=tk.CENTER).pack(pady=10)
        flat_btn(self, "Cerrar", self._close_done,
                 bg=C_SUCCESS, padx=20).pack(pady=14)

    def _close_done(self):
        self.destroy()
        self.on_done()

    # ── Helpers ───────────────────────────────────────────────────────────────
    def _append_log(self, text):
        self._log.config(state=tk.NORMAL)
        self._log.insert(tk.END, text + "\n")
        self._log.see(tk.END)
        self._log.config(state=tk.DISABLED)

    def _clear(self):
        for w in self.winfo_children():
            w.destroy()


# ═════════════════════════════════════════════════════════════════════════════
# DIALOGO: DESCARGAR DESDE RNA COMPOSER
# ═════════════════════════════════════════════════════════════════════════════
class DescargarRNAComposerDialog(tk.Toplevel):
    def __init__(self, master, username, password, download_dir, on_done):
        super().__init__(master)
        self.username     = username
        self.password     = password
        self.download_dir = download_dir
        self.on_done      = on_done
        self.title("Descargar resultados de RNA Composer")
        self.geometry("540x460")
        self.resizable(False, False)
        self.grab_set()
        self.configure(bg=C_BG)
        self._q    = queue.Queue()
        self._stop = threading.Event()
        self._build_params()

    # ── Pantalla de confirmacion ───────────────────────────────────────────────
    def _build_params(self):
        self._clear()
        label(self, "Descargar resultados de RNA Composer", 14, bold=True
              ).pack(pady=(22, 4))
        label(self, "Descargara automaticamente todos los archivos de tu workspace.",
              10, color=C_SUBTEXT).pack()

        info_frame = tk.Frame(self, bg="#1e293b", padx=14, pady=12)
        info_frame.pack(fill=tk.X, padx=24, pady=16)

        # Contar archivos ya descargados
        ya_hay = 0
        if os.path.isdir(self.download_dir):
            ya_hay = sum(
                1 for f in os.listdir(self.download_dir)
                if os.path.isfile(os.path.join(self.download_dir, f))
                and not f.endswith(".crdownload")
            )

        lineas = [
            f"Usuario:   {self.username}",
            f"Destino:   {self.download_dir}",
        ]
        if ya_hay:
            lineas.append(f"Ya tienes: {ya_hay:,} archivo(s) descargado(s)  [se reanuda]")

        for linea in lineas:
            tk.Label(info_frame, text=linea, font=("Courier", 9),
                     bg="#1e293b", fg="#94a3b8", anchor="w").pack(fill=tk.X)

        label(self,
              "El navegador se abrira automaticamente.\n"
              "No lo cierres durante el proceso.",
              9, color=C_SUBTEXT, justify=tk.CENTER).pack(pady=(4, 8))

        btn_row = tk.Frame(self, bg=C_BG)
        btn_row.pack(pady=10)
        flat_btn(btn_row, "Cancelar", self.destroy,
                 bg="#64748b", padx=14).pack(side=tk.LEFT, padx=8)
        flat_btn(btn_row, "Iniciar descarga", self._start,
                 bg=C_ACCENT, padx=14).pack(side=tk.LEFT, padx=8)

    # ── Inicio ─────────────────────────────────────────────────────────────────
    def _start(self):
        self._build_running()
        self._stop.clear()
        threading.Thread(target=self._run, daemon=True).start()
        self._poll_queue()

    def _build_running(self):
        self._clear()
        label(self, "Descargando archivos...", 14, bold=True).pack(pady=(22, 4))
        label(self, "No cierres esta ventana hasta que el proceso termine.",
              9, color=C_SUBTEXT).pack()

        self._pbar = ttk.Progressbar(self, length=460, mode="indeterminate")
        self._pbar.pack(pady=10)
        self._pbar.start(12)

        stats = tk.Frame(self, bg=C_BG)
        stats.pack()
        self._lbl_prog = label(stats, "Iniciando...", 10, color=C_TEXT)
        self._lbl_prog.pack()

        log_frame = tk.Frame(self, bg="#1e293b")
        log_frame.pack(fill=tk.BOTH, expand=True, padx=22, pady=8)
        self._log = tk.Text(log_frame, bg="#1e293b", fg="#94a3b8",
                            font=("Courier", 8), state=tk.DISABLED, relief=tk.FLAT)
        self._log.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)

        flat_btn(self, "Cancelar", self._cancel,
                 bg="#64748b", padx=14, font_size=9).pack(pady=6)

    def _run(self):
        def log(msg):
            self._q.put(("log", msg))

        def progress(descargados, total):
            self._q.put(("progress", descargados, total))

        descargados, total = descargar_workspace(
            self.username, self.password, self.download_dir,
            log_callback=log,
            progress_callback=progress,
            stop_event=self._stop,
        )
        if self._stop.is_set():
            self._q.put(("cancelled", descargados, total))
            return

        # ── Post-proceso: extraer ZIPs, mover .pdb, limpiar no-.zip ───────────
        aptamers_dir = os.path.join(os.path.dirname(self.download_dir), "aptamers")
        postprocesar_descargas(
            self.download_dir,
            aptamers_dir,
            log_callback=log,
            stop_event=self._stop,
        )

        self._q.put(("done", descargados, total))

    def _poll_queue(self):
        try:
            while True:
                msg = self._q.get_nowait()
                if msg[0] == "log":
                    self._append_log(msg[1])
                elif msg[0] == "progress":
                    _, desc, total = msg
                    if total and total > 0:
                        # Cambiar a modo determinado la primera vez que llega el total
                        if self._pbar["mode"] == "indeterminate":
                            self._pbar.stop()
                            self._pbar.config(mode="determinate", maximum=total)
                        self._pbar["value"] = desc
                        pct = desc / total * 100
                        self._lbl_prog.config(
                            text=f"{desc:,} / {total:,} archivos  ({pct:.0f}%)"
                        )
                    else:
                        self._lbl_prog.config(
                            text=f"{desc:,} archivos descargados"
                        )
                elif msg[0] == "done":
                    self._finish(msg[1], msg[2], cancelado=False)
                    return
                elif msg[0] == "cancelled":
                    self._finish(msg[1], msg[2], cancelado=True)
                    return
        except queue.Empty:
            pass
        self.after(200, self._poll_queue)

    # ── Resultado ──────────────────────────────────────────────────────────────
    def _finish(self, descargados, total, cancelado):
        self._clear()
        if cancelado:
            titulo   = "Descarga cancelada"
            color    = C_WARN
            btn_bg   = "#64748b"
            on_cerrar = self.destroy
        elif descargados == total and total > 0:
            titulo   = "Descarga completada"
            color    = C_SUCCESS
            btn_bg   = C_SUCCESS
            on_cerrar = self._close_done
        else:
            titulo   = "Descarga finalizada"
            color    = C_WARN
            btn_bg   = C_WARN
            on_cerrar = self._close_done if descargados > 0 else self.destroy

        label(self, titulo, 14, bold=True, color=color).pack(pady=(28, 10))

        resumen = tk.Frame(self, bg=C_BG)
        resumen.pack(pady=4)
        datos = [
            ("Archivos descargados:", f"{descargados:,}"),
            ("Total en workspace:",   f"{total:,}" if total else "—"),
        ]
        for tit, val in datos:
            fila = tk.Frame(resumen, bg=C_BG)
            fila.pack(anchor="w", pady=2)
            label(fila, tit, 10, color=C_SUBTEXT, bg=C_BG).pack(side=tk.LEFT)
            label(fila, val, 10, bold=True, color=C_TEXT,
                  bg=C_BG).pack(side=tk.LEFT, padx=(8, 0))

        label(self, f"Guardado en:\n{self.download_dir}",
              9, color=C_SUBTEXT, justify=tk.CENTER).pack(pady=10)

        if cancelado:
            label(self,
                  "Los archivos ya descargados estan disponibles en la carpeta.",
                  9, color=C_SUBTEXT, justify=tk.CENTER).pack(pady=4)

        flat_btn(self, "Cerrar", on_cerrar, bg=btn_bg, padx=20).pack(pady=16)

    def _close_done(self):
        self.destroy()
        self.on_done()

    # ── Helpers ───────────────────────────────────────────────────────────────
    def _cancel(self):
        self._stop.set()

    def _append_log(self, text):
        self._log.config(state=tk.NORMAL)
        self._log.insert(tk.END, text + "\n")
        self._log.see(tk.END)
        self._log.config(state=tk.DISABLED)

    def _clear(self):
        for w in self.winfo_children():
            w.destroy()


# ═════════════════════════════════════════════════════════════════════════════
# DIALOGO: LIMPIAR PDB (Enzima + Aptameros)
# ═════════════════════════════════════════════════════════════════════════════
class LimpiarPDBDialog(tk.Toplevel):
    def __init__(self, master, enzyme_raw, enzyme_clean, enzyme_name,
                 aptamer_dir, aptamer_out_dir, on_done):
        super().__init__(master)
        self.enzyme_raw     = enzyme_raw
        self.enzyme_clean   = enzyme_clean
        self.enzyme_name    = enzyme_name
        self.aptamer_dir    = aptamer_dir
        self.aptamer_out_dir = aptamer_out_dir
        self.on_done        = on_done

        self.title("Limpiar Enzima y Aptameros")
        self.geometry("540x540")
        self.resizable(False, False)
        self.grab_set()
        self.configure(bg=C_BG)
        self._q    = queue.Queue()
        self._stop = threading.Event()

        self._build_ui()
        self.after(100, self._poll_queue)
        threading.Thread(target=self._run, daemon=True).start()

    def _build_ui(self):
        label(self, "Limpiando Enzima y Aptameros...", 14, bold=True).pack(pady=(22, 4))
        label(self, "No cierres esta ventana hasta que el proceso termine.",
              9, color=C_SUBTEXT).pack()

        info = tk.Frame(self, bg=C_BG)
        info.pack(pady=6)
        label(info, f"Enzima:    {self.enzyme_name}", 9,
              color=C_SUBTEXT, bg=C_BG).pack(anchor="w")
        label(info, f"Aptameros: {self.aptamer_dir}", 9,
              color=C_SUBTEXT, bg=C_BG).pack(anchor="w")
        label(info, f"Salida:    {self.aptamer_out_dir}", 9,
              color=C_SUBTEXT, bg=C_BG).pack(anchor="w")

        self._pbar = ttk.Progressbar(self, mode="indeterminate", length=460)
        self._pbar.pack(pady=(10, 2))
        self._pbar.start(12)

        self._lbl_prog = label(self, "Iniciando...", 9, color=C_SUBTEXT)
        self._lbl_prog.pack()

        log_frame = tk.Frame(self, bg="#1e293b")
        log_frame.pack(fill=tk.BOTH, expand=True, padx=22, pady=8)
        self._log = tk.Text(log_frame, bg="#1e293b", fg="#94a3b8",
                            font=("Courier", 8), state=tk.DISABLED, relief=tk.FLAT)
        self._log.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)

        flat_btn(self, "Cancelar", self._cancel,
                 bg="#64748b", padx=14, font_size=9).pack(pady=6)

    def _run(self):
        def log(msg):
            self._q.put(("log", msg))

        def progress(procesados, total):
            self._q.put(("progress", procesados, total))

        stats = limpiar_enzima_y_aptameros(
            enzima_raw_path  = self.enzyme_raw,
            enzima_clean_path= self.enzyme_clean,
            aptamer_dir      = self.aptamer_dir,
            aptamer_out_dir  = self.aptamer_out_dir,
            log_callback     = log,
            progress_callback= progress,
            stop_event       = self._stop,
        )

        if self._stop.is_set():
            self._q.put(("cancelled", stats))
        else:
            self._q.put(("done", stats))

    def _poll_queue(self):
        try:
            while True:
                msg = self._q.get_nowait()
                if msg[0] == "log":
                    self._append_log(msg[1])
                elif msg[0] == "progress":
                    _, proc, total = msg
                    if self._pbar["mode"] == "indeterminate":
                        self._pbar.stop()
                        self._pbar.config(mode="determinate", maximum=total)
                    self._pbar["value"] = proc
                    pct = proc / total * 100 if total else 0
                    self._lbl_prog.config(
                        text=f"{proc:,} / {total:,} aptameros  ({pct:.0f}%)"
                    )
                elif msg[0] in ("done", "cancelled"):
                    self._finish(msg[1], cancelado=(msg[0] == "cancelled"))
                    return
        except queue.Empty:
            pass
        self.after(200, self._poll_queue)

    def _finish(self, stats, cancelado):
        self._clear()
        if cancelado:
            titulo = "Proceso cancelado"
            color  = C_WARN
            btn_bg = "#64748b"
            on_cerrar = self.destroy
        elif stats.get("apt_err", 0) == 0 and stats.get("enzima_ok", False):
            titulo = "Limpieza completada"
            color  = C_SUCCESS
            btn_bg = C_SUCCESS
            on_cerrar = self._close_done
        else:
            titulo = "Limpieza finalizada con advertencias"
            color  = C_WARN
            btn_bg = C_WARN
            on_cerrar = self._close_done

        label(self, titulo, 14, bold=True, color=color).pack(pady=(28, 10))

        resumen = tk.Frame(self, bg=C_BG)
        resumen.pack(pady=4)
        datos = [
            ("Enzima limpiada:",    "Si" if stats.get("enzima_ok") else "Error"),
            ("Aptameros limpiados:", f"{stats.get('apt_ok', 0):,}"),
            ("Saltados (ya existian):", f"{stats.get('apt_skip', 0):,}"),
            ("Errores:",             f"{stats.get('apt_err', 0):,}"),
        ]
        for tit, val in datos:
            fila = tk.Frame(resumen, bg=C_BG)
            fila.pack(anchor="w", pady=2)
            label(fila, tit, 10, color=C_SUBTEXT, bg=C_BG).pack(side=tk.LEFT)
            label(fila, val, 10, bold=True, color=C_TEXT,
                  bg=C_BG).pack(side=tk.LEFT, padx=(8, 0))

        label(self, f"Guardados en:\n{self.aptamer_out_dir}",
              9, color=C_SUBTEXT, justify=tk.CENTER).pack(pady=10)

        flat_btn(self, "Cerrar", on_cerrar, bg=btn_bg, padx=20).pack(pady=16)

    def _close_done(self):
        self.destroy()
        self.on_done()

    def _cancel(self):
        self._stop.set()

    def _append_log(self, text):
        self._log.config(state=tk.NORMAL)
        self._log.insert(tk.END, text + "\n")
        self._log.see(tk.END)
        self._log.config(state=tk.DISABLED)

    def _clear(self):
        for w in self.winfo_children():
            w.destroy()


# ═════════════════════════════════════════════════════════════════════════════
# DIALOGO: ITD DOCK
# ═════════════════════════════════════════════════════════════════════════════
class ITDDockDialog(tk.Toplevel):
    def __init__(self, master, enzyme_clean, enzyme_name,
                 aptamers_dir, csv_input, output_dir, on_done):
        super().__init__(master)
        self.enzyme_clean = enzyme_clean
        self.enzyme_name  = enzyme_name
        self.aptamers_dir = aptamers_dir
        self.csv_input    = csv_input
        self.output_dir   = output_dir
        self.on_done      = on_done

        self.title("ITD DOCK")
        self.geometry("600x580")
        self.resizable(False, False)
        self.grab_set()
        self.configure(bg=C_BG)
        self._q    = queue.Queue()
        self._stop = threading.Event()

        self._build_ui()
        self.after(100, self._poll_queue)
        threading.Thread(target=self._run, daemon=True).start()

    def _build_ui(self):
        label(self, "ITD DOCK", 14, bold=True).pack(pady=(22, 2))
        label(self, "Motor de docking FFT + GPU. No cierres esta ventana.",
              9, color=C_SUBTEXT).pack()

        info = tk.Frame(self, bg=C_BG)
        info.pack(pady=6)
        label(info, f"Enzima:     {self.enzyme_name}", 9, color=C_SUBTEXT, bg=C_BG).pack(anchor="w")
        label(info, f"Aptameros:  {self.aptamers_dir}", 9, color=C_SUBTEXT, bg=C_BG).pack(anchor="w")
        label(info, f"CSV input:  {os.path.basename(self.csv_input)}", 9, color=C_SUBTEXT, bg=C_BG).pack(anchor="w")
        label(info, f"Resultados: {self.output_dir}", 9, color=C_SUBTEXT, bg=C_BG).pack(anchor="w")

        self._pbar = ttk.Progressbar(self, mode="indeterminate", length=520)
        self._pbar.pack(pady=(10, 2))
        self._pbar.start(12)

        self._lbl_prog = label(self, "Iniciando...", 9, color=C_SUBTEXT)
        self._lbl_prog.pack()

        log_frame = tk.Frame(self, bg="#1e293b")
        log_frame.pack(fill=tk.BOTH, expand=True, padx=22, pady=8)
        self._log = tk.Text(log_frame, bg="#1e293b", fg="#94a3b8",
                            font=("Courier", 8), state=tk.DISABLED, relief=tk.FLAT)
        self._log.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)

        flat_btn(self, "Cancelar", self._cancel,
                 bg="#64748b", padx=14, font_size=9).pack(pady=6)

    def _run(self):
        def log(msg):
            self._q.put(("log", msg))

        def progress(proc, total):
            self._q.put(("progress", proc, total))

        try:
            stats = run_itd_dock(
                enzyme_clean_path = self.enzyme_clean,
                aptamers_dir      = self.aptamers_dir,
                csv_input         = self.csv_input,
                output_dir        = self.output_dir,
                log_callback      = log,
                progress_callback = progress,
                stop_event        = self._stop,
            )
        except Exception as e:
            import traceback
            tb = traceback.format_exc()
            self._q.put(("crash", str(e), tb))
            return

        if self._stop.is_set():
            self._q.put(("cancelled", stats))
        else:
            self._q.put(("done", stats))

    def _poll_queue(self):
        try:
            while True:
                msg = self._q.get_nowait()
                if msg[0] == "log":
                    self._append_log(msg[1])
                elif msg[0] == "progress":
                    _, proc, total = msg
                    if self._pbar["mode"] == "indeterminate":
                        self._pbar.stop()
                        self._pbar.config(mode="determinate", maximum=total)
                    self._pbar["value"] = proc
                    pct = proc / total * 100 if total else 0
                    self._lbl_prog.config(
                        text=f"{proc:,} / {total:,} aptameros  ({pct:.0f}%)"
                    )
                elif msg[0] in ("done", "cancelled"):
                    self._finish(msg[1], cancelado=(msg[0] == "cancelled"))
                    return
                elif msg[0] == "crash":
                    self._show_crash(msg[1], msg[2])
                    return
        except queue.Empty:
            pass
        self.after(200, self._poll_queue)

    def _show_crash(self, error_msg, traceback_str):
        """Muestra el error critico con el traceback completo — sin cerrar."""
        self._clear()
        label(self, "Error critico en ITD DOCK", 14, bold=True,
              color="#ef4444").pack(pady=(22, 8))
        label(self, "El proceso termino con una excepcion no controlada.",
              9, color=C_SUBTEXT).pack()

        # Caja de error con scroll
        err_frame = tk.Frame(self, bg="#1e293b")
        err_frame.pack(fill=tk.BOTH, expand=True, padx=22, pady=10)
        err_text = tk.Text(err_frame, bg="#1e293b", fg="#f87171",
                           font=("Courier", 8), state=tk.DISABLED, relief=tk.FLAT,
                           wrap=tk.WORD)
        scroll = ttk.Scrollbar(err_frame, command=err_text.yview)
        err_text.configure(yscrollcommand=scroll.set)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)
        err_text.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)

        err_text.config(state=tk.NORMAL)
        err_text.insert(tk.END, f"Error: {error_msg}\n\n{traceback_str}")
        err_text.config(state=tk.DISABLED)

        label(self, "El paso NO fue marcado como completado.",
              9, color="#f59e0b", bold=True).pack(pady=(0, 4))
        flat_btn(self, "Cerrar", self.destroy,
                 bg="#ef4444", padx=20).pack(pady=10)

    def _finish(self, stats, cancelado):
        # Guardar contenido del log antes de limpiar
        try:
            log_content = self._log.get("1.0", tk.END)
        except Exception:
            log_content = ""

        self._clear()
        csv_path   = stats.get("csv_path", self.output_dir)
        procesados = stats.get("procesados", 0)
        saltados   = stats.get("saltados", 0)
        errores    = stats.get("errores", 0)

        # Logica de resultado
        if cancelado:
            titulo    = "Docking cancelado"
            color     = C_WARN
            btn_bg    = "#64748b"
            on_cerrar = self.destroy
            nota      = "Progreso guardado. Reanudar la proxima vez que abras este paso."
        elif procesados == 0 and saltados == 0:
            # Nada se proceso — probablemente error de configuracion
            titulo    = "Sin resultados"
            color     = "#ef4444"
            btn_bg    = "#ef4444"
            on_cerrar = self.destroy     # NO marcar como completado
            nota      = "No se proceso ningun aptamero. Revisa el log para diagnosticar."
        elif errores == 0:
            titulo    = "Docking completado"
            color     = C_SUCCESS
            btn_bg    = C_SUCCESS
            on_cerrar = self._close_done
            nota      = ""
        else:
            titulo    = "Docking finalizado con errores"
            color     = C_WARN
            btn_bg    = C_WARN
            on_cerrar = self._close_done
            nota      = "Algunos aptameros fallaron. El checkpoint tiene los resultados validos."

        label(self, titulo, 14, bold=True, color=color).pack(pady=(16, 6))

        resumen = tk.Frame(self, bg=C_BG)
        resumen.pack(pady=4)
        for tit, val in [
            ("Procesados en esta sesion:", f"{procesados:,}"),
            ("Saltados (checkpoint):",     f"{saltados:,}"),
            ("Errores:",                   f"{errores:,}"),
            ("CSV de resultados:",         os.path.basename(csv_path)),
        ]:
            fila = tk.Frame(resumen, bg=C_BG)
            fila.pack(anchor="w", pady=1)
            label(fila, tit, 10, color=C_SUBTEXT, bg=C_BG).pack(side=tk.LEFT)
            label(fila, val, 10, bold=True, color=C_TEXT,
                  bg=C_BG).pack(side=tk.LEFT, padx=(8, 0))

        label(self, f"Resultados: {self.output_dir}",
              8, color=C_SUBTEXT, justify=tk.CENTER).pack(pady=4)

        if nota:
            label(self, nota, 9, color=C_SUBTEXT, justify=tk.CENTER,
                  wraplength=520).pack(pady=2)

        # Log colapsado — muestra ultimas lineas para diagnosis
        if log_content.strip():
            log_frame = tk.Frame(self, bg="#1e293b")
            log_frame.pack(fill=tk.BOTH, expand=True, padx=22, pady=(6, 2))
            lt = tk.Text(log_frame, bg="#1e293b", fg="#94a3b8",
                         font=("Courier", 7), state=tk.DISABLED,
                         relief=tk.FLAT, height=6)
            lt.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
            lt.config(state=tk.NORMAL)
            # Solo ultimas 50 lineas para no saturar
            lineas = [l for l in log_content.splitlines() if l.strip()][-50:]
            lt.insert(tk.END, "\n".join(lineas))
            lt.config(state=tk.DISABLED)
            lt.see(tk.END)

        flat_btn(self, "Cerrar", on_cerrar, bg=btn_bg, padx=20).pack(pady=10)

    def _close_done(self):
        self.destroy()
        self.on_done()

    def _cancel(self):
        self._stop.set()

    def _append_log(self, text):
        self._log.config(state=tk.NORMAL)
        self._log.insert(tk.END, text + "\n")
        self._log.see(tk.END)
        self._log.config(state=tk.DISABLED)

    def _clear(self):
        for w in self.winfo_children():
            w.destroy()


# ═════════════════════════════════════════════════════════════════════════════
# DIALOGO: HDOCK
# ═════════════════════════════════════════════════════════════════════════════
class HDockDialog(tk.Toplevel):
    def __init__(self, master, enzyme_clean, enzyme_name,
                 aptamers_dir, output_dir, on_done):
        super().__init__(master)
        self.enzyme_clean = enzyme_clean
        self.enzyme_name  = enzyme_name
        self.aptamers_dir = aptamers_dir
        self.output_dir   = output_dir
        self.on_done      = on_done

        self.title("HDOCK")
        self.geometry("580x560")
        self.resizable(False, False)
        self.grab_set()
        self.configure(bg=C_BG)
        self._q    = queue.Queue()
        self._stop = threading.Event()

        self._build_ui()
        self.after(100, self._poll_queue)

    def _build_ui(self):
        label(self, "HDOCK — Docking Molecular", 14, bold=True).pack(pady=(20, 2))
        label(self, "Solo Linux. No cierres esta ventana hasta que termine.",
              9, color=C_SUBTEXT).pack()

        info = tk.Frame(self, bg=C_BG)
        info.pack(pady=6)
        label(info, f"Enzima:     {self.enzyme_name}", 9, color=C_SUBTEXT, bg=C_BG).pack(anchor="w")
        label(info, f"Aptameros:  {self.aptamers_dir}", 9, color=C_SUBTEXT, bg=C_BG).pack(anchor="w")
        label(info, f"Resultados: {self.output_dir}", 9, color=C_SUBTEXT, bg=C_BG).pack(anchor="w")

        self._btn_start = flat_btn(self, "Iniciar", self._start,
                                   bg=C_ACCENT, padx=20)
        self._btn_start.pack(pady=6)

        self._pbar = ttk.Progressbar(self, mode="indeterminate", length=500)
        self._pbar.pack(pady=(6, 2))
        self._lbl_prog = label(self, "", 9, color=C_SUBTEXT)
        self._lbl_prog.pack()

        log_frame = tk.Frame(self, bg="#1e293b")
        log_frame.pack(fill=tk.BOTH, expand=True, padx=22, pady=6)
        self._log = tk.Text(log_frame, bg="#1e293b", fg="#94a3b8",
                            font=("Courier", 8), state=tk.DISABLED, relief=tk.FLAT)
        self._log.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)

        self._btn_cancel = flat_btn(self, "Cancelar", self._cancel,
                                    bg="#64748b", padx=14, font_size=9)
        self._btn_cancel.pack(pady=4)
        self._btn_cancel.config(state=tk.DISABLED)

    def _start(self):
        self._btn_start.config(state=tk.DISABLED)
        self._btn_cancel.config(state=tk.NORMAL)
        self._pbar.start(12)
        self._lbl_prog.config(text="Iniciando...")
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        def log(msg):
            self._q.put(("log", msg))
        def progress(proc, total):
            self._q.put(("progress", proc, total))

        try:
            stats = run_hdock(
                enzyme_clean_path = self.enzyme_clean,
                aptamers_dir      = self.aptamers_dir,
                output_dir        = self.output_dir,
                log_callback      = log,
                progress_callback = progress,
                stop_event        = self._stop,
                num_cores         = 1,
            )
        except Exception as e:
            import traceback
            self._q.put(("crash", str(e), traceback.format_exc()))
            return

        if self._stop.is_set():
            self._q.put(("cancelled", stats))
        else:
            self._q.put(("done", stats))

    def _poll_queue(self):
        try:
            while True:
                try:
                    msg = self._q.get_nowait()
                except queue.Empty:
                    break
                try:
                    if msg[0] == "log":
                        self._append_log(msg[1])
                    elif msg[0] == "progress":
                        _, proc, total = msg
                        if self._pbar["mode"] == "indeterminate":
                            self._pbar.stop()
                            self._pbar.config(mode="determinate", maximum=total)
                        self._pbar["value"] = proc
                        pct = proc / total * 100 if total else 0
                        self._lbl_prog.config(
                            text=f"{proc:,} / {total:,} aptameros  ({pct:.0f}%)"
                        )
                    elif msg[0] in ("done", "cancelled"):
                        self._finish(msg[1], cancelado=(msg[0] == "cancelled"))
                        return
                    elif msg[0] == "crash":
                        self._show_crash(msg[1], msg[2])
                        return
                except Exception:
                    pass
        except Exception:
            pass
        self.after(200, self._poll_queue)

    def _show_crash(self, error_msg, traceback_str):
        self._clear()
        label(self, "Error critico en HDOCK", 14, bold=True,
              color="#ef4444").pack(pady=(22, 8))
        err_frame = tk.Frame(self, bg="#1e293b")
        err_frame.pack(fill=tk.BOTH, expand=True, padx=22, pady=10)
        err_text = tk.Text(err_frame, bg="#1e293b", fg="#f87171",
                           font=("Courier", 8), state=tk.DISABLED,
                           relief=tk.FLAT, wrap=tk.WORD)
        scroll = ttk.Scrollbar(err_frame, command=err_text.yview)
        err_text.configure(yscrollcommand=scroll.set)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)
        err_text.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)
        err_text.config(state=tk.NORMAL)
        err_text.insert(tk.END, f"Error: {error_msg}\n\n{traceback_str}")
        err_text.config(state=tk.DISABLED)
        label(self, "El paso NO fue marcado como completado.",
              9, color="#f59e0b", bold=True).pack(pady=(0, 4))
        flat_btn(self, "Cerrar", self.destroy, bg="#ef4444", padx=20).pack(pady=10)

    def _finish(self, stats, cancelado):
        try:
            log_content = self._log.get("1.0", tk.END)
        except Exception:
            log_content = ""
        self._clear()

        procesados = stats.get("procesados", 0)
        saltados   = stats.get("saltados", 0)
        errores    = stats.get("errores", 0)
        csv_path   = stats.get("csv_path", self.output_dir)

        if cancelado:
            titulo = "HDOCK cancelado"; color = C_WARN; btn_bg = "#64748b"
            on_cerrar = self.destroy
            nota = "Progreso guardado. Reanuda la proxima vez que abras este paso."
        elif procesados == 0 and saltados == 0:
            titulo = "Sin resultados"; color = "#ef4444"; btn_bg = "#ef4444"
            on_cerrar = self.destroy
            nota = "No se proceso ningun aptamero. Revisa el log."
        elif errores == 0:
            titulo = "HDOCK completado"; color = C_SUCCESS; btn_bg = C_SUCCESS
            on_cerrar = self._close_done; nota = ""
        else:
            titulo = "HDOCK finalizado con errores"; color = C_WARN; btn_bg = C_WARN
            on_cerrar = self._close_done
            nota = "Algunos aptameros fallaron. Revisa execution_errors.log."

        label(self, titulo, 14, bold=True, color=color).pack(pady=(16, 6))
        resumen = tk.Frame(self, bg=C_BG)
        resumen.pack(pady=4)
        for tit, val in [
            ("Procesados:", f"{procesados:,}"),
            ("Saltados (checkpoint):", f"{saltados:,}"),
            ("Errores:", f"{errores:,}"),
            ("CSV:", os.path.basename(csv_path)),
        ]:
            fila = tk.Frame(resumen, bg=C_BG)
            fila.pack(anchor="w", pady=1)
            label(fila, tit, 10, color=C_SUBTEXT, bg=C_BG).pack(side=tk.LEFT)
            label(fila, val, 10, bold=True, color=C_TEXT,
                  bg=C_BG).pack(side=tk.LEFT, padx=(8, 0))

        label(self, f"Resultados: {self.output_dir}",
              8, color=C_SUBTEXT, justify=tk.CENTER).pack(pady=4)
        if nota:
            label(self, nota, 9, color=C_SUBTEXT, justify=tk.CENTER,
                  wraplength=500).pack(pady=2)

        if log_content.strip():
            lf = tk.Frame(self, bg="#1e293b")
            lf.pack(fill=tk.BOTH, expand=True, padx=22, pady=(6, 2))
            lt = tk.Text(lf, bg="#1e293b", fg="#94a3b8",
                         font=("Courier", 7), state=tk.DISABLED,
                         relief=tk.FLAT, height=6)
            lt.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
            lt.config(state=tk.NORMAL)
            lineas = [l for l in log_content.splitlines() if l.strip()][-50:]
            lt.insert(tk.END, "\n".join(lineas))
            lt.config(state=tk.DISABLED)
            lt.see(tk.END)

        flat_btn(self, "Cerrar", on_cerrar, bg=btn_bg, padx=20).pack(pady=10)

    def _close_done(self):
        self.destroy()
        self.on_done()

    def _cancel(self):
        self._stop.set()

    def _append_log(self, text):
        self._log.config(state=tk.NORMAL)
        self._log.insert(tk.END, text + "\n")
        self._log.see(tk.END)
        self._log.config(state=tk.DISABLED)

    def _clear(self):
        for w in self.winfo_children():
            w.destroy()


# ═════════════════════════════════════════════════════════════════════════════
# DIALOGO: HADDOCK3
# ═════════════════════════════════════════════════════════════════════════════
class Haddock3Dialog(tk.Toplevel):
    def __init__(self, master, enzyme_clean, enzyme_name,
                 aptamers_dir, output_dir, on_done):
        super().__init__(master)
        self.enzyme_clean = enzyme_clean
        self.enzyme_name  = enzyme_name
        self.aptamers_dir = aptamers_dir
        self.output_dir   = output_dir
        self.on_done      = on_done

        self.title("HADDOCK3")
        self.geometry("620x640")
        self.resizable(False, False)
        self.grab_set()
        self.configure(bg=C_BG)
        self._q    = queue.Queue()
        self._stop = threading.Event()

        self._build_ui()
        self.after(100, self._poll_queue)

    def _build_ui(self):
        label(self, "HADDOCK3 — Docking Dirigido", 14, bold=True).pack(pady=(20, 2))
        label(self, "Docking por restricciones AIR. Solo Linux. No cierres esta ventana.",
              9, color=C_SUBTEXT).pack()

        info = tk.Frame(self, bg=C_BG)
        info.pack(pady=6)
        label(info, f"Enzima:     {self.enzyme_name}", 9, color=C_SUBTEXT, bg=C_BG).pack(anchor="w")
        label(info, f"Aptameros:  {self.aptamers_dir}", 9, color=C_SUBTEXT, bg=C_BG).pack(anchor="w")
        label(info, f"Resultados: {self.output_dir}", 9, color=C_SUBTEXT, bg=C_BG).pack(anchor="w")

        # ── Sitio activo ──────────────────────────────────────────────────────
        sep = tk.Frame(self, bg="#334155", height=1)
        sep.pack(fill=tk.X, padx=22, pady=(6, 4))

        label(self, "Sitio activo de la enzima", 10, bold=True).pack()
        label(self, "Define los residuos donde el aptamero debe interactuar.",
              8, color=C_SUBTEXT).pack()

        resi_row = tk.Frame(self, bg=C_BG)
        resi_row.pack(pady=(6, 2))
        label(resi_row, "Residuos (separados por comas):", 9, bg=C_BG).pack(side=tk.LEFT, padx=(0, 8))
        self._entry_residuos = tk.Entry(resi_row, width=24, font=("Helvetica", 10),
                                        bg="#1e293b", fg="#e2e8f0", insertbackground="#e2e8f0",
                                        relief=tk.FLAT, bd=4)
        self._entry_residuos.insert(0, "177, 179, 234")
        self._entry_residuos.pack(side=tk.LEFT)

        chain_row = tk.Frame(self, bg=C_BG)
        chain_row.pack(pady=(2, 2))
        label(chain_row, "Cadena de la enzima (chain ID):", 9, bg=C_BG).pack(side=tk.LEFT, padx=(0, 8))
        self._entry_chain = tk.Entry(chain_row, width=4, font=("Helvetica", 10),
                                     bg="#1e293b", fg="#e2e8f0", insertbackground="#e2e8f0",
                                     relief=tk.FLAT, bd=4, justify=tk.CENTER)
        self._entry_chain.insert(0, "A")
        self._entry_chain.pack(side=tk.LEFT)
        label(chain_row, "(la cadena del aptamero siempre sera B)", 8, color=C_SUBTEXT, bg=C_BG).pack(side=tk.LEFT, padx=(6, 0))

        sep2 = tk.Frame(self, bg="#334155", height=1)
        sep2.pack(fill=tk.X, padx=22, pady=(6, 4))
        # ─────────────────────────────────────────────────────────────────────

        self._btn_start = flat_btn(self, "Iniciar", self._start,
                                   bg=C_ACCENT, padx=20)
        self._btn_start.pack(pady=6)

        self._pbar = ttk.Progressbar(self, mode="indeterminate", length=520)
        self._pbar.pack(pady=(4, 2))
        self._lbl_prog = label(self, "", 9, color=C_SUBTEXT)
        self._lbl_prog.pack()

        log_frame = tk.Frame(self, bg="#1e293b")
        log_frame.pack(fill=tk.BOTH, expand=True, padx=22, pady=6)
        self._log = tk.Text(log_frame, bg="#1e293b", fg="#94a3b8",
                            font=("Courier", 8), state=tk.DISABLED, relief=tk.FLAT)
        self._log.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)

        self._btn_cancel = flat_btn(self, "Cancelar", self._cancel,
                                    bg="#64748b", padx=14, font_size=9)
        self._btn_cancel.pack(pady=4)
        self._btn_cancel.config(state=tk.DISABLED)

    def _start(self):
        # Validar residuos
        raw_resi = self._entry_residuos.get().strip()
        try:
            residuos = [int(x.strip()) for x in raw_resi.split(",") if x.strip()]
            if not residuos:
                raise ValueError
        except ValueError:
            messagebox.showerror(
                "Residuos invalidos",
                "Ingresa numeros de residuo separados por comas.\nEjemplo: 177, 179, 234",
                parent=self,
            )
            return

        # Validar cadena
        chain = self._entry_chain.get().strip().upper()
        if not chain:
            messagebox.showerror("Cadena invalida",
                                 "Ingresa el chain ID de la enzima (ej. A).",
                                 parent=self)
            return

        self._active_site_residues = residuos
        self._enzyme_chain = chain

        self._entry_residuos.config(state=tk.DISABLED)
        self._entry_chain.config(state=tk.DISABLED)
        self._btn_start.config(state=tk.DISABLED)
        self._btn_cancel.config(state=tk.NORMAL)
        self._pbar.start(12)
        self._lbl_prog.config(text="Iniciando...")
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        def log(msg):
            self._q.put(("log", msg))
        def progress(proc, total):
            self._q.put(("progress", proc, total))

        try:
            stats = run_haddock3(
                enzyme_clean_path    = self.enzyme_clean,
                aptamers_dir         = self.aptamers_dir,
                output_dir           = self.output_dir,
                active_site_residues = self._active_site_residues,
                enzyme_chain         = self._enzyme_chain,
                log_callback         = log,
                progress_callback    = progress,
                stop_event           = self._stop,
            )
        except Exception as e:
            import traceback
            self._q.put(("crash", str(e), traceback.format_exc()))
            return

        if self._stop.is_set():
            self._q.put(("cancelled", stats))
        else:
            self._q.put(("done", stats))

    def _poll_queue(self):
        try:
            while True:
                try:
                    msg = self._q.get_nowait()
                except queue.Empty:
                    break
                try:
                    if msg[0] == "log":
                        self._append_log(msg[1])
                    elif msg[0] == "progress":
                        _, proc, total = msg
                        if self._pbar["mode"] == "indeterminate":
                            self._pbar.stop()
                            self._pbar.config(mode="determinate", maximum=total)
                        self._pbar["value"] = proc
                        pct = proc / total * 100 if total else 0
                        self._lbl_prog.config(
                            text=f"{proc:,} / {total:,} aptameros  ({pct:.0f}%)"
                        )
                    elif msg[0] in ("done", "cancelled"):
                        self._finish(msg[1], cancelado=(msg[0] == "cancelled"))
                        return
                    elif msg[0] == "crash":
                        self._show_crash(msg[1], msg[2])
                        return
                except Exception:
                    pass
        except Exception:
            pass
        self.after(200, self._poll_queue)

    def _show_crash(self, error_msg, traceback_str):
        self._clear()
        label(self, "Error critico en HADDOCK3", 14, bold=True,
              color="#ef4444").pack(pady=(22, 8))
        err_frame = tk.Frame(self, bg="#1e293b")
        err_frame.pack(fill=tk.BOTH, expand=True, padx=22, pady=10)
        err_text = tk.Text(err_frame, bg="#1e293b", fg="#f87171",
                           font=("Courier", 8), state=tk.DISABLED,
                           relief=tk.FLAT, wrap=tk.WORD)
        scroll = ttk.Scrollbar(err_frame, command=err_text.yview)
        err_text.configure(yscrollcommand=scroll.set)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)
        err_text.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)
        err_text.config(state=tk.NORMAL)
        err_text.insert(tk.END, f"Error: {error_msg}\n\n{traceback_str}")
        err_text.config(state=tk.DISABLED)
        label(self, "El paso NO fue marcado como completado.",
              9, color="#f59e0b", bold=True).pack(pady=(0, 4))
        flat_btn(self, "Cerrar", self.destroy, bg="#ef4444", padx=20).pack(pady=10)

    def _finish(self, stats, cancelado):
        try:
            log_content = self._log.get("1.0", tk.END)
        except Exception:
            log_content = ""
        self._clear()

        procesados = stats.get("procesados", 0)
        saltados   = stats.get("saltados",   0)
        errores    = stats.get("errores",    0)
        csv_path   = stats.get("csv_path",   self.output_dir)

        if cancelado:
            titulo    = "HADDOCK3 cancelado"; color = C_WARN; btn_bg = "#64748b"
            on_cerrar = self.destroy
            nota      = "Progreso guardado. Reanuda la proxima vez que abras este paso."
        elif procesados == 0 and saltados == 0:
            titulo    = "Sin resultados"; color = "#ef4444"; btn_bg = "#ef4444"
            on_cerrar = self.destroy
            nota      = "No se proceso ningun aptamero. Revisa el log."
        elif errores == 0:
            titulo    = "HADDOCK3 completado"; color = C_SUCCESS; btn_bg = C_SUCCESS
            on_cerrar = self._close_done; nota = ""
        else:
            titulo    = "HADDOCK3 finalizado con errores"; color = C_WARN; btn_bg = C_WARN
            on_cerrar = self._close_done
            nota      = "Algunos aptameros fallaron. Revisa execution_errors.log."

        label(self, titulo, 14, bold=True, color=color).pack(pady=(16, 6))
        resumen = tk.Frame(self, bg=C_BG)
        resumen.pack(pady=4)
        for tit, val in [
            ("Procesados:",               f"{procesados:,}"),
            ("Saltados (checkpoint):",    f"{saltados:,}"),
            ("Errores:",                  f"{errores:,}"),
            ("CSV:",                      os.path.basename(csv_path)),
        ]:
            fila = tk.Frame(resumen, bg=C_BG)
            fila.pack(anchor="w", pady=1)
            label(fila, tit, 10, color=C_SUBTEXT, bg=C_BG).pack(side=tk.LEFT)
            label(fila, val, 10, bold=True, color=C_TEXT,
                  bg=C_BG).pack(side=tk.LEFT, padx=(8, 0))

        label(self, f"Resultados: {self.output_dir}",
              8, color=C_SUBTEXT, justify=tk.CENTER).pack(pady=4)
        if nota:
            label(self, nota, 9, color=C_SUBTEXT, justify=tk.CENTER,
                  wraplength=520).pack(pady=2)

        if log_content.strip():
            lf = tk.Frame(self, bg="#1e293b")
            lf.pack(fill=tk.BOTH, expand=True, padx=22, pady=(6, 2))
            lt = tk.Text(lf, bg="#1e293b", fg="#94a3b8",
                         font=("Courier", 7), state=tk.DISABLED,
                         relief=tk.FLAT, height=6)
            lt.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
            lt.config(state=tk.NORMAL)
            lineas = [l for l in log_content.splitlines() if l.strip()][-50:]
            lt.insert(tk.END, "\n".join(lineas))
            lt.config(state=tk.DISABLED)
            lt.see(tk.END)

        flat_btn(self, "Cerrar", on_cerrar, bg=btn_bg, padx=20).pack(pady=10)

    def _close_done(self):
        self.destroy()
        self.on_done()

    def _cancel(self):
        self._stop.set()

    def _append_log(self, text):
        self._log.config(state=tk.NORMAL)
        self._log.insert(tk.END, text + "\n")
        self._log.see(tk.END)
        self._log.config(state=tk.DISABLED)

    def _clear(self):
        for w in self.winfo_children():
            w.destroy()


# ═════════════════════════════════════════════════════════════════════════════
# DIALOGO: DEPENDENCIAS
# ═════════════════════════════════════════════════════════════════════════════
class DepsDialog(tk.Toplevel):
    def __init__(self, master, on_close=None):
        super().__init__(master)
        self.on_close = on_close
        self.title("Dependencias del sistema")
        self.geometry("560x620")
        self.resizable(True, True)
        self.minsize(500, 480)
        self.grab_set()
        self.configure(bg=C_BG)
        self._q = queue.Queue()
        self._build()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build(self):
        self._clear()
        label(self, "Dependencias del sistema", 14, bold=True).pack(pady=(20, 4))
        label(self, "Verifica e instala los componentes necesarios para cada paso.",
              10, color=C_SUBTEXT).pack()

        # Python executable path (ayuda a detectar conflictos de entorno)
        import sys as _sys
        py_path = _sys.executable
        py_frame = tk.Frame(self, bg="#f1f5f9", highlightbackground=C_BORDER,
                            highlightthickness=1)
        py_frame.pack(fill=tk.X, padx=20, pady=(8, 0))
        tk.Label(py_frame, text=f"Python: {py_path}",
                 font=("Courier", 8), bg="#f1f5f9", fg=C_SUBTEXT,
                 anchor="w", wraplength=500, justify=tk.LEFT).pack(
            anchor="w", padx=8, pady=4)

        # ── Tabla de estado con scroll ─────────────────────────────────────────
        table_wrapper = tk.Frame(self, bg=C_BG)
        table_wrapper.pack(fill=tk.BOTH, expand=True, padx=20, pady=(12, 4))

        canvas = tk.Canvas(table_wrapper, bg=C_BG, highlightthickness=0)
        vsb    = ttk.Scrollbar(table_wrapper, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=vsb.set)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        table = tk.Frame(canvas, bg=C_BG)
        win_id = canvas.create_window((0, 0), window=table, anchor="nw")

        def _on_table_resize(e):
            canvas.configure(scrollregion=canvas.bbox("all"))
        def _on_canvas_resize(e):
            canvas.itemconfig(win_id, width=e.width)
        def _on_mousewheel(e):
            canvas.yview_scroll(int(-1 * (e.delta / 120)), "units")

        table.bind("<Configure>", _on_table_resize)
        canvas.bind("<Configure>", _on_canvas_resize)
        canvas.bind_all("<MouseWheel>", _on_mousewheel)
        canvas.bind_all("<Button-4>", lambda e: canvas.yview_scroll(-1, "units"))
        canvas.bind_all("<Button-5>", lambda e: canvas.yview_scroll(1, "units"))

        # Encabezados
        tk.Label(table, text="Dependencia", font=(_FONT, 9, "bold"),
                 bg=C_BG, fg=C_SUBTEXT, anchor="w").grid(
            row=0, column=0, sticky="w", padx=(0, 16), pady=(0, 6))
        tk.Label(table, text="Descripcion", font=(_FONT, 9, "bold"),
                 bg=C_BG, fg=C_SUBTEXT, anchor="w").grid(
            row=0, column=1, sticky="w", pady=(0, 6))
        tk.Label(table, text="Estado", font=(_FONT, 9, "bold"),
                 bg=C_BG, fg=C_SUBTEXT, anchor="w").grid(
            row=0, column=2, sticky="w", padx=(16, 0), pady=(0, 6))

        ttk.Separator(table, orient="horizontal").grid(
            row=1, column=0, columnspan=3, sticky="ew", pady=(0, 8))

        self._status_labels = {}

        for i, dep in enumerate(DEPENDENCIES, start=2):
            tk.Label(table, text=dep["name"], font=(_FONT, 10, "bold"),
                     bg=C_BG, fg=C_TEXT, anchor="w").grid(
                row=i, column=0, sticky="w", padx=(0, 16), pady=4)
            tk.Label(table, text=dep["description"], font=(_FONT, 9),
                     bg=C_BG, fg=C_SUBTEXT, anchor="w", wraplength=240).grid(
                row=i, column=1, sticky="w", pady=4)

            lbl = tk.Label(table,
                           text="...",
                           font=(_FONT, 9, "bold"),
                           fg=C_SUBTEXT,
                           bg=C_BG)
            lbl.grid(row=i, column=2, sticky="w", padx=(16, 0), pady=4)
            self._status_labels[dep["name"]] = lbl

        # Verificar en hilo background para no congelar la UI
        def _do_check():
            status = check_all()
            self._q.put(("status", status))

        threading.Thread(target=_do_check, daemon=True).start()
        self._poll_check()

        # ── Log de instalacion ─────────────────────────────────────────────────
        log_frame = tk.Frame(self, bg="#1e293b")
        log_frame.pack(fill=tk.X, padx=24, pady=(4, 0))
        self._log = tk.Text(log_frame, height=6, bg="#1e293b", fg="#94a3b8",
                            font=("Courier", 8), state=tk.DISABLED, relief=tk.FLAT)
        self._log.pack(fill=tk.X, padx=6, pady=6)

        # ── Botones ────────────────────────────────────────────────────────────
        btn_row = tk.Frame(self, bg=C_BG)
        btn_row.pack(pady=14)

        self._btn_install = flat_btn(
            btn_row, "Instalar dependencias faltantes",
            self._start_install, bg=C_ACCENT, padx=14,
        )
        self._btn_install.pack(side=tk.LEFT, padx=8)

        flat_btn(btn_row, "Re-verificar", self._recheck,
                 bg="#334155", padx=14).pack(side=tk.LEFT, padx=8)

        flat_btn(btn_row, "Cerrar", self._on_close,
                 bg="#64748b", padx=14).pack(side=tk.LEFT, padx=8)

        # El boton se habilita/deshabilita cuando _poll_check recibe los resultados

    def _poll_check(self):
        """Lee resultados del check background y actualiza labels."""
        try:
            while True:
                msg = self._q.get_nowait()
                if msg[0] == "status":
                    status = msg[1]
                    for dep in DEPENDENCIES:
                        lbl = self._status_labels.get(dep["name"])
                        if not lbl:
                            continue
                        if not _platform_ok(dep):
                            lbl.config(text="N/A", fg=C_SUBTEXT)
                        else:
                            ok = status.get(dep["name"], False)
                            lbl.config(
                                text="OK" if ok else "Falta",
                                fg=C_SUCCESS if ok else "#ef4444",
                            )
                    # Solo contar deps que aplican en esta plataforma
                    plat_deps = [d for d in DEPENDENCIES if _platform_ok(d)]
                    if all(status.get(d["name"], False) for d in plat_deps):
                        self._btn_install.config(state=tk.DISABLED, bg=C_DISABLED)
                        self._append_log("Todas las dependencias estan instaladas.")
                    return
        except queue.Empty:
            pass
        self.after(200, self._poll_check)

    # ── Instalacion en hilo separado ───────────────────────────────────────────
    def _start_install(self):
        self._btn_install.config(state=tk.DISABLED, text="Instalando...")
        self._append_log("Iniciando instalacion de dependencias faltantes...")
        t = threading.Thread(target=self._run_install, daemon=True)
        t.start()
        self._poll_queue()

    def _run_install(self):
        def log(line):
            self._q.put(("log", line))

        ok, fail = install_missing(log_callback=log)
        self._q.put(("done", ok, fail))

    def _poll_queue(self):
        try:
            while True:
                msg = self._q.get_nowait()
                if msg[0] == "log":
                    self._append_log(msg[1])
                elif msg[0] == "done":
                    _, ok, fail = msg
                    self._on_install_done(ok, fail)
                    return
        except queue.Empty:
            pass
        self.after(200, self._poll_queue)

    def _on_install_done(self, ok, fail):
        if fail:
            self._append_log(f"\nNo se pudieron instalar: {', '.join(fail)}")
            self._btn_install.config(state=tk.NORMAL, text="Reintentar",
                                     bg="#b45309")
        else:
            self._append_log("\nInstalacion terminada. Verificando...")
            self._btn_install.config(state=tk.DISABLED,
                                     text="Todo instalado", bg=C_DISABLED)
        # Re-verificar en background (cache ya fue invalidado por install_dependency)
        self._recheck()

    def _recheck(self):
        """Vuelve a verificar todas las dependencias en hilo background."""
        for lbl in self._status_labels.values():
            lbl.config(text="...", fg=C_SUBTEXT)

        def _do():
            status = check_all()
            self._q.put(("status", status))

        threading.Thread(target=_do, daemon=True).start()
        self._poll_check()

    # ── Helpers ───────────────────────────────────────────────────────────────
    def _append_log(self, text):
        self._log.config(state=tk.NORMAL)
        self._log.insert(tk.END, text + "\n")
        self._log.see(tk.END)
        self._log.config(state=tk.DISABLED)

    def _on_close(self):
        if self.on_close:
            self.on_close()
        self.destroy()

    def _clear(self):
        for w in self.winfo_children():
            w.destroy()


# ═════════════════════════════════════════════════════════════════════════════
# VENTANA: CONFIGURACION
# ═════════════════════════════════════════════════════════════════════════════
RNA_COMPOSER_REGISTER = "https://rnacomposer.cs.put.poznan.pl/Account/Register"

class ConfigWindow(tk.Toplevel):
    def __init__(self, master, config_data, first_time=False):
        super().__init__(master)
        self.config_data = config_data
        self.first_time  = first_time
        self.title("Configuracion — RNA Composer")
        self.geometry("440x320")
        self.resizable(False, False)
        self.grab_set()
        self.configure(bg=C_BG)
        self._build()

    def _build(self):
        if self.first_time:
            label(self, "Bienvenido a AptaDock", 13, bold=True).pack(pady=(20, 2))
            label(self,
                  "Para continuar necesitas una cuenta en RNA Composer.\n"
                  "Ingresa tus credenciales o registrate en el sitio.",
                  9, color=C_SUBTEXT, justify=tk.CENTER).pack()
        else:
            label(self, "Credenciales RNA Composer", 13, bold=True).pack(pady=(24, 4))
            label(self, "Estas credenciales se usan para enviar secuencias\n"
                  "a la plataforma RNA Composer.",
                  9, color=C_SUBTEXT, justify=tk.CENTER).pack()

        # Link de registro
        link_frame = tk.Frame(self, bg=C_BG)
        link_frame.pack(pady=(10, 0))
        label(link_frame, "¿No tienes cuenta?", 9, color=C_SUBTEXT, bg=C_BG).pack(side=tk.LEFT)
        link = tk.Label(link_frame, text=" Registrate aqui", font=(_FONT, 9, "underline"),
                        fg=C_ACCENT, bg=C_BG, cursor="hand2")
        link.pack(side=tk.LEFT)
        link.bind("<Button-1>", lambda e: self._open_register())

        form = tk.Frame(self, bg=C_BG)
        form.pack(pady=16)

        label(form, "Usuario:", bg=C_BG).grid(row=0, column=0, sticky="e", padx=(0, 10), pady=8)
        self.user_var = tk.StringVar(value=self.config_data.get("rna_user", ""))
        tk.Entry(form, textvariable=self.user_var, width=26,
                 font=("Helvetica", 10)).grid(row=0, column=1)

        label(form, "Contrasena:", bg=C_BG).grid(row=1, column=0, sticky="e", padx=(0, 10), pady=8)
        self.pass_var = tk.StringVar(value=self.config_data.get("rna_password", ""))
        tk.Entry(form, textvariable=self.pass_var, show="*", width=26,
                 font=("Helvetica", 10)).grid(row=1, column=1)

        btn_row = tk.Frame(self, bg=C_BG)
        btn_row.pack(pady=4)
        flat_btn(btn_row, "Guardar", self._save, bg=C_SUCCESS, padx=20).pack(side=tk.LEFT, padx=6)
        if self.first_time:
            flat_btn(btn_row, "Despues", self.destroy, bg="#64748b", padx=12).pack(side=tk.LEFT, padx=6)

    def _open_register(self):
        import webbrowser
        webbrowser.open(RNA_COMPOSER_REGISTER)

    def _save(self):
        self.config_data["rna_user"] = self.user_var.get().strip()
        self.config_data["rna_password"] = self.pass_var.get()
        save_json(CONFIG_FILE, self.config_data)
        messagebox.showinfo("Guardado", "Configuracion guardada.", parent=self)
        self.destroy()


# ═════════════════════════════════════════════════════════════════════════════
# APP PRINCIPAL
# ═════════════════════════════════════════════════════════════════════════════
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("AptaDock — Docking Tripartito de ARN")

        # DPI scaling — Linux Tk usa 72 dpi base; ajustar a DPI real evita UI micro
        if _platform.system() == "Linux":
            try:
                dpi = self.winfo_fpixels("1i")   # pixels por pulgada real
                self.tk.call("tk", "scaling", dpi / 72.0)
            except Exception:
                pass

        self.geometry("900x620")
        self.minsize(860, 560)
        self.configure(bg=C_BG)
        self.config_data = load_json(CONFIG_FILE, {"rna_user": "", "rna_password": ""})
        self._current_screen = None
        self.show_welcome()
        # Chequeo automatico de dependencias al arrancar (en segundo plano)
        self.after(800, self._auto_check_deps)

    def _auto_check_deps(self):
        """Si faltan dependencias al arrancar, abre el dialogo automaticamente."""
        if any_missing():
            DepsDialog(self)

    def show_welcome(self):
        self._switch(WelcomeScreen(self, on_project_ready=self._project_selected))

    def _project_selected(self, project, is_new):
        self._switch(DashboardScreen(
            self, project,
            on_back=self.show_welcome,
            config_data=self.config_data,
        ))
        # Si no hay credenciales configuradas, mostrar dialogo la primera vez
        user = self.config_data.get("rna_user", "").strip()
        pw   = self.config_data.get("rna_password", "").strip()
        if not user or not pw:
            self.after(400, lambda: ConfigWindow(self, self.config_data, first_time=True))

    def _switch(self, new_screen):
        if self._current_screen:
            self._current_screen.destroy()
        self._current_screen = new_screen
        new_screen.pack(fill=tk.BOTH, expand=True)


if __name__ == "__main__":
    app = App()
    app.mainloop()
