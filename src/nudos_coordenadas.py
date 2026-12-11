"""Coordenadas de los nudos de REE que no quedaron emparejados con una subestación de OpenStreetMap.

REE publica la capacidad de acceso por nudo SIN coordenadas; src/red_electrica.py las obtiene emparejando cada nudo con
una subestación de un CSV de OpenStreetMap (OSM) de 220 y 400 kV por nombre y tensión. Ese CSV es incompleto (1.036
subestaciones, 108 sin nombre, ninguna de 66 o 132 kV), y por eso unos 120 nudos con 40,5 MW libres o más quedaban sin
posición (Baleares, Canarias, Galicia, Castilla y León...) y el filtro del CPD los ignoraba.

Este módulo repite el MISMO emparejamiento (src/red_electrica.py: nombre reducido y tensión; los dudosos o con varias
candidatas lejanas se quedan SIN coordenadas, no se adivinan) pero con una lista de subestaciones más completa: las
del CSV actual más las que devuelve la API Overpass de OSM (subestaciones de 66 a 400 kV en España, con nombre).

Uso desde la raíz del proyecto:
    python run_pipeline.py --solo nudos_coordenadas                  # baja las subestaciones de OSM (Overpass, sin clave) y empareja
    python run_pipeline.py --solo nudos_coordenadas --sin-descargas  # empareja con lo ya descargado
Salida: data/processed/nudos_coordenadas_extra.csv (solo los nudos que antes no tenían coordenadas y ahora sí, con
emparejamiento exacto por nombre y tensión; los aproximados o dudosos se descartan).
Datos de OSM © colaboradores de OpenStreetMap (licencia ODbL). Se usan como están: pueden tener errores de etiquetado.
"""
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]
RUTA_OSM_BASE = RAIZ / "data" / "raw" / "energia" / "osm_subestaciones_220_400kv_espana.csv"
RUTA_OSM_OVERPASS = RAIZ / "data" / "raw" / "energia" / "osm_subestaciones_66_400kv_overpass.csv"
RUTA_SALIDA = RAIZ / "data" / "processed" / "nudos_coordenadas_extra.csv"
URL_OVERPASS = "https://maps.mail.ru/osm/tools/overpass/api/interpreter"     # réplica pública (overpass-api.de bloqueaba)
CONSULTA = """[out:json][timeout:240];
area["ISO3166-1"="ES"][admin_level=2]->.es;
(nwr["power"="substation"]["voltage"~"(^|;)(66|110|132|138|150|220|380|400)[0-9]{3}($|;)"](area.es););
out center tags;"""


def descargar_overpass(ruta: Path = RUTA_OSM_OVERPASS) -> int:
    """Baja de Overpass las subestaciones de 66 a 400 kV de España y las guarda en el mismo formato que el CSV de OSM
    del proyecto (osm_id, nombre, operador, voltaje_v, voltaje_max_kv, tipo, latitud, longitud). Devuelve cuántas."""
    import requests
    for intento in range(4):
        r = requests.post(URL_OVERPASS, data={"data": CONSULTA}, timeout=300,
                          headers={"User-Agent": "infrascope-proyecto-academico/1.0"})
        if r.status_code == 200:
            break
        time.sleep(20 * (intento + 1))
    r.raise_for_status()
    filas = []
    for e in r.json()["elements"]:
        etiquetas = e.get("tags", {})
        centro = e if e["type"] == "node" else e.get("center", {})
        tensiones = [int(float(v)) for v in etiquetas.get("voltage", "").replace(" ", "").split(";") if v.replace(".", "").isdigit()]
        filas.append({"osm_id": f"{e['type']}/{e['id']}", "nombre": etiquetas.get("name"), "operador": etiquetas.get("operator"),
                      "voltaje_v": etiquetas.get("voltage"), "voltaje_max_kv": round(max(tensiones) / 1000) if tensiones else np.nan,
                      "tipo": etiquetas.get("substation"), "latitud": centro.get("lat"), "longitud": centro.get("lon")})
    tabla = pd.DataFrame(filas).dropna(subset=["latitud", "longitud"])
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tabla.to_csv(ruta, index=False, encoding="utf-8-sig")
    return len(tabla)


def completar_coordenadas() -> pd.DataFrame:
    """Empareja con la lista ampliada los nudos sin coordenadas y devuelve los que consiguen posición:
    nudo, latitud, longitud, estado_emparejamiento (exacto/aproximado), nombre_osm, osm_id, nota_emparejamiento."""
    from src import lago, red_electrica
    for ruta in (RUTA_OSM_BASE, RUTA_OSM_OVERPASS):
        if not ruta.exists():
            raise FileNotFoundError(f"Falta {ruta}. Ejecuta `python run_pipeline.py --solo nudos_coordenadas`.")
    nudos = lago.leer("red_electrica_nudos")
    ampliado = (pd.concat([pd.read_csv(RUTA_OSM_BASE, encoding="utf-8-sig"),
                           pd.read_csv(RUTA_OSM_OVERPASS, encoding="utf-8-sig")], ignore_index=True)
                .drop_duplicates("osm_id").dropna(subset=["nombre"]))
    temporal = RAIZ / "data" / "processed" / "_osm_ampliado.csv"
    temporal.parent.mkdir(parents=True, exist_ok=True)
    ampliado.to_csv(temporal, index=False, encoding="utf-8-sig")
    try:
        municipios = lago.leer("municipios", ["codigo_ine", "latitud", "longitud"])
        osm = red_electrica.leer_subestaciones_osm(temporal, municipios)
    finally:
        temporal.unlink(missing_ok=True)
    sin = nudos[nudos["latitud"].isna()]
    pares = red_electrica.emparejar_nudos(sin.drop(columns=["osm_id", "nombre_osm", "latitud", "longitud", "estado_emparejamiento",
                                                            "similitud", "nota_emparejamiento"], errors="ignore"), osm)
    pares = pares.assign(nudo=sin["nudo"].to_numpy()) if "nudo" not in pares.columns else pares
    # Solo los EXACTOS (mismo nombre y OSM recoge la tensión del nudo). Los «aproximados» (mismo nombre pero otra tensión, p. ej.
    # un nudo de 400 kV casado con una subestación de 66 kV del mismo pueblo) pueden estar a kilómetros del nudo real: no se usan.
    nuevos = pares[pares["latitud"].notna() & (pares["estado_emparejamiento"] == "exacto")]
    return nuevos[["nudo", "latitud", "longitud", "estado_emparejamiento", "nombre_osm", "osm_id", "nota_emparejamiento"]].reset_index(drop=True)


def leer_extra() -> pd.DataFrame:
    """Coordenadas añadidas (vacía si todavía no se han generado)."""
    if not RUTA_SALIDA.exists():
        return pd.DataFrame(columns=["nudo", "latitud", "longitud"])
    return pd.read_csv(RUTA_SALIDA, encoding="utf-8-sig")


def main() -> int:
    try:
        if "--descargar" in sys.argv:
            print(f"Subestaciones de OSM (66-400 kV) descargadas: {descargar_overpass()}")
        nuevos = completar_coordenadas()
    except FileNotFoundError as error:
        print(f"ERROR: {error}")
        return 1
    from src import lago
    nudos = lago.leer("red_electrica_nudos", ["nudo", "disp_rdt_demanda_max_mw", "latitud"])
    capaces = nudos[nudos["disp_rdt_demanda_max_mw"] >= 40.5]
    RUTA_SALIDA.parent.mkdir(parents=True, exist_ok=True)
    nuevos.to_csv(RUTA_SALIDA, index=False, encoding="utf-8-sig")
    print(f"Nudos sin coordenadas antes: {int(nudos['latitud'].isna().sum())} de {len(nudos)}; completados ahora: {len(nuevos)} "
          f"(solo emparejamientos exactos por nombre y tensión)")
    quedan = capaces[capaces["latitud"].isna() & ~capaces["nudo"].isin(nuevos["nudo"])]
    print(f"Nudos con >= 40,5 MW libres: {len(capaces)}; sin coordenadas antes {int(capaces['latitud'].isna().sum())}; "
          f"siguen sin ellas {len(quedan)}")
    print(f"Guardado en {RUTA_SALIDA.relative_to(RAIZ)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
