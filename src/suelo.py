"""Crea tablas candidatas del Mapa de Suelo Industrial de CNIG.

Los GeoPackage MSI 2020 aportan cpro, municipio, id y geometría. Para este
candidato se propone agrupar por municipio asignado, sumar áreas
geodésicas y contar identificadores. No se resuelven solapamientos ni
se reasignan polígonos por límites. La equivalencia con las tablas del
equipo queda pendiente de contraste.
"""

import argparse
from pathlib import Path

import geopandas as gpd
import pandas as pd
from pyproj import Geod
from shapely.geometry.polygon import orient


def tablas_candidatas(capas, municipios, exclusiones=None):
    """Convierte capas MSI y valida sus códigos contra el catálogo INE."""
    geod = Geod(ellps="WGS84")
    registros = []
    for capa in capas:
        requeridas = {"cpro", "municipio", "id"}
        if capa.empty or capa.crs is None or requeridas - set(capa.columns):
            raise ValueError("Capa MSI vacía, sin CRS o sin campos obligatorios")
        capa = capa.to_crs(4326)
        provincia = capa["cpro"].astype("string").str.strip()
        municipio = capa["municipio"].astype("string").str.strip()
        if not (
            provincia.str.fullmatch(r"[0-9]{1,2}", na=False).all()
            and municipio.str.fullmatch(r"[0-9]{1,3}", na=False).all()
        ):
            raise ValueError("Código de provincia o municipio inválido")
        codigos = provincia.str.zfill(2) + municipio.str.zfill(3)
        desconocidos = sorted(set(codigos) - municipios)
        if desconocidos and exclusiones is None:
            raise ValueError(f"Códigos ausentes del catálogo INE: {desconocidos}")
        ids = capa["id"].astype("string").str.strip()
        if ids.isna().any() or ids.eq("").any():
            raise ValueError("Identificador de área vacío")
        for codigo, id_area, geometria in zip(codigos, ids, capa.geometry):
            if codigo not in municipios:
                exclusiones.append((codigo, id_area, "codigo_fuera_del_ine"))
                continue
            if (
                geometria is None
                or geometria.is_empty
                or not geometria.is_valid
                or geometria.geom_type not in {"Polygon", "MultiPolygon"}
            ):
                if exclusiones is not None:
                    exclusiones.append((codigo, id_area, "geometria_invalida"))
                    continue
                raise ValueError(f"Geometría no poligonal o inválida: {id_area}")
            partes = (
                geometria.geoms
                if geometria.geom_type == "MultiPolygon"
                else (geometria,)
            )
            superficie = sum(
                abs(geod.geometry_area_perimeter(orient(parte))[0])
                for parte in partes
            )
            if not 0 < superficie < float("inf"):
                raise ValueError(f"Superficie inválida: {id_area}")
            punto = geometria.representative_point()
            registros.append((codigo, id_area, superficie, punto.y, punto.x))

    areas = pd.DataFrame(
        registros,
        columns=[
            "codigo_ine", "id_area", "superficie_m2",
            "lat_punto_interior", "lon_punto_interior",
        ],
    )
    if areas["id_area"].duplicated().any():
        raise ValueError("Identificadores de área duplicados")
    areas = areas.sort_values(["codigo_ine", "id_area"], ignore_index=True)
    resumen = areas.groupby("codigo_ine", as_index=False).agg(
        superficie_industrial_ha=("superficie_m2", "sum"),
        n_areas_industriales=("id_area", "size"),
    )
    resumen["superficie_industrial_ha"] /= 10_000
    return areas, resumen


def leer_msi(ruta):
    capa = gpd.read_file(ruta, layer="MSI", engine="pyogrio", fid_as_index=True)
    if "id" not in capa.columns:
        # En Canarias, id es la clave primaria que GDAL devuelve como FID.
        capa["id"] = capa.index
    return capa


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--geopackage", action="append", type=Path, required=True)
    parser.add_argument("--municipios", type=Path, required=True)
    parser.add_argument("--salida", type=Path, required=True)
    parser.add_argument(
        "--registrar-exclusiones",
        action="store_true",
        help="Para pruebas: excluir registros incompatibles y guardarlos en CSV.",
    )
    args = parser.parse_args()
    candidatos = (
        Path(__file__).resolve().parents[1] / "data" / "candidatos"
    ).resolve()
    salida = args.salida.resolve()
    if not salida.is_relative_to(candidatos) or salida == candidatos:
        parser.error("--salida debe ser una carpeta nueva en data/candidatos/")
    if salida.exists():
        parser.error("--salida ya existe")
    catalogo = pd.read_csv(args.municipios, dtype={"codigo_ine": str})
    capas = (leer_msi(ruta) for ruta in args.geopackage)
    exclusiones = [] if args.registrar_exclusiones else None
    areas, resumen = tablas_candidatas(
        capas, set(catalogo["codigo_ine"]), exclusiones
    )
    salida.mkdir(parents=True, exist_ok=False)
    areas.to_parquet(salida / "suelo_industrial_areas.parquet", index=False)
    resumen.to_parquet(
        salida / "suelo_industrial_municipios.parquet", index=False
    )
    if exclusiones is not None:
        pd.DataFrame(
            exclusiones, columns=["codigo_ine", "id_area", "motivo"]
        ).to_csv(salida / "exclusiones.csv", index=False)


if __name__ == "__main__":
    main()
