"""Arranca el cuadro de mandos con los 7 modelos por factor y dice cuál es el mejor sitio de España para un CPD.

Uso (desde la raíz del proyecto):
    python iniciar.py                    # comprueba los datos, imprime el Top 3 de sitios y abre la web
    python iniciar.py --puerto 8600      # otro puerto (por defecto 8501, o el siguiente libre)

Solo comprueba que existen los datos y arranca la web. Los datos y el ranking los genera
`python run_pipeline.py` (no se inventa ninguno: si falta algo, este script lo dice).
"""
import argparse
import logging
import socket
import os
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
PUERTO_POR_DEFECTO = 8501
PUERTOS_A_PROBAR = 20


def datos_que_faltan() -> list[str]:
    """Archivos que necesita la web con los 7 modelos por factor y que faltan (se generan con `python run_pipeline.py`)."""
    from src.cuadro_mandos import contrato
    from src.modelos import modelos_por_factor, viabilidad_olalla
    obligatorios = [modelos_por_factor.RUTA_NOTAS, RAIZ / "data" / "gold" / f"{viabilidad_olalla.NOMBRE_MUNICIPIOS}.parquet",
                    RAIZ / "data" / "processed" / "objetivo_cpd.csv"]
    return [r.relative_to(RAIZ).as_posix() for r in obligatorios if not r.exists()] + \
           [str(a) for a in contrato.archivos_que_faltan()]


def puerto_libre(puerto: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as conexion:
        return conexion.connect_ex(("127.0.0.1", puerto)) != 0


def buscar_chrome() -> str | None:
    """Ruta de chrome.exe en las ubicaciones habituales de Windows (None si no está instalado)."""
    carpetas = [os.environ.get(v) for v in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
    rutas = [Path(c) / "Google" / "Chrome" / "Application" / "chrome.exe" for c in carpetas if c]
    return next((str(r) for r in rutas if r.exists()), None)


def abrir_navegador(puerto: int) -> None:
    """Espera a que la web responda y la abre una sola vez en Chrome (o en el navegador por defecto si no hay Chrome)."""
    for _ in range(120):                       # hasta ~60 s
        if not puerto_libre(puerto):
            break
        time.sleep(0.5)
    else:
        return
    url = f"http://localhost:{puerto}"
    chrome = buscar_chrome()
    if chrome:
        webbrowser.register("chrome", None, webbrowser.BackgroundBrowser(chrome))
        webbrowser.get("chrome").open(url)
    else:
        print("No se ha encontrado Chrome: abro la web en el navegador por defecto.")
        webbrowser.open(url)


def elegir_puerto(pedido: int | None) -> int | None:
    """El puerto pedido (error si está ocupado) o el primero libre desde el 8501."""
    if pedido is not None:
        return pedido if puerto_libre(pedido) else None
    return next((p for p in range(PUERTO_POR_DEFECTO, PUERTO_POR_DEFECTO + PUERTOS_A_PROBAR) if puerto_libre(p)), None)


def main() -> int:
    parser = argparse.ArgumentParser(description="Cuadro de mandos con los 7 modelos por factor: el mejor sitio de España para un CPD")
    parser.add_argument("--puerto", type=int, help=f"puerto de la web (por defecto {PUERTO_POR_DEFECTO} o el siguiente libre)")
    argumentos = parser.parse_args()
    sys.path.insert(0, str(RAIZ))
    logging.disable(logging.WARNING)      # streamlit avisa de que no hay servidor al importar los módulos de la web

    faltan = datos_que_faltan()
    if faltan:
        print("Faltan datos para arrancar:")
        for archivo in faltan:
            print(f"  - {archivo}")
        print("No se inventa ningún dato. Ejecuta: python run_pipeline.py (y después vuelve a ejecutar python iniciar.py).")
        return 1

    from src import top_sitios                  # el mejor sitio de España con los 7 modelos, antes de abrir la web
    try:
        print(top_sitios.texto_top(3) + "\n")
    except Exception as error:                  # el Top es solo informativo: si falla, la web se abre igualmente
        print(f"(No se ha podido calcular el Top 3: {error})\n")

    puerto = elegir_puerto(argumentos.puerto)
    if puerto is None:
        print("El puerto está ocupado. Prueba con otro: python iniciar.py --puerto 8600")
        return 1
    print(f"Abriendo la web en http://localhost:{puerto}  (Ctrl+C para pararla)")
    orden = [sys.executable, "-m", "streamlit", "run", "src/dashboard.py", "--server.port", str(puerto),
             "--server.headless", "true"]       # Streamlit no abre el navegador: lo abre abrir_navegador (Chrome)
    threading.Thread(target=abrir_navegador, args=(puerto,), daemon=True).start()
    try:
        return subprocess.call(orden, cwd=RAIZ)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
