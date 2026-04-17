import random
import csv


def generar_aptamero(longitud):
    return ''.join(random.choices(['A', 'U', 'G', 'C'], k=longitud))


def generar_lista_aptameros_unicos(n, min_len, max_len, progress_callback=None, stop_event=None):
    aptameros = set()
    intentos = 0
    ultimo_reporte = 0

    while len(aptameros) < n and intentos < n * 10:
        if stop_event and stop_event.is_set():
            break
        seq = generar_aptamero(random.randint(min_len, max_len))
        if seq not in aptameros:
            aptameros.add(seq)
        intentos += 1

        encontrados = len(aptameros)
        if progress_callback and encontrados - ultimo_reporte >= 50_000:
            progress_callback(encontrados, n)
            ultimo_reporte = encontrados

    aptameros = list(aptameros)
    return [(f"aptamer_{i+1}", seq) for i, seq in enumerate(aptameros)]


def guardar_csv(aptameros, filename):
    with open(filename, 'w', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['idaptamero', 'secuencia'])
        for apt_id, seq in aptameros:
            writer.writerow([apt_id, seq])


def guardar_fasta(aptameros, filename):
    with open(filename, 'w') as f:
        for apt_id, seq in aptameros:
            f.write(f">{apt_id}\n{seq}\n")
