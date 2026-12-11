"""Sirve el dashboard y la API de InfraScope en un único proceso local."""

import argparse
import os
import re
import socket
import subprocess
from pathlib import Path

import streamlit as st
import uvicorn

from instalar_runtime import preparar_para_servir
from src.api import app

PUERTO_LOCAL = 8504


def crear_servidor():
    """Conecta el ciclo de vida de Streamlit al servidor de la API."""
    dashboard = st.App(Path(__file__).with_name("dashboard.py"))
    app.router.lifespan_context = dashboard.lifespan()
    app.mount("/", dashboard)
    return app


def direccion(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    grupo = parser.add_mutually_exclusive_group()
    grupo.add_argument("--render", action="store_true", help="Usar el PORT del entorno")
    grupo.add_argument("--puerto-prueba", type=int, help="Puerto para comprobaciones internas")
    args = parser.parse_args(argv)
    if args.render:
        host, puerto = "0.0.0.0", os.environ.get("PORT", "")
    else:
        host = "127.0.0.1"
        puerto = PUERTO_LOCAL if args.puerto_prueba is None else args.puerto_prueba
    try:
        puerto = int(puerto)
    except ValueError:
        parser.error("Render requiere un PORT numérico")
    if not 1 <= puerto <= 65535:
        parser.error("El puerto debe estar entre 1 y 65535")
    return host, puerto


def proceso_en_puerto(puerto):
    comando = ["netstat", "-ano", "-p", "tcp"] if os.name == "nt" else [
        "ss", "-ltnp", f"sport = :{puerto}",
    ]
    try:
        salida = subprocess.run(comando, capture_output=True, text=True, timeout=3).stdout
    except (OSError, subprocess.TimeoutExpired):
        return "PID no disponible"
    if os.name == "nt":
        pids = sorted(set(re.findall(
            rf"^\s*TCP\s+\S+:{puerto}\s+\S+\s+LISTENING\s+(\d+)\s*$",
            salida, re.MULTILINE,
        )))
    else:
        pids = sorted(set(re.findall(r"pid=(\d+)", salida)))
    return f"PID {', '.join(pids)}" if pids else "PID no disponible"


def main():
    host, puerto = direccion()
    st.config.set_option("server.headless", True)
    st.config.set_option("browser.gatherUsageStats", False)
    with socket.socket() as escucha:
        if os.name == "nt":
            escucha.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            escucha.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            escucha.bind((host, puerto))
        except OSError as error:
            raise SystemExit(
                f"No se puede escuchar en {host}:{puerto} "
                f"({proceso_en_puerto(puerto)}). {error}"
            ) from None
        preparar_para_servir(Path(__file__).resolve().parents[1])
        servidor = uvicorn.Server(uvicorn.Config(
            crear_servidor(), host=host, port=puerto, lifespan="on", workers=1,
        ))
        servidor.run(sockets=[escucha])


if __name__ == "__main__":
    main()
