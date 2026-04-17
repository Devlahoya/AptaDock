import os
import time
import tempfile

RNAC_URL         = "https://rnacomposer.cs.put.poznan.pl/"
WORKSPACE_URL    = "https://rnacomposer.cs.put.poznan.pl/Account/MyWorkspace"
REFRESH_EVERY    = 50      # refrescar pagina cada N descargas completadas
DOWNLOAD_TIMEOUT = 60      # segundos maximos esperando que un archivo complete
CLICK_DELAY      = 0.8     # segundos entre click y espera
BETWEEN_FILES    = 1.0     # segundos extra entre descargas completadas


# ── Utilidades de conteo real ──────────────────────────────────────────────────
def _archivos_completados(download_dir):
    """Devuelve el conjunto de nombres de archivos completados (sin .crdownload)."""
    if not os.path.isdir(download_dir):
        return set()
    return {
        f for f in os.listdir(download_dir)
        if os.path.isfile(os.path.join(download_dir, f))
        and not f.endswith(".crdownload")
    }


def _esperar_nuevo_archivo(download_dir, antes, timeout=DOWNLOAD_TIMEOUT):
    """
    Espera hasta que aparezca al menos un archivo nuevo completado en download_dir.
    Devuelve True si se descargo, False si expiro el timeout.
    """
    deadline = time.time() + timeout
    while time.time() < deadline:
        ahora = _archivos_completados(download_dir)
        if len(ahora) > len(antes):
            return True
        time.sleep(0.5)
    return False


# ── Funcion principal ──────────────────────────────────────────────────────────
def descargar_workspace(username, password, download_dir,
                        log_callback=None, progress_callback=None, stop_event=None):
    """
    Descarga todos los archivos del workspace de RNA Composer.
    - download_dir    : carpeta destino
    - progress_callback(descargados, total)  — con conteo real de archivos en disco
    Devuelve (descargados_ok, total).
    """
    from selenium import webdriver
    from selenium.webdriver.chrome.service import Service
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support.ui import WebDriverWait
    from selenium.webdriver.support import expected_conditions as EC
    from selenium.common.exceptions import StaleElementReferenceException
    from webdriver_manager.chrome import ChromeDriverManager

    os.makedirs(download_dir, exist_ok=True)

    def log(msg):
        if log_callback:
            log_callback(msg)

    def abortado():
        return stop_event and stop_event.is_set()

    # ── Configurar Chrome ──────────────────────────────────────────────────────
    temp_profile = os.path.join(tempfile.gettempdir(), "chrome_rna_pipeline")

    # Chrome en Windows requiere la ruta con separadores correctos
    download_dir_norm = os.path.normpath(download_dir)

    options = webdriver.ChromeOptions()
    options.add_argument(f"--user-data-dir={temp_profile}")
    options.add_argument("--start-maximized")
    options.add_argument("--log-level=3")
    options.add_argument("--safebrowsing-disable-download-protection")
    options.add_experimental_option("excludeSwitches", ["enable-logging"])
    options.add_experimental_option("prefs", {
        "download.default_directory":          download_dir_norm,
        "download.prompt_for_download":        False,
        "download.directory_upgrade":          True,
        "safebrowsing.enabled":                False,
        "safebrowsing.disable_download_protection": True,
        "profile.default_content_setting_values.automatic_downloads": 1,
    })

    service = Service(ChromeDriverManager().install(), log_output=os.devnull)
    driver  = webdriver.Chrome(service=service, options=options)
    wait    = WebDriverWait(driver, 20)

    def login():
        log("Verificando sesion...")
        driver.get(RNAC_URL)
        try:
            user_inp = wait.until(EC.presence_of_element_located((By.NAME, "j_username")))
            pass_inp = driver.find_element(By.NAME, "j_password")
            login_btn = driver.find_element(
                By.XPATH, "//input[@type='submit' and @value='Log in']")
            user_inp.clear(); user_inp.send_keys(username)
            pass_inp.clear(); pass_inp.send_keys(password)
            login_btn.click()
            wait.until(EC.presence_of_element_located(
                (By.XPATH, "//a[contains(@href, 'Logout')]")))
            log("Sesion iniciada correctamente.")
        except Exception:
            log("Sesion ya activa o pagina distinta, continuando...")

    total      = 0
    descargados = 0  # archivos reales en disco

    try:
        log("Configurando Chrome...")
        login()

        if abortado():
            return descargados, total

        log("Abriendo My Workspace...")
        driver.get(WORKSPACE_URL)
        wait.until(EC.presence_of_element_located(
            (By.XPATH, "//a[contains(@href, '/Account/DownloadResults')]")))

        links = driver.find_elements(
            By.XPATH, "//a[contains(@href, '/Account/DownloadResults')]")
        total = len(links)
        log(f"Archivos detectados en workspace: {total}")

        # ── Auto-reanudacion: contar archivos reales ya en disco ───────────────
        ya_descargados = _archivos_completados(download_dir)
        start_index    = len(ya_descargados)

        if start_index >= total:
            log(f"Ya tienes los {total} archivos. Nada que descargar.")
            descargados = total
            return descargados, total

        log(f"Tienes {start_index} archivos en disco. Reanudando desde indice {start_index}...")
        descargados = start_index

        if progress_callback:
            progress_callback(descargados, total)

        count_since_refresh = 0

        for idx in range(start_index, total):
            if abortado():
                break

            # ── Refrescar pagina cada REFRESH_EVERY para liberar RAM ───────────
            if count_since_refresh >= REFRESH_EVERY:
                log(f"Refrescando pagina ({REFRESH_EVERY} descargas completadas)...")
                driver.get(WORKSPACE_URL)
                wait.until(EC.presence_of_element_located(
                    (By.XPATH, "//a[contains(@href, '/Account/DownloadResults')]")))
                time.sleep(2)
                count_since_refresh = 0
                # Re-login si fue necesario
                if ("Login" in driver.title or
                        not driver.find_elements(
                            By.XPATH, "//a[contains(@href, 'Logout')]")):
                    login()
                    driver.get(WORKSPACE_URL)
                    wait.until(EC.presence_of_element_located(
                        (By.XPATH, "//a[contains(@href, '/Account/DownloadResults')]")))

            # ── Click con reintentos ───────────────────────────────────────────
            XPATH_LINKS = "//a[contains(@href, '/Account/DownloadResults')]"

            descargado_ok = False
            for attempt in range(3):
                if abortado():
                    break
                try:
                    # Fetch inicial para scroll
                    links = driver.find_elements(By.XPATH, XPATH_LINKS)
                    if idx >= len(links):
                        log(f"[{idx+1}/{total}] Enlace no encontrado, saltando.")
                        break

                    driver.execute_script(
                        "arguments[0].scrollIntoView({block: 'center'});", links[idx])
                    time.sleep(CLICK_DELAY)

                    # Re-fetch justo antes del click para evitar stale reference
                    links = driver.find_elements(By.XPATH, XPATH_LINKS)
                    if idx >= len(links):
                        log(f"[{idx+1}/{total}] Enlace desaparecio tras scroll, saltando.")
                        break

                    antes = _archivos_completados(download_dir)
                    links[idx].click()

                    # Esperar a que el archivo aparezca realmente en disco
                    ok = _esperar_nuevo_archivo(download_dir, antes,
                                               timeout=DOWNLOAD_TIMEOUT)
                    if ok:
                        descargados = len(_archivos_completados(download_dir))
                        count_since_refresh += 1
                        log(f"[{idx+1}/{total}] Descargado. Total en disco: {descargados}")
                        if progress_callback:
                            progress_callback(descargados, total)
                        time.sleep(BETWEEN_FILES)
                        time.sleep(1)
                        descargado_ok = True
                        break
                    else:
                        log(f"[{idx+1}/{total}] Timeout en intento {attempt+1} — reintentando...")
                        time.sleep(3)

                except (StaleElementReferenceException, Exception) as e:
                    # Solo primera linea del error, sin stacktrace de chromedriver
                    msg_corto = str(e).split("\n")[0][:120]
                    log(f"Error item {idx+1} (intento {attempt+1}): {msg_corto} — reintentando...")
                    time.sleep(2)
                    if attempt == 2:
                        driver.get(WORKSPACE_URL)
                        wait.until(EC.presence_of_element_located(
                            (By.XPATH, XPATH_LINKS)))

            if not descargado_ok and not abortado():
                log(f"[{idx+1}/{total}] No se pudo descargar tras 3 intentos. Continuando.")

        log("Proceso de descarga finalizado.")
        descargados = len(_archivos_completados(download_dir))
        time.sleep(2)
        return descargados, total

    except Exception as e:
        log(f"Error critico: {e}")
        descargados = len(_archivos_completados(download_dir))
        return descargados, total

    finally:
        try:
            driver.quit()
            log("Navegador cerrado.")
        except Exception:
            pass
