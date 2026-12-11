"""Cuadro de mandos de InfraScope: dónde construir un centro de datos en España.

Arranque (desde la raíz del repo):
    python run_pipeline.py     # una vez: genera los datos
    python iniciar.py          # abre la web

El código está en src/cuadro_mandos/ (mapa, tarjetas, menú del proyecto, ranking y estilo).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # raíz del repo: «streamlit run» solo añade src/

from src.cuadro_mandos import app  # noqa: E402

try:
    app.main()
except FileNotFoundError as error:      # falta un dato generado (fuera de Git): se dice cuál y cómo crearlo
    import streamlit as st
    st.error(f"Falta un archivo de datos y la web no puede arrancar.\n\n{error}\n\n"
             "Ejecuta `python run_pipeline.py` para generar los datos que faltan y vuelve a abrir la web con `python iniciar.py`.")
