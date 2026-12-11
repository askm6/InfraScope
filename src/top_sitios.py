"""Los mejores sitios de España para un CPD según los 7 modelos por factor (issue #115).

No calcula nada nuevo: usa la misma nota que la web (`modelos_reales.municipios`, media ponderada de las notas de
los 7 modelos por factor) con el proyecto por defecto del cuadro de mandos (la misma inversión, plazo, refrigeración
y prioridad «Equilibrada» con los que se abre la web). Igual que el ranking de provincias de la web, cada sitio es el
mejor municipio de una provincia (con suelo industrial) y se ordenan de mejor a peor nota.

Uso desde la raíz del proyecto:
    python -m src.top_sitios            # Top 3
    python -m src.top_sitios --top 10
"""
import argparse
import logging
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))


def proyecto_por_defecto():
    """El proyecto con el que arranca el cuadro de mandos (barra.DEFECTO)."""
    from src.cuadro_mandos import barra, datos
    defecto = barra.DEFECTO
    prioridad = defecto[barra.PRIORIDAD_CLAVE]
    return datos.Proyecto(defecto[barra.INVERSION], defecto[barra.ANIOS], defecto[barra.REFRIGERACION],
                          datos.pesos_como_tupla(prioridad.pesos))


def mejores_sitios(cuantos=3):
    """Los `cuantos` mejores sitios: el mejor municipio de cada una de las mejores provincias (municipio, provincia, nota)."""
    from src.cuadro_mandos import modelos_reales
    ranking = modelos_reales.ranking_provincias(modelos_reales.municipios(proyecto_por_defecto()))
    return (ranking.head(cuantos)[["codigo_ine_recomendado", "municipio_recomendado", "provincia", "nota"]]
            .rename(columns={"codigo_ine_recomendado": "codigo_ine", "municipio_recomendado": "municipio"})
            .reset_index(drop=True))


def texto_top(cuantos=3):
    """El Top en líneas de texto, listo para imprimir."""
    lineas = ["Mejores sitios de España para un CPD (nota de 0 a 100, media de los 7 modelos por factor):"]
    for posicion, fila in mejores_sitios(cuantos).iterrows():
        lineas.append(f"  {posicion + 1}. {fila['municipio']} ({fila['provincia']}): {fila['nota']:.1f}")
    return "\n".join(lineas)


def main(argumentos=None):
    parser = argparse.ArgumentParser(description="Mejores sitios para un CPD con los 7 modelos por factor")
    parser.add_argument("--top", type=int, default=3, help="cuántos sitios imprime (por defecto 3)")
    args = parser.parse_args(argumentos)
    logging.disable(logging.WARNING)          # streamlit avisa de que no hay servidor al importar los módulos de la web
    try:
        print(texto_top(args.top))
    except (FileNotFoundError, ImportError) as error:
        print(f"No se puede calcular el Top: faltan datos ({error}). Ejecuta: python run_pipeline.py")
        return 1
    except Exception as error:        # ModelosPendientes u otro fallo de datos: se dice, no se inventa nada
        print(f"No se puede calcular el Top: {error}. Ejecuta: python run_pipeline.py")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
