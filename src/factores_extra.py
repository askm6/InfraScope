"""Datos municipales que pedía el enunciado y faltaban en la nota del mejor sitio (sin usar los CPD que ya existen).

Lee los datos públicos de data/raw/ (no se descargan ni se inventan) y guarda UNA tabla por municipio:
    data/processed/factores_extra_municipios.csv

  Transporte  (OpenStreetMap y Wikidata, ver data/raw/transporte/)
    autopista_km    distancia en línea recta al acceso (enlace/salida) de autopista o autovía más cercano
                    (osm_enlaces_autopistas_autovias_espana.csv, 12.868 enlaces de OpenStreetMap)
    puerto_km       distancia al puerto más cercano que Wikidata marca como «de posible interés general»
                    (wikidata_puertos_espana.csv; solo tipo «puerto», sin puertos deportivos)
  Cobertura digital  (CNMC, «Cobertura de banda ancha», junio de 2025, hoja Municipio_%hogar, % de hogares)
    cob_ftth, cob_1gbps, cob_5g
  Nodos de Internet  (PeeringDB, ver data/raw/telecomunicaciones/peeringdb_puntos_neutros_espana.csv)
    ixp_km          distancia al punto neutro de Internet más cercano con coordenadas (Madrid, Barcelona,
                    Valencia: solo 18 puntos en la fuente y la mitad sin coordenadas)
  Capital humano  (INE)
    pct_superior       % de la población de 15 años o más con estudios superiores, año 2024
                       (ine_nivel_estudios_municipios_2021_2024.csv): solo hay dato de 4.144 municipios
                       (los demás no se rellenan)
    pct_mayores_65     % de población de 65 años o más, último año con dato
                       (ine_indicadores_demograficos_municipios.csv)

  Agua  (Confederaciones Hidrográficas, ya en data/silver/: cuencas_municipios, cuencas_semanal y
         cuencas_picos_llenado; embalses por cuenca, ver src/cuencas_municipios.py)
    llenado_actual_cuenca_pct   % de llenado de los embalses de su cuenca en la última semana con dato
    llenado_minimo_cuenca_pct   media de los mínimos anuales de llenado de su cuenca 2016-2025 (sequías
                                históricas: cuanto más bajo, más sequía). 157 municipios no tienen cuenca asignada.

No se incluyen aquí (no hay fuente fiable en el repositorio): precio y disponibilidad del suelo, calidad del
agua, nuevo clima (humedad, viento, temperatura máxima: solo hay estaciones AEMET en 29 municipios y bajarlas
exige una clave de AEMET), puntos neutros de Internet (PeeringDB: 18 puntos, y están donde ya hay CPD).

Uso (desde la raíz del proyecto):
    python run_pipeline.py --solo factores_extra
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from src import lago

RAIZ = Path(__file__).resolve().parents[1]
RAW = RAIZ / "data" / "raw"
RUTA_ENLACES = RAW / "transporte" / "osm_enlaces_autopistas_autovias_espana.csv"
RUTA_PUERTOS = RAW / "transporte" / "wikidata_puertos_espana.csv"
RUTA_PUNTOS_NEUTROS = RAW / "telecomunicaciones" / "peeringdb_puntos_neutros_espana.csv"
RUTA_COBERTURA = RAW / "telecomunicaciones" / "Cobertura_Banda_Ancha_Esp_2021-2025.xlsx"
RUTA_ESTUDIOS = RAW / "socioeconomico" / "ine_nivel_estudios_municipios_2021_2024.csv"
RUTA_DEMOGRAFIA = RAW / "socioeconomico" / "ine_indicadores_demograficos_municipios.csv"
RUTA_SALIDA = RAIZ / "data" / "processed" / "factores_extra_municipios.csv"

BLOQUE = 500
ANIO_ESTUDIOS = 2024
HOJA_COBERTURA = "Municipio_%hogar"
MARCA_JUNIO_2025 = "junio 2025"


def _codigo(serie: pd.Series) -> pd.Series:
    """Código INE de 5 cifras como texto."""
    return serie.astype(str).str.strip().str.replace(r"\.0$", "", regex=True).str.zfill(5)


def distancia_minima_km(origen: pd.DataFrame, destinos: pd.DataFrame) -> pd.Series:
    """Distancia (km, en línea recta) de cada municipio al punto más cercano de `destinos` (latitud y longitud).
    Vacía si el municipio no tiene posición o no hay destinos."""
    from src.modelos.red_mercado import distancias_km
    lat, lon = origen["latitud"].to_numpy(float), origen["longitud"].to_numpy(float)
    dlat, dlon = destinos["latitud"].to_numpy(float), destinos["longitud"].to_numpy(float)
    if not len(destinos):
        return pd.Series(np.nan, index=origen.index)
    minimo = np.full(len(origen), np.nan)
    for inicio in range(0, len(origen), BLOQUE):
        trozo = slice(inicio, inicio + BLOQUE)
        minimo[trozo] = distancias_km(lat[trozo, None], lon[trozo, None], dlat[None, :], dlon[None, :]).min(axis=1)
    minimo[np.isnan(lat) | np.isnan(lon)] = np.nan
    return pd.Series(np.round(minimo, 1), index=origen.index)


def transporte(municipios: pd.DataFrame) -> pd.DataFrame:
    enlaces = pd.read_csv(RUTA_ENLACES, encoding="utf-8-sig").dropna(subset=["latitud", "longitud"])
    puertos = pd.read_csv(RUTA_PUERTOS, encoding="utf-8-sig").dropna(subset=["latitud", "longitud"])
    puertos = puertos[(puertos["tipo"] == "puerto") & (puertos["posible_interes_general"] == 1)]
    return pd.DataFrame({"autopista_km": distancia_minima_km(municipios, enlaces),
                         "puerto_km": distancia_minima_km(municipios, puertos)}, index=municipios.index)


def cobertura_digital() -> pd.DataFrame:
    """% de hogares con FTTH, 1 Gbps y 5G en junio de 2025 (CNMC), por código INE."""
    bruto = pd.read_excel(RUTA_COBERTURA, sheet_name=HOJA_COBERTURA)
    bruto.columns = [" ".join(str(c).split()).replace("junio ", "junio ").lower() for c in bruto.columns]

    def columna(prefijo):
        candidatas = [c for c in bruto.columns if c.startswith(prefijo) and MARCA_JUNIO_2025 in c
                      and "3,5ghz" not in c]
        if len(candidatas) != 1:
            raise ValueError(f"No encuentro una única columna «{prefijo} … {MARCA_JUNIO_2025}»: {candidatas}")
        return candidatas[0]
    cmun = [c for c in bruto.columns if c.startswith("cmun")][0]
    salida = pd.DataFrame({"codigo_ine": _codigo(bruto[cmun]),
                           "cob_ftth": pd.to_numeric(bruto[columna("ftth")], errors="coerce") * 100,
                           "cob_1gbps": pd.to_numeric(bruto[columna("cob. 1gbps")], errors="coerce") * 100,
                           "cob_5g": pd.to_numeric(bruto[columna("5g")], errors="coerce") * 100})
    return salida.drop_duplicates("codigo_ine")


def capital_humano() -> pd.DataFrame:
    estudios = pd.read_csv(RUTA_ESTUDIOS, encoding="utf-8-sig")
    estudios = estudios[estudios["anio"] == ANIO_ESTUDIOS]
    estudios = pd.DataFrame({"codigo_ine": _codigo(estudios["codigo_ine"]), "pct_superior": estudios["pct_superior"]})
    demografia = pd.read_csv(RUTA_DEMOGRAFIA, encoding="utf-8-sig")
    mayores = demografia[demografia["indicador"].str.contains("65 y m", regex=False)]
    mayores = mayores.sort_values("anio").drop_duplicates("cod_ine", keep="last")
    mayores = pd.DataFrame({"codigo_ine": _codigo(mayores["cod_ine"]), "pct_mayores_65": mayores["valor"]})
    return estudios.drop_duplicates("codigo_ine").merge(mayores.drop_duplicates("codigo_ine"), on="codigo_ine",
                                                        how="outer", validate="one_to_one")


def puntos_neutros(municipios: pd.DataFrame) -> pd.Series:
    """Distancia (km, en línea recta) al punto neutro de Internet (IXP) más cercano de PeeringDB que tiene
    coordenadas (Madrid, Barcelona y Valencia): los nodos donde se intercambia el tráfico de España.
    Los puntos sin coordenadas (Elche, etc.) no cuentan: no se inventan."""
    puntos = pd.read_csv(RUTA_PUNTOS_NEUTROS, encoding="utf-8-sig").dropna(subset=["latitud", "longitud"])
    puntos = puntos.drop_duplicates(["latitud", "longitud"])
    return distancia_minima_km(municipios, puntos).rename("ixp_km")


def agua_cuencas() -> pd.DataFrame:
    """Estado actual y sequía histórica de los embalses de la cuenca de cada municipio (vacío si no tiene cuenca)."""
    municipios = lago.leer("cuencas_municipios", ["codigo_ine", "cuenca"]).drop_duplicates("codigo_ine")
    semanal = lago.leer("cuencas_semanal", ["fecha", "cuenca", "llenado_pct"]).dropna(subset=["llenado_pct"])
    actual = semanal.sort_values("fecha").groupby("cuenca")["llenado_pct"].last().rename("llenado_actual_cuenca_pct")
    picos = lago.leer("cuencas_picos_llenado", ["cuenca", "anio", "tipo", "llenado_pct"])
    minimo = (picos[(picos["tipo"] == "bajo") & (picos["anio"] <= 2025)].groupby("cuenca")["llenado_pct"].mean()
              .rename("llenado_minimo_cuenca_pct").round(1))
    por_cuenca = pd.concat([actual, minimo], axis=1)
    salida = municipios.merge(por_cuenca, left_on="cuenca", right_index=True, how="left")
    salida["codigo_ine"] = _codigo(salida["codigo_ine"])
    return salida.drop(columns="cuenca")


def generar(ruta: Path = RUTA_SALIDA) -> pd.DataFrame:
    base = lago.leer("tabla_integrada", ["codigo_ine", "latitud", "longitud"]).drop_duplicates("codigo_ine")
    base = base.reset_index(drop=True)
    base["codigo_ine"] = _codigo(base["codigo_ine"])
    tabla = pd.concat([base[["codigo_ine"]], transporte(base), puntos_neutros(base)], axis=1)
    for parte in (cobertura_digital(), capital_humano(), agua_cuencas()):
        tabla = tabla.merge(parte, on="codigo_ine", how="left", validate="one_to_one")
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tabla.to_csv(ruta, index=False, encoding="utf-8")
    return tabla


def main() -> int:
    try:
        tabla = generar()
    except FileNotFoundError as error:
        print(f"ERROR: falta un archivo de data/raw/: {error}")
        return 1
    print(f"Guardado en {RUTA_SALIDA.relative_to(RAIZ)} ({len(tabla)} municipios)\n\nCobertura (municipios con dato; los vacíos no se rellenan):")
    resumen = pd.DataFrame({"con_dato": tabla.drop(columns="codigo_ine").notna().sum(), "total": len(tabla)})
    resumen["pct"] = (100 * resumen["con_dato"] / resumen["total"]).round(1)
    print(resumen.to_string())
    print("\nRango:")
    print(tabla.drop(columns="codigo_ine").describe().loc[["min", "50%", "max"]].round(1).to_string())
    return 0


if __name__ == "__main__":
    sys.exit(main())
