"""Nota de viabilidad de 1 a 10 por municipio, explicable y con la calidad de sus datos (issue #56).

Cómo se calcula (más detalle en docs/puntuacion.md):
  1. Cada indicador se pasa a una escala de 0 a 1 según su puesto entre todos los municipios (0 el peor,
     1 el mejor; en los que «más es peor», al revés). Si todos valen lo mismo, 0,5 para todos.
  2. Cada dimensión es la media de sus indicadores con dato. Si no tiene ninguno, vale 0,5 (ni a favor
     ni en contra) y se avisa.
  3. La nota es 1 + 9 × (media de las dimensiones con los pesos del perfil elegido).

Además de la nota da la cobertura de datos, qué dimensiones no tienen datos, cuáles son estimadas y si
el resultado es suficiente: sin ningún dato de una dimensión crítica (config.yaml), no lo es.

Uso (desde la raíz del proyecto):
    python -m src.scoring                     # nota con todos los perfiles -> data/gold/puntuacion.parquet
"""
import sys
from pathlib import Path

import pandas as pd
import yaml

RAIZ = Path(__file__).resolve().parents[1]
CONFIG = RAIZ / "config" / "config.yaml"
SALIDA = RAIZ / "data" / "gold" / "puntuacion.parquet"

NEUTRO = 0.5                   # lo que vale un indicador o una dimensión sin información
NOTA_MIN, NOTA_MAX = 1, 10
DECIMALES = 2
PERFIL_BASE = "equilibrada"

# Qué indicadores forman cada dimensión y si «más es mejor» (los mismos que usa el cuadro de mandos)
INDICADORES = {
    "energia": [("renovable_pct", True), ("autoabastecimiento_pct", True)],
    "agua": [("coste_unitario_eur_m3", False), ("pct_perdidas_reales", False)],
    "clima": [("tm_media", False), ("dias_calor_30", False)],
    "telecomunicaciones": [("n_cpd_50km", True), ("redes_max_50km", True)],
    "suelo_y_riesgos": [("indice_riesgo", False), ("superficie_km2", True)],
    "transporte": [("indice_accesibilidad_aerea", True)],
    "socioeconomico": [("poblacion", True), ("crec_10a_pct", True)],
    "regulatorio_ambiental": [("puntuacion_ambiental", True)],
}
ETIQUETAS = {"energia": "Energía", "agua": "Agua", "clima": "Clima", "telecomunicaciones": "Conectividad",
             "suelo_y_riesgos": "Suelo y riesgos", "transporte": "Transporte", "socioeconomico": "Socioeconomía",
             "regulatorio_ambiental": "Medio ambiente"}


# ---------------- Configuración: perfiles de prioridad ----------------

def _config():
    with open(CONFIG, encoding="utf-8") as archivo:
        return yaml.safe_load(archivo)


def perfiles():
    """{nombre: {dimensión: peso}} de config.yaml: «equilibrada» (pesos_score) y perfiles_prioridad."""
    config = _config()
    return {PERFIL_BASE: dict(config["pesos_score"]), **{n: dict(p) for n, p in config["perfiles_prioridad"].items()}}


def pesos_de(nombre):
    todos = perfiles()
    if nombre not in todos:
        raise KeyError(f"El perfil «{nombre}» no existe. Hay: {', '.join(todos)}.")
    return todos[nombre]


def dimensiones_criticas():
    return tuple(_config()["dimensiones_criticas"])


def validar_pesos(pesos, dimensiones):
    """Pesos de las dimensiones normalizados para que sumen 1, con errores claros si no valen."""
    desconocidas = sorted(set(pesos) - set(dimensiones))
    if desconocidas:
        raise ValueError(f"Dimensión desconocida en los pesos: {', '.join(desconocidas)}.")
    negativos = {d: p for d, p in pesos.items() if p < 0}
    if negativos:
        raise ValueError(f"Los pesos no pueden ser negativos: {negativos}.")
    total = sum(pesos.values())
    if total == 0:
        raise ValueError("Los pesos suman 0: al menos una dimensión tiene que pesar algo.")
    return {d: pesos.get(d, 0) / total for d in dimensiones}


# ---------------- Cálculo ----------------

def escala_indicador(valores, mas_es_mejor):
    """De 0 (el peor) a 1 (el mejor) según el puesto entre los que tienen dato; los empates comparten
    el puesto medio. Sin dato, NaN. Si todos valen lo mismo, NEUTRO para todos."""
    con_dato = valores.notna().sum()
    if valores.nunique() <= 1 or con_dato < 2:
        return valores.where(valores.isna(), NEUTRO).astype(float)
    escala = (valores.rank(method="average") - 1) / (con_dato - 1)
    return escala if mas_es_mejor else 1 - escala


def _etiqueta(dimension):
    return ETIQUETAS.get(dimension, dimension)


def _lista(mascara, dimensiones):
    """Por fila, las etiquetas de las dimensiones marcadas, separadas por comas."""
    return [", ".join(_etiqueta(d) for d, si in zip(dimensiones, fila) if si) for fila in mascara.to_numpy()]


def puntuar(tabla, pesos, indicadores=INDICADORES, criticas=None):
    """Nota de 1 a 10 de cada fila de `tabla` (que lleva las columnas de los indicadores y, si las hay,
    las marcas estimado_<dimensión>). Devuelve codigo_ine, nota, dim_<dimensión> (0-10), cobertura_pct,
    dimensiones_sin_datos, dimensiones_estimadas, suficiente y motivo."""
    dimensiones = list(indicadores)
    pesos = validar_pesos(pesos, dimensiones)
    criticas = dimensiones_criticas() if criticas is None else tuple(criticas)
    faltan = sorted({c for d in dimensiones for c, _ in indicadores[d]} - set(tabla.columns))
    if faltan:
        raise ValueError(f"Faltan columnas de indicadores en la tabla: {', '.join(faltan)}.")

    escalas, sin_datos, disponibles, total = {}, {}, 0, 0
    for dimension, lista in indicadores.items():
        partes = pd.concat([escala_indicador(tabla[c], mas) for c, mas in lista], axis=1)
        disponibles = disponibles + partes.notna().sum(axis=1)
        total += len(lista)
        sin_datos[dimension] = partes.isna().all(axis=1)
        escalas[dimension] = partes.mean(axis=1, skipna=True).fillna(NEUTRO)
    escalas, sin_datos = pd.DataFrame(escalas), pd.DataFrame(sin_datos)

    media = sum(escalas[d] * p for d, p in pesos.items())
    estimadas = pd.DataFrame({d: tabla.get(f"estimado_{d}", pd.Series(False, index=tabla.index)).fillna(False).astype(bool)
                              for d in dimensiones})
    criticas_sin_datos = sin_datos[[d for d in criticas if d in sin_datos]]
    suficiente = ~criticas_sin_datos.any(axis=1) if len(criticas_sin_datos.columns) else pd.Series(True, index=tabla.index)
    motivo = [f"Sin datos de {texto}" if texto else "" for texto in _lista(criticas_sin_datos, list(criticas_sin_datos))]

    resultado = pd.DataFrame({
        "codigo_ine": tabla["codigo_ine"].to_numpy() if "codigo_ine" in tabla else tabla.index.to_numpy(),
        "nota": (NOTA_MIN + (NOTA_MAX - NOTA_MIN) * media).round(DECIMALES).to_numpy(),
        **{f"dim_{d}": (escalas[d] * 10).round(DECIMALES).to_numpy() for d in dimensiones},
        "cobertura_pct": (disponibles / total * 100).round(1).to_numpy(),
        "dimensiones_sin_datos": _lista(sin_datos, dimensiones),
        "dimensiones_estimadas": _lista(estimadas, dimensiones),
        "suficiente": suficiente.to_numpy(),
        "motivo": motivo,
    })
    return resultado


def comparar_perfiles(tabla, top=10):
    """Cómo cambia el orden con cada perfil: correlación de Spearman de su nota con la de «equilibrada» y
    los `top` mejores municipios de cada uno."""
    base = puntuar(tabla, pesos_de(PERFIL_BASE))["nota"]
    filas = {}
    for nombre, pesos in perfiles().items():
        resultado = puntuar(tabla, pesos)
        mejores = resultado.sort_values(["nota", "codigo_ine"], ascending=[False, True]).head(top)
        filas[nombre] = {"correlacion_con_equilibrada": round(float(base.corr(resultado["nota"], method="spearman")), 4),
                         "mejores": ", ".join(mejores["codigo_ine"].astype(str))}
    return pd.DataFrame.from_dict(filas, orient="index")


# ---------------- Datos reales ----------------

def cargar_indicadores():
    """Los 8.132 municipios con sus indicadores, desde la capa Gold y Silver del lago (los mismos datos que
    el cuadro de mandos, incluido el relleno con el municipio más cercano de clima y riesgos)."""
    from src.cuadro_mandos.preparar_datos import anadir_estimados, tabla_base
    return anadir_estimados(tabla_base())


def main():
    tabla = cargar_indicadores()
    partes = []
    for nombre, pesos in perfiles().items():
        partes.append(puntuar(tabla, pesos).assign(perfil=nombre))
    resultado = pd.concat(partes, ignore_index=True)
    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    resultado.to_parquet(SALIDA, index=False)
    base = resultado[resultado["perfil"] == PERFIL_BASE]
    print(f"{len(base)} municipios · nota media {base['nota'].mean():.2f} · "
          f"{(~base['suficiente']).sum()} con datos insuficientes -> {SALIDA}")
    print(comparar_perfiles(tabla)[["correlacion_con_equilibrada"]].to_string())
    return 0


if __name__ == "__main__":
    sys.exit(main())
