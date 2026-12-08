"""API de solo lectura para el prototipo local de InfraScope."""

import json
import logging
from enum import StrEnum
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Path, Query
from fastapi.responses import RedirectResponse
import pandas as pd

from comprobar_runtime import comprobar
from src.cuadro_mandos import contrato, datos, modelos_reales


LOG = logging.getLogger(__name__)
app = FastAPI(
    title="InfraScope",
    version="1.0.0",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
    redoc_url=None,
)
Refrigeracion = StrEnum("Refrigeracion", [m.name for m in contrato.Refrigeracion])
Prioridad = StrEnum("Prioridad", [m.name for m in contrato.Prioridad])
RESULTADOS_MUNICIPIO = (
    "codigo_ine", "municipio", "codigo_provincia", "provincia", "ccaa",
    "latitud", "longitud", "nota", "ranking", "semaforo", "apto",
    "motivo_descarte", "sitio_poligono", "sitio_hectareas", "sitio_latitud",
    "sitio_longitud", "coste_operativo_meur", "van_meur", "tir_pct",
    "anios_recuperacion", "probabilidad_cpd",
    *(dimension.columna for dimension in contrato.Dimension),
)


def escenario(
    inversion_meur: Annotated[int, Query(ge=5, le=1000)] = 20,
    anios: Annotated[int, Query(ge=5, le=30)] = 10,
    refrigeracion: Refrigeracion = Refrigeracion.EVAPORATIVA,
    prioridad: Prioridad = Prioridad.EQUILIBRADA,
):
    proyecto = datos.Proyecto(
        inversion_meur,
        anios,
        contrato.Refrigeracion[refrigeracion.name],
        datos.pesos_como_tupla(contrato.Prioridad[prioridad.name].pesos),
    )
    return proyecto, {
        "inversion_meur": inversion_meur, "anios": anios,
        "refrigeracion": refrigeracion.name, "prioridad": prioridad.name,
    }


def paquete():
    errores, avisos = comprobar(contrato.RAIZ)
    if errores:
        LOG.warning("Runtime no disponible: %s", "; ".join(errores))
        raise HTTPException(503, "Faltan datos válidos para calcular resultados")
    try:
        ruta = contrato.RAIZ / "data/runtime.json"
        manifiesto = json.loads(ruta.read_text(encoding="utf-8"))
        version, tipo, procedencia = (
            manifiesto["version"], manifiesto["tipo"], manifiesto["procedencia"]
        )
        if not isinstance(version, str) or not version or not procedencia:
            raise ValueError("Manifiesto incompleto")
        if tipo not in ("candidato", "definitivo"):
            raise ValueError("Tipo de paquete desconocido")
    except (OSError, ValueError, TypeError, KeyError) as error:
        LOG.warning("Manifiesto de runtime inválido: %s", error)
        raise HTTPException(503, "No se puede identificar el paquete de datos") from error
    return {
        "version": version, "tipo": tipo, "procedencia": procedencia,
        "avisos": len(avisos),
    }


@app.get("/api/live")
def live():
    return {"estado": "activo"}


@app.get("/api/ready")
def ready(runtime: Annotated[dict, Depends(paquete)]):
    return {"estado": "disponible", "paquete": runtime}


@app.get("/api/v1/ranking")
def ranking(
    seleccion: Annotated[tuple, Depends(escenario)],
    runtime: Annotated[dict, Depends(paquete)],
):
    proyecto, parametros = seleccion
    filas = json.loads(datos.provincias(proyecto).to_json(orient="records"))
    return {"escenario": parametros, "paquete": runtime, "resultados": filas}


@app.get("/api/v1/municipios/{codigo_ine}")
def municipio(
    codigo_ine: Annotated[str, Path(pattern=r"^[0-9]{5}$")],
    seleccion: Annotated[tuple, Depends(escenario)],
    runtime: Annotated[dict, Depends(paquete)],
):
    proyecto, parametros = seleccion
    tabla = datos.municipios(proyecto)
    filas = tabla.loc[tabla["codigo_ine"] == codigo_ine]
    if filas.empty:
        raise HTTPException(404, "Municipio desconocido")
    ficha = modelos_reales.ficha_del_municipio(filas.iloc[0], proyecto)
    ficha["refrigeracion"] = proyecto.refrigeracion.name
    columnas = [nombre for nombre in RESULTADOS_MUNICIPIO if nombre in filas.columns]
    valores = json.loads(filas[columnas].to_json(orient="records"))[0]
    return {
        "escenario": parametros, "paquete": runtime, "municipio": valores,
        "ficha": json.loads(pd.Series(ficha, dtype=object).to_json(date_format="iso")),
    }


@app.get("/api", include_in_schema=False)
@app.get("/api/", include_in_schema=False)
@app.get("/docs", include_in_schema=False)
def acceso_documentacion():
    return RedirectResponse("/api/docs", status_code=307)


@app.get("/api/{ruta:path}", include_in_schema=False)
def ruta_api_desconocida(ruta: str):
    raise HTTPException(404, "Ruta de API desconocida")
