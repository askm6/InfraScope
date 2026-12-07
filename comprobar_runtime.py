"""Comprueba el paquete del dashboard sin ejecutar cálculos ni escribir datos."""

import argparse
import csv
import json
from datetime import date
from pathlib import Path

import yaml
from pyarrow import ArrowInvalid, parquet

from src import agua, lago, simulador
from src.cpd_config import cargar_cpd
from src.cuencas_municipios import RUTA_SALIDA as RUTA_CUENCAS
from src.modelos import viabilidad_olalla as viabilidad
from src.validacion_modelos import NOMBRE_OBJETIVO


IDENTIFICACION = {"codigo_ine", "codigo_provincia", "municipio", "latitud", "longitud"}
COSTES = {"precio_medio_eur_mwh", "coste_unitario_eur_m3"}
CARPETA_MAPA = Path("data/gold/cuadro_mandos")
MAPA = {
    "municipios_puntuacion.parquet": IDENTIFICACION | COSTES | {"provincia", "ccaa"},
    "municipios_geometria.parquet": {"codigo_ine", "codigo_provincia", "contorno"},
    "provincias.geojson": None,
    "metadatos.json": None,
}
TABLAS_REALES = {
    **viabilidad.EXTRA,
    **viabilidad.ESTIMADOS,
    "suelo_industrial_areas": ("id_area", "superficie_m2", "lat_punto_interior", "lon_punto_interior"),
}
CSV_OPCIONALES = {
    Path("data/processed") / NOMBRE_OBJETIVO: {"codigo_ine", "tiene_cpd"},
    RUTA_CUENCAS.relative_to(lago.RAIZ): {"codigo_ine", "cuenca"},
    Path(agua.RUTA_SALIDA_CUENCAS): {
        "fecha", "anio", "semana", "cuenca", "capacidad_hm3", "reserva_hm3", "llenado_pct",
    },
    Path(agua.RUTA_ENTRADA): {
        "fecha", "ambito_nombre", "embalse_nombre", "agua_total", "agua_actual", "electrico_flag",
    },
    simulador.RUTA_EMISIONES: {"fecha", "emisiones_tco2"},
    simulador.RUTA_DEMANDA_NACIONAL: {"fecha", "demanda_mwh"},
}


def _columnas(ruta):
    if ruta.suffix == ".parquet":
        return set(parquet.read_schema(ruta).names)
    with ruta.open(encoding="utf-8-sig", newline="") as archivo:
        return set(next(csv.reader(archivo), ()))


def _json(ruta):
    return json.loads(ruta.read_text(encoding="utf-8"))


def _validar_json(ruta):
    datos = _json(ruta)
    if ruta.name == "metadatos.json":
        date.fromisoformat(datos["generado"])
        if not isinstance(datos["dimensiones"], dict):
            raise ValueError("dimensiones debe ser un objeto")
    elif datos["type"] != "FeatureCollection" or not datos["features"]:
        raise ValueError("se espera una colección GeoJSON con provincias")
    elif any(not f["id"] or f["geometry"]["type"] != "MultiPolygon"
             or not f["geometry"]["coordinates"] for f in datos["features"]):
        raise ValueError("cada provincia necesita id y coordenadas MultiPolygon")


def comprobar(raiz):
    """Devuelve errores y avisos. Los catálogos se consultan como hace el lago."""
    raiz = Path(raiz)
    errores, avisos = [], []
    catalogos = {}

    def comprobar_archivo(relativa, columnas=None, opcional=False):
        ruta = raiz / relativa
        nombre = relativa.as_posix()
        if not ruta.is_file():
            (avisos if opcional else errores).append(f"{nombre}: archivo ausente")
            return
        try:
            if columnas is None:
                _validar_json(ruta)
            else:
                faltan = columnas - _columnas(ruta)
                if faltan:
                    errores.append(f"{nombre}: faltan columnas {', '.join(sorted(faltan))}")
        except (OSError, ValueError, TypeError, KeyError, ArrowInvalid, csv.Error) as error:
            errores.append(f"{nombre}: formato incompatible ({error})")

    def comprobar_tabla(nombre, columnas, opcional=False):
        for capa in lago.ORDEN_PARA_LEER:
            relativa = Path("data") / capa.value / f"{nombre}.parquet"
            if not (raiz / relativa).is_file():
                continue
            comprobar_archivo(relativa, columnas)
            if capa not in catalogos:
                ruta = relativa.parent / "catalogo.json"
                try:
                    catalogo = _json(raiz / ruta)
                    if not isinstance(catalogo, dict):
                        raise ValueError("se espera un objeto JSON")
                    catalogos[capa] = catalogo
                except FileNotFoundError:
                    catalogos[capa] = {}
                    avisos.append(f"{ruta.as_posix()}: no se puede comprobar la vigencia")
                except (OSError, ValueError) as error:
                    catalogos[capa] = {}
                    errores.append(f"{ruta.as_posix()}: catálogo incompatible ({error})")
            entrada = catalogos[capa].get(nombre)
            if entrada is None and catalogos[capa]:
                avisos.append(f"{relativa.as_posix()}: sin entrada de catálogo")
            elif entrada is not None and not isinstance(entrada, dict):
                errores.append(f"{relativa.as_posix()}: entrada de catálogo incompatible")
            elif entrada and entrada.get(lago.MARCA_DESACTUALIZADO):
                (avisos if opcional else errores).append(f"{relativa.as_posix()}: datos desactualizados")
            return
        (avisos if opcional else errores).append(
            f"{nombre}.parquet: ausente de data/gold y data/silver"
        )

    ruta_config = viabilidad.RUTA_CONFIG.relative_to(lago.RAIZ)
    columnas_integrada = IDENTIFICACION | COSTES
    try:
        config = yaml.safe_load((raiz / ruta_config).read_text(encoding="utf-8"))
        for clave in ("pesos_score", "cpd_referencia", "viabilidad_olalla"):
            if not isinstance(config[clave], dict):
                raise ValueError(f"{clave} debe ser un mapa")
        cargar_cpd(raiz / ruta_config)
        simulador.cargar_hipotesis(raiz / ruta_config)
        viabilidad.cargar_configuracion(raiz / ruta_config)
        modelo = config["viabilidad_olalla"]
        incorporadas = {columna for columnas in TABLAS_REALES.values() for columna in columnas}
        indicadores = {i["columna"] for grupo in modelo["indicadores"].values() for i in grupo}
        columnas_integrada |= (indicadores | set(modelo["filtros"])) - incorporadas
    except (OSError, ValueError, TypeError, KeyError, AttributeError, yaml.YAMLError) as error:
        errores.append(f"{ruta_config.as_posix()}: configuración ausente o incompatible ({error})")

    for nombre, columnas in MAPA.items():
        comprobar_archivo(CARPETA_MAPA / nombre, columnas)
    comprobar_tabla("tabla_integrada", columnas_integrada)
    for nombre, columnas in TABLAS_REALES.items():
        comprobar_tabla(nombre, {"codigo_ine", *columnas})
    comprobar_tabla("red_electrica_nudos", {"nudo", "latitud", "longitud"})
    comprobar_tabla("previsiones", {
        "seleccionado", "variable", "ambito", "fecha", "prevision", "dentro_horizonte_evaluado",
    }, opcional=True)
    for ruta, columnas in CSV_OPCIONALES.items():
        comprobar_archivo(ruta, columnas, opcional=True)
    return errores, avisos


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raiz", type=Path, default=lago.RAIZ)
    argumentos = parser.parse_args(argv)
    errores, avisos = comprobar(argumentos.raiz)
    for nivel, mensajes in (("ERROR", errores), ("AVISO", avisos)):
        for mensaje in mensajes:
            print(f"{nivel}: {mensaje}")
    print(f"Runtime: {len(errores)} errores, {len(avisos)} avisos.")
    return 1 if errores else 0


if __name__ == "__main__":
    raise SystemExit(main())
