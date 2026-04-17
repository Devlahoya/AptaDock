import os
import time
import tempfile

RNAC_URL   = "https://rnacomposer.cs.put.poznan.pl/"
BATCH_SIZE = 10


# ── Lectura del archivo batch ─────────────────────────────────────────────────
def leer_secuencias(txt_path):
    """
    Lee el archivo batch .txt y devuelve lista de bloques, donde cada bloque
    es el texto de UNA secuencia (>id / secuencia / estructura).
    """
    with open(txt_path, "r", encoding="utf-8") as f:
        lines = f.read().splitlines()

    sequences = []
    temp = []
    for line in lines:
        if line.startswith(">") and temp:
            bloque = [l for l in temp if l.strip()]
            if bloque:
                sequences.append("\n".join(bloque))
            temp = [line]
        else:
            temp.append(line)

    if temp:
        bloque = [l for l in temp if l.strip()]
        if bloque:
            sequences.append("\n".join(bloque))

    return sequences


# ── Envio principal ───────────────────────────────────────────────────────────
def enviar_a_rna_composer(
    username,
    password,
    txt_path,
    log_callback=None,
    progress_callback=None,
    stop_event=None,
):
    """
    Inicia sesion en RNA Composer y envia las secuencias del archivo batch
    en grupos de BATCH_SIZE.

    progress_callback(batch_actual, total_batches, seqs_enviadas, total_seqs)
    log_callback(str)
    stop_event: threading.Event para cancelacion.

    Devuelve (batches_ok, batches_fail).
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

    def abortado():
        return stop_event and stop_event.is_set()

    driver = None
    batches_ok = 0
    batches_fail = 0

    try:
        # ── Configurar Chrome ──────────────────────────────────────────────────
        log("Configurando Chrome...")
        temp_profile = os.path.join(tempfile.gettempdir(), "chrome_rna_pipeline")
        options = webdriver.ChromeOptions()
        options.add_argument(f"--user-data-dir={temp_profile}")
        options.add_argument("--start-maximized")
        options.add_argument("--log-level=3")
        options.add_experimental_option("excludeSwitches", ["enable-logging"])

        service = Service(ChromeDriverManager().install(),
                          log_output=os.devnull)
        driver  = webdriver.Chrome(service=service, options=options)
        wait    = WebDriverWait(driver, 30)
        log("Chrome iniciado correctamente.")

        if abortado():
            return batches_ok, batches_fail

        # ── Login ──────────────────────────────────────────────────────────────
        log("Abriendo RNA Composer...")
        driver.get(RNAC_URL)
        time.sleep(2)

        try:
            user_input = wait.until(EC.presence_of_element_located((By.NAME, "j_username")))
            pass_input = wait.until(EC.presence_of_element_located((By.NAME, "j_password")))
            login_btn  = wait.until(EC.element_to_be_clickable(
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
            log(f"Aviso login: {e}")
            log("Continuando (es posible que la sesion ya estuviera activa)...")

        if abortado():
            return batches_ok, batches_fail

        # ── Leer secuencias ────────────────────────────────────────────────────
        log(f"Leyendo archivo: {os.path.basename(txt_path)}")
        sequences   = leer_secuencias(txt_path)
        total_seqs  = len(sequences)
        total_batches = (total_seqs + BATCH_SIZE - 1) // BATCH_SIZE
        log(f"{total_seqs:,} secuencias | {total_batches} batches de {BATCH_SIZE}")

        # ── Enviar batches ─────────────────────────────────────────────────────
        for i in range(0, total_seqs, BATCH_SIZE):
            if abortado():
                break

            batch      = sequences[i : i + BATCH_SIZE]
            batch_num  = i // BATCH_SIZE + 1
            log(f"\nBatch {batch_num}/{total_batches} ({len(batch)} secuencias)...")

            driver.get(RNAC_URL)

            try:
                # Reset si existe
                try:
                    reset_btn = wait.until(EC.element_to_be_clickable(
                        (By.XPATH, "//input[@value='Reset' and @type='button']")))
                    driver.execute_script("arguments[0].scrollIntoView(true);", reset_btn)
                    time.sleep(0.4)
                    reset_btn.click()
                    time.sleep(1.5)
                except Exception:
                    pass

                # Pegar secuencias
                textarea = wait.until(EC.presence_of_element_located((By.ID, "input")))
                textarea.clear()
                textarea.send_keys("\n".join(batch))

                # Compose
                compose_btn = wait.until(EC.element_to_be_clickable(
                    (By.XPATH, "//input[@name='send' and @type='submit' and @value='Compose']")))
                driver.execute_script("arguments[0].scrollIntoView(true);", compose_btn)
                time.sleep(0.4)
                compose_btn.click()

                wait.until(lambda d: d.current_url != RNAC_URL)
                log(f"Batch {batch_num} enviado OK.")
                batches_ok += 1

            except Exception as e:
                log(f"Error en batch {batch_num}: {e}")
                batches_fail += 1

            if progress_callback:
                seqs_enviadas = min(i + BATCH_SIZE, total_seqs)
                progress_callback(batch_num, total_batches, seqs_enviadas, total_seqs)

            time.sleep(5)

        log("\nProceso finalizado.")
        return batches_ok, batches_fail

    except Exception as e:
        log(f"Error general: {e}")
        return batches_ok, batches_fail

    finally:
        if driver:
            try:
                driver.quit()
                log("Navegador cerrado.")
            except Exception:
                pass
