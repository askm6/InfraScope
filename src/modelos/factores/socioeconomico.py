"""Modelo de idoneidad de CPD del factor «Socioeconómico» (issue #115).

Regresión logística entrenada solo con las variables de este factor (partición 80/20 por
provincia). Ejecutar solo este modelo:
    python -m src.modelos.factores.socioeconomico
"""
from src.modelos.modelos_por_factor import ejecutar_factor

FACTOR = "socioeconomico"
NOMBRE = "Socioeconómico"
COLUMNAS = [
    "poblacion",
    "densidad_hab_km2",
    "crec_10a_pct",
    "tasa_paro_aprox",
    "porcentaje_trabaja_fuera_municipio",
]
AVISO = ""


def main():
    ejecutar_factor(FACTOR, COLUMNAS)


if __name__ == "__main__":
    main()
