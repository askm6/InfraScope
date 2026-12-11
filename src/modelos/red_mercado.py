"""Factores nuevos para el mejor sitio de un CPD: «energía» municipal, «transporte», «cobertura digital»,
«capital humano», «mercado/demanda» y «paro». Los datos de transporte, cobertura y capital humano los prepara
src/factores_extra.py (`python run_pipeline.py`).

Ninguno usa los CPD que ya existen (sin fuga): salen de la red de REE, de las subestaciones de
OpenStreetMap, del mix eléctrico autonómico, de la población, del paro y de las coordenadas.

  energia         Sustituye a la nota de energía de notas_factores.csv, que mezclaba la red con el mix regional
                  y hacía que las renovables autonómicas (un dato por comunidad, igual para todos sus
                  municipios) decidieran la mitad de la nota. Ahora hay dos partes, y la nota es
                      energia = (1 - p) · conexión + p · mix regional       (p = mejor_sitio.energia.peso_mix_regional)
                  con p pequeño (config.yaml; 0,2 es una PROPUESTA justificada técnicamente, no un dato):
                    - energia_conexion (MUNICIPAL, lo que decide si un CPD grande puede enchufarse):
                        · nudo_con_capacidad_disp_rdt_demanda_mw  MW libres de demanda en el nudo con capacidad
                                                                  más cercano (más es mejor, logaritmo)
                        · nudo_con_capacidad_km                   distancia a ese nudo (menos es mejor, logaritmo)
                        · subestacion_osm_km                      distancia a la subestación más cercana de
                                                                  OpenStreetMap (menos es mejor, logaritmo)
                      Fuente: data/silver/red_electrica_municipios.parquet (src/red_electrica.py).
                    - energia_mix (REGIONAL, contexto de energía limpia y autosuficiencia):
                        · renovable_pct, autoabastecimiento_pct  (un valor por comunidad autónoma)
                  Sin ningún dato del nudo (Ceuta y Melilla) no hay nota de conexión: la subestación sola no basta.
                  Esta fusión sustituye al antiguo factor «red_electrica»: así la red no cuenta dos veces.
                  No hay demanda eléctrica municipal real para comparar con la capacidad del nudo:
                  demanda_mwh_estimada es una estimación autonómica repartida, y no se usa.
  agua            Sustituye a la nota de agua de notas_factores.csv (solo coste y pérdidas de la red). Ahora suma
                  el estado actual de los embalses de la cuenca y su sequía histórica (src/factores_extra.py).
  mercado         Cuánta demanda hay alrededor (media de sus indicadores con dato, 0-100):
                    - poblacion_50km          habitantes a menos de 50 km, el municipio incluido (logaritmo)
                    - dist_ciudad_grande_km   distancia a la ciudad de más de 100.000 habitantes más cercana
                                              (0 si lo es; menos es mejor, logaritmo)
                  Fórmula de Pol (src/modelos_pol.py, rama modelos-pol): solo población y coordenadas.
                  La distancia es en línea recta (el mar no cuenta).

  paro            Más paro = más nota (más empleo creado por el CPD). Un solo indicador, sin logaritmo:
                    - tasa_paro_aprox   paro registrado medio anual / población TOTAL del padrón × 100 (tabla
                                        integrada, SEPE; src/paro.py). Es APROXIMADA: el divisor es toda la
                                        población, no la activa, y es paro registrado, no la tasa de la EPA.
                  Su peso por defecto es 0 en todos los perfiles (config.yaml, mejor_sitio.pesos_adicionales).

Cada indicador se prepara igual que en el resto del proyecto (viabilidad_olalla.preparar_indicador:
logaritmo, recorte de los percentiles 1 y 99 y escala mínimo-máximo; con «resta» se invierte). Si
a un municipio le faltan indicadores, se promedian los que tiene; si no tiene ninguno, la nota queda
vacía (no se inventa ni se rellena con el municipio vecino).

Uso (desde la raíz del proyecto):
    python run_pipeline.py --solo red_mercado      # crea data/gold/notas_red_mercado.csv y muestra la cobertura
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from src import lago
from src.modelos.viabilidad_olalla import Indicador, preparar_indicador

RAIZ = Path(__file__).resolve().parents[2]
RUTA_NOTAS = RAIZ / "data" / "gold" / "notas_red_mercado.csv"

RADIO_MERCADO_KM = 50
HABITANTES_CIUDAD_GRANDE = 100_000
RADIO_TIERRA_KM = 6371.0
BLOQUE = 500                     # municipios por bloque al calcular distancias (para no llenar la memoria)

INDICADORES = {
    "energia_conexion": [("nudo_con_capacidad_disp_rdt_demanda_mw", "suma", "log"),
                         ("nudo_con_capacidad_km", "resta", "log"),
                         ("subestacion_osm_km", "resta", "log")],
    "energia_mix": [("renovable_pct", "suma", "ninguna"), ("autoabastecimiento_pct", "suma", "log")],
    "mercado": [("poblacion_50km", "suma", "log"), ("dist_ciudad_grande_km", "resta", "log")],
    "paro": [("tasa_paro_aprox", "suma", "ninguna")],
    # Nota de transporte nueva (sustituye a la de notas_factores.csv, que solo miraba los aeropuertos)
    "transporte": [("indice_accesibilidad_aerea", "suma", "ninguna"), ("autopista_km", "resta", "log"),
                   ("puerto_km", "resta", "log")],
    # Telecomunicaciones SIN fuga: cobertura real de fibra, 1 Gbps y 5G (no usa los CPD que ya existen)
    "cobertura_digital": [("cob_ftth", "suma", "ninguna"), ("cob_1gbps", "suma", "ninguna"),
                          ("cob_5g", "suma", "ninguna")],
    # Agua: añade a los dos indicadores de siempre (coste y pérdidas de la red) los embalses de la cuenca y las sequías
    "agua": [("coste_unitario_eur_m3", "resta", "ninguna"), ("pct_perdidas_reales", "resta", "ninguna"),
             ("llenado_actual_cuenca_pct", "suma", "ninguna"), ("llenado_minimo_cuenca_pct", "suma", "ninguna")],
    "nodos_internet": [("ixp_km", "resta", "log")],      # distancia a los puntos neutros de Internet (backbone)
    "capital_humano": [("pct_superior", "suma", "ninguna"), ("pct_mayores_65", "resta", "ninguna")],
}
COLUMNAS_RED = ["nudo_con_capacidad_disp_rdt_demanda_mw", "nudo_con_capacidad_km", "subestacion_osm_km"]
PESO_MIX_POR_DEFECTO = 0.2        # solo si config.yaml no dice otra cosa (mejor_sitio.energia.peso_mix_regional)


def distancias_km(lat1, lon1, lat2, lon2):
    """Distancia por la superficie de la Tierra (fórmula del haversine), en km."""
    lat1, lon1, lat2, lon2 = (np.radians(v) for v in (lat1, lon1, lat2, lon2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 2 * RADIO_TIERRA_KM * np.arcsin(np.sqrt(a))


def contexto_mercado(tabla: pd.DataFrame) -> pd.DataFrame:
    """Población a menos de 50 km (él incluido) y distancia a la ciudad de más de 100.000 habitantes más
    cercana (0 si lo es). Vacío si falta la población o la posición del municipio."""
    lat, lon = tabla["latitud"].to_numpy(float), tabla["longitud"].to_numpy(float)
    poblacion = tabla["poblacion"].astype(float).to_numpy()
    grandes = np.nan_to_num(poblacion) >= HABITANTES_CIUDAD_GRANDE
    cercana, distancia = np.full(len(tabla), np.nan), np.full(len(tabla), np.nan)
    for inicio in range(0, len(tabla), BLOQUE):
        trozo = slice(inicio, inicio + BLOQUE)
        d = distancias_km(lat[trozo, None], lon[trozo, None], lat[None, :], lon[None, :])
        cercana[trozo] = np.where(d <= RADIO_MERCADO_KM, np.nan_to_num(poblacion)[None, :], 0).sum(axis=1)
        if grandes.any():
            distancia[trozo] = d[:, grandes].min(axis=1)
    sin_posicion = np.isnan(lat) | np.isnan(lon) | np.isnan(poblacion)
    cercana[sin_posicion] = np.nan
    distancia[sin_posicion] = np.nan
    return pd.DataFrame({"poblacion_50km": cercana, "dist_ciudad_grande_km": np.round(distancia, 1)}, index=tabla.index)


def cargar_entradas() -> pd.DataFrame:
    """codigo_ine con todos los indicadores de estos factores (sin ninguna columna de CPD)."""
    base = lago.leer("tabla_integrada", ["codigo_ine", "municipio", "codigo_provincia", "poblacion", "latitud", "longitud", "tasa_paro_aprox",
                                             "renovable_pct", "autoabastecimiento_pct", "coste_unitario_eur_m3"])
    base = base.drop_duplicates("codigo_ine").reset_index(drop=True)
    red = lago.leer("red_electrica_municipios", ["codigo_ine", *COLUMNAS_RED]).drop_duplicates("codigo_ine")
    tabla = base.merge(red, on="codigo_ine", how="left", validate="one_to_one")
    from src import factores_extra
    if not factores_extra.RUTA_SALIDA.exists():
        raise FileNotFoundError(f"Falta {factores_extra.RUTA_SALIDA.relative_to(RAIZ)}. Se genera con `python run_pipeline.py`.")
    extra = pd.read_csv(factores_extra.RUTA_SALIDA, dtype={"codigo_ine": str}, encoding="utf-8")
    tabla = tabla.merge(extra, on="codigo_ine", how="left", validate="one_to_one")
    aereo = lago.leer("aeropuertos_municipios", ["codigo_ine", "indice_accesibilidad_aerea"]).drop_duplicates("codigo_ine")
    tabla = tabla.merge(aereo, on="codigo_ine", how="left", validate="one_to_one")
    perdidas = lago.leer("agua_suministro_municipios", ["codigo_ine", "pct_perdidas_reales"]).drop_duplicates("codigo_ine")
    tabla = tabla.merge(perdidas, on="codigo_ine", how="left", validate="one_to_one")
    return pd.concat([tabla, contexto_mercado(tabla)], axis=1)


def nota_de_factor(tabla: pd.DataFrame, indicadores) -> pd.Series:
    """Media (0-100) de los indicadores con dato de cada municipio; vacía si no tiene ninguno."""
    valores = []
    for columna, sentido, transformacion in indicadores:
        preparado = preparar_indicador(tabla, Indicador(columna, sentido, transformacion))
        if preparado is not None:                   # un indicador constante no diferencia a nadie
            valores.append(preparado)
    if not valores:
        return pd.Series(np.nan, index=tabla.index)
    return pd.concat(valores, axis=1).mean(axis=1) * 100


def peso_mix_regional() -> float:
    """Parte de la nota de energía que da el mix regional (config.yaml, mejor_sitio.energia.peso_mix_regional)."""
    from src.modelos import mejor_sitio
    valor = (mejor_sitio.cargar_configuracion().get("mejor_sitio", {}).get("energia") or {}).get(
        "peso_mix_regional", PESO_MIX_POR_DEFECTO)
    if not 0 <= float(valor) <= 1:
        raise ValueError("mejor_sitio.energia.peso_mix_regional debe estar entre 0 y 1")
    return float(valor)


def fusionar_energia(conexion: pd.Series, mix: pd.Series, peso_mix: float) -> pd.Series:
    """(1 - p)·conexión + p·mix. Si falta una de las dos partes se usa la otra; si faltan las dos, queda vacía."""
    peso_conexion = (1 - peso_mix) * conexion.notna()
    peso_otro = peso_mix * mix.notna()
    total = peso_conexion + peso_otro
    suma = conexion.fillna(0) * peso_conexion + mix.fillna(0) * peso_otro
    return (suma / total).where(total > 0)


def calcular_notas(tabla: pd.DataFrame | None = None, peso_mix: float | None = None) -> pd.DataFrame:
    """codigo_ine, municipio, codigo_provincia y las notas 0-100: nota_energia (fusión), nota_energia_conexion,
    nota_energia_mix, nota_mercado y nota_paro."""
    tabla = cargar_entradas() if tabla is None else tabla
    notas = {f"nota_{factor}": nota_de_factor(tabla, indicadores) for factor, indicadores in INDICADORES.items()}
    # Sin ningún dato del nudo de REE (Ceuta y Melilla) la conexión solo se apoyaría en la subestación de OSM:
    # no basta para decir si un CPD grande puede enchufarse, así que queda sin nota (como en viabilidad_olalla).
    sin_nudo = tabla[["nudo_con_capacidad_disp_rdt_demanda_mw", "nudo_con_capacidad_km"]].isna().all(axis=1)
    notas["nota_energia_conexion"] = notas["nota_energia_conexion"].where(~sin_nudo)
    notas["nota_energia"] = fusionar_energia(notas["nota_energia_conexion"], notas["nota_energia_mix"],
                                             peso_mix_regional() if peso_mix is None else peso_mix)
    columnas = ["nota_energia", "nota_energia_conexion", "nota_energia_mix", "nota_transporte", "nota_agua", "nota_mercado", "nota_paro",
                "nota_cobertura_digital", "nota_nodos_internet", "nota_capital_humano"]
    return pd.concat([tabla[["codigo_ine", "municipio", "codigo_provincia"]],
                      pd.DataFrame(notas)[columnas]], axis=1)


def cobertura(tabla: pd.DataFrame, notas: pd.DataFrame) -> pd.DataFrame:
    """Municipios con dato en cada indicador y con nota en cada factor."""
    filas = [{"dato": columna, "con_dato": int(tabla[columna].notna().sum()), "total": len(tabla)}
             for _, columna in ((f, c) for f, lista in INDICADORES.items() for c, *_ in lista)]
    filas += [{"dato": f"nota_{factor}", "con_dato": int(notas[f"nota_{factor}"].notna().sum()), "total": len(notas)}
              for factor in ["energia", *INDICADORES]]
    resultado = pd.DataFrame(filas)
    resultado["pct"] = (100 * resultado["con_dato"] / resultado["total"]).round(1)
    return resultado


def generar(ruta: Path = RUTA_NOTAS) -> pd.DataFrame:
    tabla = cargar_entradas()
    notas = calcular_notas(tabla)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    notas.to_csv(ruta, index=False, encoding="utf-8-sig")
    return notas


def main() -> int:
    pd.set_option("display.width", 200)
    try:
        tabla = cargar_entradas()
    except FileNotFoundError as error:
        print(f"ERROR: {error}")
        return 1
    notas = calcular_notas(tabla)
    RUTA_NOTAS.parent.mkdir(parents=True, exist_ok=True)
    notas.to_csv(RUTA_NOTAS, index=False, encoding="utf-8-sig")
    print(f"Guardado en {RUTA_NOTAS.relative_to(RAIZ)} ({len(notas)} municipios)")
    print("\nCobertura (municipios con dato; los vacíos no se rellenan):")
    print(cobertura(tabla, notas).to_string(index=False))
    print("\nNotas (0-100):")
    print(notas.filter(like="nota_").describe().loc[["min", "50%", "max"]].round(1).to_string())
    return 0


if __name__ == "__main__":
    sys.exit(main())
