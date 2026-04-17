#!/bin/bash
set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

echo ""
echo " ╔══════════════════════════════════════╗"
echo " ║   AptaDock - Instalacion inicial     ║"
echo " ║   Docking Tripartito de ARN          ║"
echo " ╚══════════════════════════════════════╝"
echo ""

# ── 1. Instalar Miniconda si no existe ────────────────────────────────────────
if ! command -v conda &>/dev/null; then
    echo " [1/6] Miniconda no encontrado. Descargando e instalando..."
    MINICONDA_URL="https://repo.anaconda.com/miniconda/Miniconda3-latest-Linux-x86_64.sh"
    MINICONDA_INSTALLER="/tmp/miniconda_installer.sh"

    curl -fsSL "$MINICONDA_URL" -o "$MINICONDA_INSTALLER" \
        || wget -q "$MINICONDA_URL" -O "$MINICONDA_INSTALLER"

    bash "$MINICONDA_INSTALLER" -b -p "$HOME/miniconda3"
    rm -f "$MINICONDA_INSTALLER"

    # Activar conda para esta sesion
    source "$HOME/miniconda3/etc/profile.d/conda.sh"

    # Agregar al .bashrc para sesiones futuras
    echo 'source "$HOME/miniconda3/etc/profile.d/conda.sh"' >> "$HOME/.bashrc"
    echo " [OK] Miniconda instalado en $HOME/miniconda3"
else
    echo " [1/6] Conda encontrado."
    # Asegurar que conda este disponible en este script
    CONDA_BASE="$(conda info --base 2>/dev/null || echo "$HOME/miniconda3")"
    source "$CONDA_BASE/etc/profile.d/conda.sh" 2>/dev/null || true
fi

# Aceptar terminos de uso de conda
conda config --set auto_accept_tos yes 2>/dev/null || true
conda tos accept 2>/dev/null || true

# ── 2. Crear entorno ──────────────────────────────────────────────────────────
echo ""
echo " [2/6] Creando entorno conda 'aptadock' con Python 3.11..."
conda create -n aptadock python=3.11 -y 2>/dev/null || echo " [INFO] Entorno ya existe, continuando..."

# ── 3. ViennaRNA ──────────────────────────────────────────────────────────────
echo ""
echo " [3/6] Instalando ViennaRNA..."
conda run -n aptadock conda install -c bioconda viennarna -y

# ── 4. PyTorch CPU ────────────────────────────────────────────────────────────
echo ""
echo " [4/6] Instalando PyTorch (CPU)..."
conda run -n aptadock pip install torch --index-url https://download.pytorch.org/whl/cpu

# ── 5. Demas dependencias ─────────────────────────────────────────────────────
echo ""
echo " [5/6] Instalando demas dependencias..."
conda run -n aptadock pip install \
    pandas selenium webdriver-manager \
    biopython tqdm beautifulsoup4 Pillow scipy

# ── 6. Crear acceso directo en el Escritorio ──────────────────────────────────
echo ""
echo " [6/6] Creando acceso directo en el Escritorio..."

# Script lanzador (evita que el usuario use la terminal)
LAUNCHER="$SCRIPT_DIR/iniciar.sh"
cat > "$LAUNCHER" <<EOF
#!/bin/bash
CONDA_BASE="\$(conda info --base 2>/dev/null || echo "\$HOME/miniconda3")"
source "\$CONDA_BASE/etc/profile.d/conda.sh" 2>/dev/null || true
conda run -n aptadock python "$SCRIPT_DIR/main.py"
EOF
chmod +x "$LAUNCHER"

# Archivo .desktop
DESKTOP_FILE="$HOME/Desktop/AptaDock.desktop"
# Algunos distros usan Escritorio en lugar de Desktop
if [ -d "$HOME/Escritorio" ] && [ ! -d "$HOME/Desktop" ]; then
    DESKTOP_FILE="$HOME/Escritorio/AptaDock.desktop"
fi

cat > "$DESKTOP_FILE" <<EOF
[Desktop Entry]
Version=1.0
Type=Application
Name=AptaDock
Comment=Docking Tripartito de ARN
Exec=bash "$LAUNCHER"
Icon=$SCRIPT_DIR/images/logo_itd.png
Terminal=false
Categories=Science;Education;
EOF

chmod +x "$DESKTOP_FILE"

# Instalar tambien en el menu de aplicaciones
APPS_DIR="$HOME/.local/share/applications"
mkdir -p "$APPS_DIR"
cp "$DESKTOP_FILE" "$APPS_DIR/aptadock.desktop"

echo " [OK] Acceso directo creado en el Escritorio"
echo ""
echo " ╔══════════════════════════════════════╗"
echo " ║   Instalacion completa               ║"
echo " ║   Haz doble clic en AptaDock         ║"
echo " ║   en tu Escritorio para iniciar.     ║"
echo " ╚══════════════════════════════════════╝"
echo ""
