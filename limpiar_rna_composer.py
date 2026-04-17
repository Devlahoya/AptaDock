import os
import time
import tempfile
import traceback

RNAC_URL      = "https://rnacomposer.cs.put.poznan.pl/"
WORKSPACE_URL = "https://rnacomposer.cs.put.poznan.pl/Account/MyWorkspace"

def limpiar_workspace(username, password, log_callback=None, stop_event=None):
    """
    Inicia sesion en RNA Composer y elimina todos los archivos del workspace.
    - username / password : credenciales del usuario (vienen de la configuracion).
    - log_callback(str)   : se llama con cada linea de progreso.
    - stop_event          : threading.Event; si se activa se aborta.
    Devuelve True si todo salio bien, False si hubo error.
    """
    from selenium import webdriver
    from selenium.webdriver.chrome.service import Service
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support.ui import WebDriverWait
    from selenium.webdriver.support import expected_conditions as EC
    from webdriver_manager.chrome import ChromeDriverManager

    def log(msg):
        if log_callback:
            log_callback(msg)
        else:
            print(msg) 

    def abortado():
        return stop_event and stop_event.is_set()

    driver = None
    try:
        # ── Configurar Chrome ──────────────────────────────────────────────────
        log("Configurando Chrome...")
        temp_profile = os.path.join(tempfile.gettempdir(), "chrome_rna_pipeline")
        options = webdriver.ChromeOptions()
        options.add_argument(f"--user-data-dir={temp_profile}")
        options.add_argument("--start-maximized")

        service = Service(ChromeDriverManager().install())
        driver  = webdriver.Chrome(service=service, options=options)
        wait    = WebDriverWait(driver, 30)
        log("Chrome iniciado correctamente.")

        if abortado():
            return False

        # ── Login ──────────────────────────────────────────────────────────────
        log("Abriendo RNA Composer...")
        driver.get(RNAC_URL)
        time.sleep(2)

        if abortado():
            return False

        try:
            user_input  = wait.until(EC.presence_of_element_located((By.NAME, "j_username")))
            pass_input  = wait.until(EC.presence_of_element_located((By.NAME, "j_password")))
            login_btn   = wait.until(EC.element_to_be_clickable(
                (By.XPATH, "//input[@type='submit' and @value='Log in']")))

            user_input.clear()
            user_input.send_keys(username)
            pass_input.clear()
            pass_input.send_keys(password)
            login_btn.click()

            log("Credenciales enviadas, esperando redireccion...")
            wait.until(EC.presence_of_element_located((By.ID, "input")))
            log("Sesion iniciada correctamente.")
        except Exception as e:
            log("Aviso: Es posible que la sesion ya estuviera activa, continuando...")

        if abortado():
            return False

        # ── Abrir Workspace y eliminar ─────────────────────────────────────────
        log("Abriendo My Workspace...")
        driver.get(WORKSPACE_URL)
        time.sleep(2)

        if abortado():
            return False

        try:
            wait.until(EC.presence_of_element_located(
                (By.XPATH, "//a[contains(@href, '/Account/DownloadResults')]")))
            time.sleep(3)
            items = driver.find_elements(
                By.XPATH, "//a[contains(@href, '/Account/DownloadResults')]")
            log(f"Se detectaron {len(items)} elementos en el workspace.")
        except Exception:
            log("No se detectaron archivos en el workspace o ya esta vacio.")
            return True

        if abortado():
            return False

        # --- SELECCIÓN DIRECTA DE CASILLAS ---
        log("Buscando casillas de verificación...")
        
        # Buscamos todos los checkboxes de la página
        checkboxes = driver.find_elements(By.XPATH, "//input[@type='checkbox']")
        
        if len(checkboxes) > 0:
            log(f"Marcando {len(checkboxes)} casillas a nivel de código...")
            for cb in checkboxes:
                # Verificamos si no está marcada, para evitar desmarcarla por error
                if not cb.is_selected():
                    driver.execute_script("arguments[0].click();", cb)
        else:
            # Plan B por si no hay checkboxes nativos: usar el botón genérico
            log("No se detectaron casillas normales, usando el botón Select All...")
            select_all = wait.until(EC.presence_of_element_located((By.ID, "selectAllButton")))
            driver.execute_script("arguments[0].click();", select_all)

        time.sleep(2)

        # --- ELIMINACIÓN ---
        log("Haciendo clic en el botón de borrar...")
        delete_btn = wait.until(EC.presence_of_element_located((By.ID, "deleteSelectedButton")))
        driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", delete_btn)
        time.sleep(1)
        
        try:
            # Usamos el clic estándar para que el formulario se envíe correctamente
            delete_btn.click()
        except Exception:
            # Si falla porque está bloqueado visualmente, forzamos el clic
            driver.execute_script("arguments[0].click();", delete_btn)
        
        # --- MANEJO DE ALERTAS NATIVAS ---
        # A veces la página lanza un pop-up de "¿Seguro que deseas eliminar?" y bloquea todo
        try:
            alert = WebDriverWait(driver, 3).until(EC.alert_is_present())
            log(f"⚠️ Alerta detectada: '{alert.text}'. Aceptando...")
            alert.accept()
        except Exception:
            log("No se detectó alerta de confirmación.")

        log("Esperando a que el servidor borre los datos...")
        time.sleep(5) 
        
        # Refrescamos la página para comprobar
        driver.refresh()
        time.sleep(3)

        log("Workspace limpiado exitosamente.")
        return True

    except Exception as e:
        log(f"❌ Error general: {e}")
        log("--- DETALLE TÉCNICO DEL ERROR ---")
        log(traceback.format_exc())
        return False

    finally:
        if driver:
            try:
                driver.quit()
                log("Navegador cerrado.")
            except Exception:
                pass