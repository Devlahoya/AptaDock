<div align="center">
  <img src="images/logo_itd.png" alt="ITD Logo" width="180"/>

# AptaDock
### Docking Tripartito de ARN

![Python](https://img.shields.io/badge/Python-3.11-3776AB?style=for-the-badge&logo=python&logoColor=white)
![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20Linux-0078D4?style=for-the-badge&logo=windows&logoColor=white)
![Conda](https://img.shields.io/badge/Conda-Miniconda-44A833?style=for-the-badge&logo=anaconda&logoColor=white)
![GUI](https://img.shields.io/badge/GUI-Tkinter-FF6F00?style=for-the-badge&logo=python&logoColor=white)
![License](https://img.shields.io/badge/License-All%20Rights%20Reserved-red?style=for-the-badge)
![Status](https://img.shields.io/badge/Estado-En%20Desarrollo-yellow?style=for-the-badge)

**Autor:** Ing. Héctor Ramón Martínez de la Hoya  
**© 2026 Todos los derechos reservados**

</div>

---

## ¿Qué hace?

AptaDock automatiza el pipeline completo de diseño y simulación de aptámeros de ARN contra una enzima objetivo, desde la generación de secuencias hasta el docking molecular.

<div align="center">

```
Generar → Filtrar → Enviar a RNA Composer → Limpiar PDB → Docking
```

</div>

| Paso | Módulo | Descripción |
|------|--------|-------------|
| 1 | Proyecto + Enzima | Configura el proyecto y carga la enzima objetivo (.pdb) |
| 2 | Generar Aptámeros | Genera secuencias aleatorias de ARN en CSV y FASTA |
| 3 | Filtrado Termodinámico | Calcula estructura secundaria y energía libre (dG) con RNAfold |
| 4 | Filtrado por dG | Selecciona los N aptámeros con menor energía libre |
| 5 | Calcular G-Score | Detecta potencial de cuadruplex G |
| 6 | Lista RNA Composer | Genera batch .txt para RNA Composer |
| 7 | Limpiar RNA Composer | Limpia el workspace del servidor (opcional) |
| 8 | Enviar a RNA Composer | Envía lotes automáticamente al servidor |
| 9 | Descargar resultados | Descarga los archivos .pdb generados |
| 10 | Limpiar Enzima y Aptámeros | Normaliza cadenas, residuos y HETATM de los PDB |
| 11 | ITD DOCK | Docking FFT+GPU con checkpoint |
| 12 | HDOCK | Docking con HDOCK (solo Linux) |
| 13 | HADDOCK3 | Docking dirigido por restricciones AIR |

---

## Requisitos del sistema

![Windows](https://img.shields.io/badge/Windows-10%2F11-0078D4?style=flat-square&logo=windows)
![Linux](https://img.shields.io/badge/Linux-Ubuntu%2020.04%2B-E95420?style=flat-square&logo=ubuntu&logoColor=white)
![RAM](https://img.shields.io/badge/RAM-8GB%20mínimo-lightgrey?style=flat-square)
![Storage](https://img.shields.io/badge/Almacenamiento-5GB-lightgrey?style=flat-square)

- **Miniconda** (se instala automáticamente en Linux con el script)
- Conexión a internet para la instalación inicial
- Google Chrome (para automatización de RNA Composer)

> ⚠️ Los pasos 12 (HDOCK) y 13 (HADDOCK3) son exclusivos de Linux.

---

## Instalación

### 🐧 Linux

```bash
bash instalar.sh
```

El script instala Miniconda si no está presente, crea el entorno conda `aptadock`, instala todas las dependencias y crea un acceso directo en el Escritorio.

Después de la instalación, abre la app con **doble clic en el ícono AptaDock** del Escritorio.

### 🪟 Windows

1. Instala [Miniconda](https://docs.conda.io/en/latest/miniconda.html)
2. Haz doble clic en **`instalar.bat`**

Para iniciar la app en el futuro: doble clic en **`iniciar.bat`**

---

## Dependencias

![ViennaRNA](https://img.shields.io/badge/ViennaRNA-RNAfold-4CAF50?style=flat-square)
![PyTorch](https://img.shields.io/badge/PyTorch-CPU-EE4C2C?style=flat-square&logo=pytorch&logoColor=white)
![pandas](https://img.shields.io/badge/pandas-Data-150458?style=flat-square&logo=pandas&logoColor=white)
![Selenium](https://img.shields.io/badge/Selenium-WebDriver-43B02A?style=flat-square&logo=selenium&logoColor=white)
![Biopython](https://img.shields.io/badge/Biopython-PDB-00AEFF?style=flat-square)

| Paquete | Uso |
|---------|-----|
| ViennaRNA | Predicción de estructura secundaria (RNAfold) |
| PyTorch (CPU) | Scoring acelerado en docking ITD DOCK |
| pandas | Procesamiento de datos tabulares |
| selenium + webdriver-manager | Automatización de RNA Composer |
| biopython | Lectura y escritura de archivos PDB |
| scipy | Rotaciones 3D para docking |
| Pillow | Interfaz gráfica (logo e imagen de fondo) |
| beautifulsoup4 | Parseo de reportes HADDOCK3 |
| tqdm | Barras de progreso |

---

## Estructura del proyecto

```
AptaDock/
├── main.py                  # Interfaz gráfica principal
├── aptameros.py             # Generación de secuencias
├── filtrado_termodinamico.py
├── filtrado_dg.py
├── gscore.py
├── rna_composer_list.py
├── enviar_rna_composer.py
├── descargar_rna_composer.py
├── postprocesar_descargas.py
├── limpiar_pdb.py
├── amber_params.py
├── itd_dock.py
├── hdock_dock.py
├── haddock3_dock.py
├── dependencies.py
├── images/
│   ├── logo_itd.png
│   └── fondo.png
├── src/
│   └── hdock/               # Binarios HDOCK (Linux)
├── instalar.sh              # Instalador Linux
├── instalar.bat             # Instalador Windows
└── iniciar.bat              # Lanzador Windows
```

---

## Uso

1. Crea un nuevo proyecto o abre uno existente
2. En **Paso 1**, carga el archivo `.pdb` de tu enzima objetivo
3. Sigue los pasos del módulo **Procesamiento de Aptámeros** en orden
4. Una vez completado el Paso 10, usa cualquiera de los **Simuladores de Acoplamiento**

> 💡 Cada paso completado puede desbloquearse y repetirse si es necesario. Si realizas un cambio mayor (nueva enzima, nuevos parámetros), se recomienda crear un **proyecto nuevo**.

---

## Licencia

![License](https://img.shields.io/badge/©%202026-Ing.%20Héctor%20Ramón%20Martínez%20de%20la%20Hoya-red?style=flat-square)

© 2026 Ing. Héctor Ramón Martínez de la Hoya. Todos los derechos reservados.

Este software es de uso académico y no puede ser reproducido, distribuido ni modificado sin autorización expresa del autor. Ver archivo [LICENSE](LICENSE).
