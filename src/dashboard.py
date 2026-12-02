"""Cuadro de mandos de InfraScope: dónde construir un centro de datos en España.

Arranque (desde la raíz del repo):
    python -m src.cuadro_mandos.preparar_datos      # una vez: prepara los datos desde la capa Gold
    streamlit run src/dashboard.py

El código está en src/cuadro_mandos/ (mapa, tarjetas, menú del proyecto, ranking y estilo).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # raíz del repo: «streamlit run» solo añade src/

from src.cuadro_mandos import app  # noqa: E402

app.main()
