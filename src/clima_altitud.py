"""Clima de cada municipio corregido por la altitud.

Solo 29 municipios tienen estación meteorológica con datos descargados. El resto heredaba el clima del municipio
con estación más cercano (src/modelos/viabilidad_olalla.py), sin mirar la altitud: Teruel (unos 900 m) tomaba el de
València (a nivel del mar, a 115 km) y salía mucho más calurosa de lo que es.

Qué hace este módulo (el método y sus límites están en docs/modelos.md):
  1. Altitud de cada municipio: Wikidata (propiedad P2044, altitud del núcleo) y, donde Wikidata no tiene valor,
     la altitud del modelo digital del terreno Copernicus GLO-90 en sus coordenadas (API pública de Open-Meteo).
  2. Temperatura media: se corrige con el gradiente térmico estándar de la atmósfera (ISA), -6,5 °C por cada 1.000 m
     (SUPUESTO citado de la OACI/ISO 2533; el gradiente real varía con la estación y la zona).
     tm_municipio = tm_estación + (-6,5 / 1000) × (altitud_municipio − altitud_estación).
  3. Días de calor (≥ 30 °C): con la misma diferencia de temperatura, cada mes se recalcula con la relación observada
     en las 29 estaciones entre la temperatura máxima media del mes (tm_max) y sus días con máxima ≥ 30 °C (nt_30),
     una curva creciente (regresión isotónica) por mes del año. Solo se suma la diferencia al valor de la estación.
  4. Los municipios con estación propia (a menos de KM_MISMO_MUNICIPIO) conservan su valor medido, sin corregir.

Uso desde la raíz del proyecto:
    python run_pipeline.py --solo clima_altitud           # baja las altitudes que falten y comprueba
    python run_pipeline.py --solo clima_altitud --forzar  # las vuelve a bajar (Wikidata y Open-Meteo, sin clave)
Datos (fuera de Git; pueden faltar): data/raw/municipios/wikidata_altitud_municipios.csv,
openmeteo_altitud_dem_municipios.csv y data/raw/aemet/aemet_mensual.csv.
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]
RUTA_WIKIDATA = RAIZ / "data" / "raw" / "municipios" / "wikidata_altitud_municipios.csv"
RUTA_DEM = RAIZ / "data" / "raw" / "municipios" / "openmeteo_altitud_dem_municipios.csv"
RUTA_MENSUAL = RAIZ / "data" / "raw" / "aemet" / "aemet_mensual.csv"

GRADIENTE_C_POR_M = -6.5 / 1000     # atmósfera estándar ISA (OACI, ISO 2533): la temperatura baja 6,5 °C por km
UMBRAL_CALOR_C = 30                 # nt_30 de AEMET: días con temperatura máxima ≥ 30 °C
KM_MISMO_MUNICIPIO = 0.5            # igual que viabilidad_olalla: más lejos, el dato es de otro municipio


def _numero(serie: pd.Series) -> pd.Series:
    """AEMET escribe a veces '35.8(28)' (valor y día): se queda con el número."""
    return pd.to_numeric(serie.astype(str).str.extract(r"^\s*(-?\d+(?:\.\d+)?)")[0], errors="coerce")


def leer_altitudes() -> pd.DataFrame:
    """codigo_ine, altitud_m y origen_altitud ('Wikidata' o 'MDT Copernicus'). Sin dato queda fuera: no se inventa."""
    for ruta in (RUTA_WIKIDATA, RUTA_DEM):
        if not ruta.exists():
            raise FileNotFoundError(f"Falta {ruta.relative_to(RAIZ)} (datos de altitud; ver docs/modelos.md).")
    wiki = pd.read_csv(RUTA_WIKIDATA, dtype={"codigo_ine": str}, encoding="utf-8-sig")
    wiki = wiki.assign(origen_altitud="Wikidata")
    dem = pd.read_csv(RUTA_DEM, dtype={"codigo_ine": str}, encoding="utf-8-sig")
    dem = dem.rename(columns={"altitud_dem_m": "altitud_m"}).assign(origen_altitud="MDT Copernicus")
    dem = dem[~dem["codigo_ine"].isin(wiki["codigo_ine"])]
    return pd.concat([wiki, dem], ignore_index=True)


def curvas_dias_de_calor() -> dict:
    """Por mes del año (1-12), regresión isotónica de nt_30 (días ≥ 30 °C) sobre tm_max (máxima media del mes) con
    todos los meses de las estaciones. Devuelve {mes: IsotonicRegression}."""
    from sklearn.isotonic import IsotonicRegression
    if not RUTA_MENSUAL.exists():
        raise FileNotFoundError(f"Falta {RUTA_MENSUAL.relative_to(RAIZ)} (datos mensuales de AEMET).")
    mensual = leer_mensual()
    curvas = {}
    for mes, grupo in mensual.groupby("mes"):
        curvas[int(mes)] = IsotonicRegression(increasing=True, out_of_bounds="clip").fit(grupo["tm_max"], grupo["nt_30"])
    return curvas


def leer_mensual() -> pd.DataFrame:
    """Meses con tm_max y nt_30: codigo_ine, mes (1-12), tm_max, nt_30."""
    datos = pd.read_csv(RUTA_MENSUAL, encoding="utf-8-sig", dtype=str, usecols=["codigo_ine", "fecha", "tm_max", "nt_30"])
    datos["tm_max"], datos["nt_30"] = _numero(datos["tm_max"]), _numero(datos["nt_30"])
    datos["mes"] = pd.to_numeric(datos["fecha"].str.split("-").str[1], errors="coerce")
    datos = datos.dropna(subset=["tm_max", "nt_30", "mes"])
    datos["codigo_ine"] = datos["codigo_ine"].str.zfill(5)
    return datos


def cambio_dias_de_calor(mensual_estacion: pd.DataFrame, curvas: dict, delta_c: float) -> float:
    """Días de calor al año que se ganan (+) o pierden (−) en una estación si su temperatura cambia delta_c grados:
    suma de los 12 meses de curva(tm_max + delta) − curva(tm_max), con la tm_max media de cada mes de la estación.
    Meses sin datos en la estación no suman."""
    clima_mensual = mensual_estacion.groupby("mes")["tm_max"].mean()
    return float(sum(curvas[int(m)].predict([t + delta_c])[0] - curvas[int(m)].predict([t])[0]
                     for m, t in clima_mensual.items() if int(m) in curvas))


def tabla_clima() -> pd.DataFrame:
    """Clima de los 8.132 municipios: codigo_ine, tm_media, dias_calor_30, ajustado_altitud (bool), estimado (bool),
    altitud_m, origen_altitud, estacion (municipio con estación de donde sale) y diferencia_altitud_m."""
    from src import lago
    from src.modelos.viabilidad_olalla import rellenar_con_cercano
    municipios = lago.leer("tabla_integrada", ["codigo_ine", "municipio", "latitud", "longitud"])
    clima = lago.leer("clima", ["codigo_ine", "municipio", "tm_media", "dias_calor_30", "altitud_estacion"])
    origen = clima.dropna(subset=["tm_media", "dias_calor_30", "altitud_estacion"]).merge(
        municipios[["codigo_ine", "latitud", "longitud"]], on="codigo_ine")   # solo estaciones con las tres cifras
    tabla = municipios.copy()
    for columna in ("tm_media", "dias_calor_30", "altitud_estacion"):
        tabla[columna], estacion, km = rellenar_con_cercano(tabla, origen, columna)
    tabla["estacion"], tabla["km_estacion"] = estacion, km
    tabla["estimado"] = tabla["km_estacion"] > KM_MISMO_MUNICIPIO
    tabla = tabla.merge(leer_altitudes(), on="codigo_ine", how="left", validate="one_to_one")
    tabla["diferencia_altitud_m"] = tabla["altitud_m"] - tabla["altitud_estacion"]
    tabla["ajustado_altitud"] = tabla["estimado"] & tabla["diferencia_altitud_m"].notna()

    curvas, mensual = curvas_dias_de_calor(), leer_mensual()
    codigo_de = clima.set_index("municipio")["codigo_ine"]            # de la estación (municipio) a su código
    por_estacion = {c: g for c, g in mensual.groupby("codigo_ine")}
    delta = (GRADIENTE_C_POR_M * tabla["diferencia_altitud_m"]).where(tabla["ajustado_altitud"], 0.0)
    cambio_dias = {}
    for i in tabla.index[tabla["ajustado_altitud"]]:
        clave = (tabla.at[i, "estacion"], round(float(delta[i]), 1))
        if clave not in cambio_dias:
            datos = por_estacion.get(codigo_de.get(clave[0]))
            cambio_dias[clave] = cambio_dias_de_calor(datos, curvas, clave[1]) if datos is not None else np.nan
        tabla.at[i, "cambio_dias"] = cambio_dias[clave]
    tabla["cambio_dias"] = tabla.get("cambio_dias", np.nan)
    sin_curva = tabla["ajustado_altitud"] & tabla["cambio_dias"].isna()
    tabla.loc[sin_curva, "ajustado_altitud"] = False                     # sin datos mensuales de la estación: no se toca
    tabla["tm_media"] = tabla["tm_media"] + delta.where(tabla["ajustado_altitud"], 0.0)
    tabla["dias_calor_30"] = (tabla["dias_calor_30"] + tabla["cambio_dias"].where(tabla["ajustado_altitud"], 0.0)).clip(lower=0)
    return tabla[["codigo_ine", "municipio", "tm_media", "dias_calor_30", "estimado", "ajustado_altitud", "altitud_m",
                  "origen_altitud", "estacion", "km_estacion", "diferencia_altitud_m"]]


def nota_clima(tabla: pd.DataFrame | None = None) -> pd.Series:
    """Nota de clima 0-100 por codigo_ine con el mismo cálculo de viabilidad_olalla (recorte por percentiles, más
    temperatura = peor) pero con los datos corregidos por altitud."""
    from src.modelos import viabilidad_olalla as v
    tabla = tabla_clima() if tabla is None else tabla
    config = v.cargar_configuracion()
    valores = [v.preparar_indicador(tabla, i, config.recorte_percentiles) for i in config.indicadores["clima"]
               if i.columna in tabla.columns]
    nota = v.a_nota(pd.concat([x for x in valores if x is not None], axis=1).mean(axis=1))
    return pd.Series(nota.to_numpy(), index=tabla["codigo_ine"].astype(str).to_numpy())


def descargar_altitudes() -> None:
    """Descarga las altitudes (sin clave): Wikidata para los municipios que la tienen y, para el resto, el modelo digital
    del terreno de Open-Meteo en sus coordenadas. Escribe los dos CSV de data/raw/municipios. Tarda un par de minutos
    (Open-Meteo limita las peticiones: se reintenta con pausas)."""
    import time

    import requests
    from src import lago
    q = "SELECT ?ine ?alt WHERE { ?m wdt:P31 wd:Q2074737 ; wdt:P772 ?ine ; wdt:P2044 ?alt }"
    r = requests.get("https://query.wikidata.org/sparql", params={"query": q, "format": "json"},
                     headers={"User-Agent": "infrascope-proyecto-academico/1.0"}, timeout=120)
    r.raise_for_status()
    wiki = pd.DataFrame([(b["ine"]["value"].zfill(5), float(b["alt"]["value"])) for b in r.json()["results"]["bindings"]],
                        columns=["codigo_ine", "altitud_m"]).groupby("codigo_ine", as_index=False)["altitud_m"].median()
    RUTA_WIKIDATA.parent.mkdir(parents=True, exist_ok=True)
    wiki.to_csv(RUTA_WIKIDATA, index=False, encoding="utf-8-sig")
    municipios = lago.leer("municipios", ["codigo_ine", "latitud", "longitud"])
    falta = municipios[~municipios["codigo_ine"].isin(wiki["codigo_ine"])].reset_index(drop=True)
    alturas = []
    for i in range(0, len(falta), 100):
        lote = falta.iloc[i:i + 100]
        for _ in range(12):
            r = requests.get("https://api.open-meteo.com/v1/elevation", timeout=60, params={
                "latitude": ",".join(f"{x:.5f}" for x in lote["latitud"]), "longitude": ",".join(f"{x:.5f}" for x in lote["longitud"])})
            if r.status_code == 200:
                break
            time.sleep(30)
        r.raise_for_status()
        alturas += r.json()["elevation"]
        time.sleep(3)
    falta.assign(altitud_dem_m=alturas)[["codigo_ine", "altitud_dem_m"]].to_csv(RUTA_DEM, index=False, encoding="utf-8-sig")


def main() -> int:
    if "--descargar" in sys.argv:
        descargar_altitudes()
        print(f"Altitudes guardadas en {RUTA_WIKIDATA.parent.relative_to(RAIZ)}")
    try:
        tabla = tabla_clima()
        nota = nota_clima(tabla)
    except FileNotFoundError as error:
        print(f"ERROR: {error}")
        return 1
    print(f"Municipios: {len(tabla)} · con altitud: {tabla['altitud_m'].notna().sum()} "
          f"(Wikidata {(tabla['origen_altitud'] == 'Wikidata').sum()}, MDT {(tabla['origen_altitud'] == 'MDT Copernicus').sum()})")
    print(f"Con estación propia (valor medido): {(~tabla['estimado']).sum()} · corregidos por altitud: "
          f"{tabla['ajustado_altitud'].sum()}")
    print(tabla.loc[tabla["ajustado_altitud"], ["diferencia_altitud_m"]].describe().round(0).T.to_string())
    nombres = ["Teruel", "Santiago de Compostela", "Madrid", "Barcelona"]
    ver = tabla[tabla["municipio"].isin(nombres)].copy()
    ver["nota_clima"] = ver["codigo_ine"].map(nota).round(1)
    print(ver[["municipio", "altitud_m", "estacion", "diferencia_altitud_m", "tm_media", "dias_calor_30", "nota_clima"]]
          .round(1).to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
