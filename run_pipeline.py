"""Ejecuta con una sola orden todos los scripts de limpieza de datos.

Uso:
    python run_pipeline.py                      # descarga lo que falte (salvo AEMET) y limpia todo
    python run_pipeline.py --descargar          # antes vuelve a descargar todo (AEMET, REE, SEPE,
                                                # INE y Natura 2000)
    python run_pipeline.py --solo agua energia  # solo los scripts indicados
    python run_pipeline.py --lista              # muestra los scripts disponibles
    python run_pipeline.py --sin-descargas      # sin red: solo usa lo que ya hay en data/
    python run_pipeline.py --desde red_mercado  # ese paso y todos los siguientes
    python run_pipeline.py --mejor-sitio        # añade los pasos del modelo del mejor sitio de 9 factores
    python run_pipeline.py --forzar             # rehace también los pasos de modelos que ya están al día
    python run_pipeline.py --ranking            # imprime el Top de sitios con los 7 modelos por factor (no ejecuta ningún paso); con
                                                # --mejor-sitio imprime el del modelo de 9 factores y admite
                                                # --perfil, --sin, --con, --peso-paro, --sin-filtro-cpd, --potencia-mw,
                                                # --refrigeracion, --wue-l-kwh, --sensibilidad, --estabilidad y --top
    python run_pipeline.py --modelo-olalla      # resultados del modelo de ML de Olalla frente a las líneas base

Los datos de origen están en data/raw/ (capa Bronze), los scripts de limpieza dejan sus CSV
en data/processed/, etl.py junta lo principal en una tabla única por municipio, después se
pasa todo a Parquet en data/silver/ y data/gold/ y el último paso carga el Data Warehouse
en DuckDB (data/warehouse.duckdb). Por último, previsiones.py calcula las previsiones a
10 años y las guarda en data/gold/ (ver docs/previsiones.md) y simulador.py calcula la energía,
el agua y el impacto local del CPD de referencia de config.yaml (ver docs/simulacion.md).

Al final van los pasos de los modelos (PASOS_MODELO). Por defecto solo los de los 7 modelos por factor (objetivo,
notas por factor, modelo de Olalla y tablas del cuadro de mandos); los del mejor sitio de 9 factores (factores extra,
altitudes, coordenadas de nudos, red y mercado, ranking y su estabilidad) solo con --mejor-sitio. Al terminar se imprime
el Top 3 de sitios de España con la nota de los 7 modelos (src/top_sitios.py). Esos pasos son idempotentes: se saltan
si sus archivos ya existen y son más nuevos que el código y la configuración (--forzar los rehace) y no
paran el resto si falla una descarga. La web NO se arranca aquí: eso es `python iniciar.py`.
"""
import argparse
import importlib.util
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
RUTA_MUNICIPIOS = RAIZ / "data" / "processed" / "municipios.csv"

# Descargas desde APIs. Sin --descargar solo se ejecutan si falta alguno de sus
# archivos en data/raw/ (tardan y AEMET necesita la API key en el archivo .env).
DESCARGAS = {
    "aemet_descarga": "Clima de AEMET (necesita AEMET_API_KEY en .env)",
    "ree_precios_descarga": "Precios horarios de la electricidad (REE)",
    "ree_ccaa_mensual_descarga": "Demanda y generación mensual por comunidad (REE)",
    "paro_descarga": "Paro registrado mensual de todos los municipios (SEPE)",
    "socioeconomico_descarga": "Renta y demografía de todos los municipios (INE)",
    "natura2000_descarga": "Red Natura 2000 (MITECO) y mapa de tierra (Natural Earth)",
    "movilidad_laboral_descarga": "Matriz de residencia y trabajo del INE",
}

# Archivos que deja cada descarga: si falta alguno, hay que descargar
ARCHIVOS_DESCARGA = {
    "aemet_descarga": ["data/raw/aemet/aemet_mensual.csv",
                       "data/raw/aemet/municipio_estacion.csv"],
    "ree_precios_descarga": ["data/raw/energia/ree_precios_horarios.csv"],
    "ree_ccaa_mensual_descarga": ["data/raw/energia/ree_demanda_ccaa_mensual.csv",
                                  "data/raw/energia/ree_generacion_renovable_ccaa_mensual.csv"],
    "paro_descarga": ["data/raw/socioeconomico/paro_municipios_sepe_mensual.csv"],
    "socioeconomico_descarga": ["data/raw/socioeconomico/ine_renta_media_municipios.csv",
                                "data/raw/socioeconomico/ine_indicadores_demograficos_municipios.csv"],
    "natura2000_descarga": ["data/raw/medioambiente/miteco_rednatura2000_2025_gml.zip",
                            "data/raw/medioambiente/naturalearth_10m_tierra.geojson"],
    "movilidad_laboral_descarga": ["data/raw/trabajo/matriz_residencia_trabajo_2023.xlsb"],
}


# Descargas que nunca se lanzan solas (solo con --descargar o --solo): la de AEMET
# tarda mucho y llena data/raw/aemet/ de JSON intermedios
SOLO_A_MANO = {"aemet_descarga"}


def faltan_datos(nombre):
    """True si a la descarga le falta alguno de sus archivos en data/raw/."""
    return any(not (RAIZ / ruta).exists() for ruta in ARCHIVOS_DESCARGA.get(nombre, []))

# Limpieza: lee data/raw/ y escribe en data/processed/.
LIMPIEZAS = {
    "municipios": "Lista maestra de municipios (INE + coordenadas de Wikidata)",
    "municipios_limites": "Superficie de cada municipio (límites oficiales del IGN)",
    "aemet_limpieza": "Clima por municipio y extremos",
    "agua": "Embalses y cuencas",
    "agua_suministro": "Suministro y coste del agua",
    "energia": "Renovables, demanda y precio de la luz por municipio",
    "red_electrica": "Nudos de REE con su capacidad y distancia de cada municipio al más cercano",
    "aeropuertos": "Distancia a aeropuertos",
    "cobertura": "Cobertura de banda ancha",
    "cpd_existentes": "CPD existentes cerca de cada municipio",
    "espacios_protegidos": "Espacios protegidos Natura 2000",
    "poblacion": "Población por municipio (padrón)",
    "movilidad_laboral": "% de ocupados residentes que trabajan fuera del municipio (INE)",
    "proyeccion_poblacion": "Proyección de población por municipio",
    "riesgos": "Riesgo sísmico y de inundación",
    "paro": "Paro registrado por municipio",
    "socioeconomico": "Renta, paro e indicadores demográficos (usa la salida de paro)",
}

# Capas del Data Lake: se ejecutan después de la limpieza (leen data/processed/), en orden:
# primero la tabla única por municipio, después el paso de todo a Parquet y por último
# el Data Warehouse, que lee esos Parquet
CAPAS = {
    "etl": "Tabla única por municipio con los datasets limpios (tabla_integrada.csv)",
    "convertir_parquet": "Pasa los CSV limpios a Parquet tipado (data/silver/ y data/gold/)",
    "warehouse": "Data Warehouse en DuckDB con modelo en estrella (data/warehouse.duckdb)",
    "previsiones": "Previsiones a 10 años de demanda, precio de la luz y embalses (data/gold/)",
    "simulador": "Energía, agua e impacto local del CPD de referencia (config.yaml)",
}


@dataclass(frozen=True)
class PasoModelo:
    """Un paso del ranking que se lanza como módulo (`python -m ...`) con sus archivos de salida.
    salidas: lo que deja (relativo a la raíz); entradas: archivos de los que depende además del código y de config.yaml;
    requisitos: [(archivo, comando para generarlo)] que tienen que existir antes de ejecutarlo;
    datos_red: lo que hay que descargar si falta (el paso añade --descargar solo si falta o con --forzar); red: usa internet;
    opcional: si falla o no se puede, el resto sigue y el resultado final no es un error; usa_config: depende de config.yaml;
    completo: función que dice si ya está todo hecho cuando las salidas no son archivos fijos."""
    nombre: str
    descripcion: str
    modulo: str
    args: tuple = ()
    salidas: tuple = ()
    entradas: tuple = ()
    requisitos: tuple = ()
    datos_red: tuple = ()
    red: bool = False
    opcional: bool = False
    usa_config: bool = False
    completo: object = None
    nota_falta: str = ""


ESPERA_REINTENTO = 30      # segundos entre intentos de un paso que descarga (p. ej. Open-Meteo devuelve 429 si se le pide mucho)
REINTENTOS = 2

PASOS_MODELO = (
    PasoModelo("factores_extra", "Mercado, cobertura digital, nodos de Internet y capital humano por municipio",
               "src.factores_extra", salidas=("data/processed/factores_extra_municipios.csv",)),
    PasoModelo("clima_altitud", "Altitud de cada municipio (Wikidata y Open-Meteo) para corregir el clima",
               "src.clima_altitud", salidas=("data/raw/municipios/wikidata_altitud_municipios.csv",
                                             "data/raw/municipios/openmeteo_altitud_dem_municipios.csv"),
               datos_red=("data/raw/municipios/wikidata_altitud_municipios.csv",
                          "data/raw/municipios/openmeteo_altitud_dem_municipios.csv"), red=True, opcional=True),
    PasoModelo("nudos_coordenadas", "Coordenadas de los nudos de REE sin posición (subestaciones de OpenStreetMap)",
               "src.nudos_coordenadas", salidas=("data/processed/nudos_coordenadas_extra.csv",),
               datos_red=("data/raw/energia/osm_subestaciones_66_400kv_overpass.csv",), red=True, opcional=True),
    PasoModelo("validacion_modelos", "Objetivo «ya tiene CPD» para la logística y la validación",
               "src.validacion_modelos", salidas=("data/processed/objetivo_cpd.csv",), opcional=True),
    PasoModelo("modelos_por_factor", "Un modelo y una nota por factor (data/gold/notas_factores.csv)",
               "src.modelos.modelos_por_factor", args=("--notas",), salidas=("data/gold/notas_factores.csv",)),
    PasoModelo("viabilidad_olalla", "Modelo de viabilidad de Olalla (data/gold/viabilidad_olalla_municipios.parquet)",
               "src.modelos.viabilidad_olalla", salidas=("data/gold/viabilidad_olalla_municipios.parquet",), usa_config=True),
    PasoModelo("red_mercado", "Notas de energía, agua, transporte y mercado (data/gold/notas_red_mercado.csv)",
               "src.modelos.red_mercado", salidas=("data/gold/notas_red_mercado.csv",),
               entradas=("data/processed/factores_extra_municipios.csv",), usa_config=True,
               requisitos=(("data/processed/factores_extra_municipios.csv", "python run_pipeline.py --solo factores_extra"),
                           ("data/silver/red_electrica_municipios.parquet", "python run_pipeline.py --solo red_electrica convertir_parquet"))),
    PasoModelo("preparar_datos", "Tablas del cuadro de mandos (mapa y municipios)",
               "src.cuadro_mandos.preparar_datos", salidas=(), usa_config=False,
               completo=lambda: not _faltan_archivos_cuadro()),
    PasoModelo("mejor_sitio", "Ranking del mejor sitio con el filtro del CPD (data/gold/mejor_sitio.csv)",
               "src.modelos.mejor_sitio", args=("--sin-logistica",), salidas=("data/gold/mejor_sitio.csv",), usa_config=True,
               entradas=("data/gold/notas_factores.csv", "data/gold/notas_red_mercado.csv",
                         "data/gold/viabilidad_olalla_municipios.parquet", "data/processed/nudos_coordenadas_extra.csv"),
               requisitos=(("data/gold/notas_factores.csv", "python run_pipeline.py --solo modelos_por_factor"),
                           ("data/gold/notas_red_mercado.csv", "python run_pipeline.py --solo red_mercado"),
                           ("data/gold/viabilidad_olalla_municipios.parquet", "python run_pipeline.py --solo viabilidad_olalla"))),
    PasoModelo("mejor_sitio_estabilidad", "Estabilidad del ranking ante cambios de pesos (data/gold/mejor_sitio_estabilidad.csv)",
               "src.modelos.mejor_sitio", args=("--estabilidad",), salidas=("data/gold/mejor_sitio_estabilidad.csv",),
               usa_config=True, opcional=True,
               entradas=("data/gold/notas_factores.csv", "data/gold/notas_red_mercado.csv",
                         "data/gold/viabilidad_olalla_municipios.parquet", "data/processed/nudos_coordenadas_extra.csv"),
               requisitos=(("data/gold/notas_factores.csv", "python run_pipeline.py --solo modelos_por_factor"),
                           ("data/gold/notas_red_mercado.csv", "python run_pipeline.py --solo red_mercado"),
                           ("data/gold/viabilidad_olalla_municipios.parquet", "python run_pipeline.py --solo viabilidad_olalla"))),
)
MODELOS = {paso.nombre: paso for paso in PASOS_MODELO}
# Los pasos del modelo del «mejor sitio» de 9 factores (src/modelos/mejor_sitio.py). La web y el Top 3 usan los 7 modelos por
# factor (modelos_por_factor), que no los necesitan: por defecto se saltan y solo se ejecutan con --mejor-sitio (o con --solo).
MEJOR_SITIO = ("factores_extra", "clima_altitud", "nudos_coordenadas", "red_mercado", "mejor_sitio", "mejor_sitio_estabilidad")


def _faltan_archivos_cuadro():
    """Archivos del cuadro de mandos que faltan (vacío si preparar_datos ya se ejecutó)."""
    sys.path.insert(0, str(RAIZ))
    from src.cuadro_mandos import contrato
    return list(contrato.archivos_que_faltan())


def _fecha(ruta):
    ruta = Path(ruta)
    return ruta.stat().st_mtime if ruta.exists() else 0.0


def modulo_existe(paso):
    return (RAIZ / (paso.modulo.replace(".", "/") + ".py")).exists()


def decidir(paso, forzar=False, sin_descargas=False):
    """Qué hacer con un paso de modelos: ('ejecutar', args, motivo) | ('saltar', motivo) | ('omitir', motivo).
    Se salta si todo está hecho y es más nuevo que el código, config.yaml y sus entradas; se omite (no es un error
    del código) si falta el módulo, un requisito o la red."""
    existen = [(RAIZ / r).exists() for r in paso.salidas]
    hecho = paso.completo() if paso.completo else (bool(paso.salidas) and all(existen))
    if not modulo_existe(paso):
        if hecho:
            return ("saltar", "ya existe su resultado (el módulo no está en esta rama)")
        return ("omitir", paso.nota_falta or f"falta el módulo {paso.modulo}")
    if hecho and not forzar:
        fuentes = [RAIZ / (paso.modulo.replace(".", "/") + ".py"), *(RAIZ / e for e in paso.entradas)]
        if paso.usa_config:
            fuentes.append(RAIZ / "config" / "config.yaml")
        if paso.red:       # datos descargados: valen mientras existan (no dependen del código); --forzar los baja de nuevo
            return ("saltar", "ya descargado (usa --forzar para volver a descargarlo)")
        if paso.salidas:
            if min(_fecha(RAIZ / r) for r in paso.salidas) >= max(_fecha(f) for f in fuentes):
                return ("saltar", "al día (usa --forzar para rehacerlo)")
        else:
            return ("saltar", "al día (usa --forzar para rehacerlo)")
    for ruta, comando in paso.requisitos:
        if not (RAIZ / ruta).exists():
            return ("omitir", f"falta {ruta}: {comando}")
    argumentos = list(paso.args)
    if paso.red:
        faltan_red = not all((RAIZ / r).exists() for r in paso.datos_red)
        if sin_descargas and faltan_red:
            return ("omitir", "sin red (--sin-descargas) y faltan sus datos: " + ", ".join(paso.datos_red))
        if faltan_red or (forzar and not sin_descargas):
            argumentos.append("--descargar")
    return ("ejecutar", argumentos, "falta o está desactualizado" if not hecho else "forzado")


def ejecutar_modelo(paso, argumentos):
    """Lanza `python -m <módulo> <args>`; los pasos con red se reintentan con espera. True si va bien."""
    print(f"\n{'=' * 70}\n>>> {paso.nombre}: {paso.descripcion}\n{'=' * 70}", flush=True)
    inicio = time.time()
    entorno = {**os.environ, "PYTHONUTF8": "1"}
    intentos = 1 + (REINTENTOS if paso.red else 0)
    ok = False
    for intento in range(1, intentos + 1):
        ok = subprocess.run([sys.executable, "-m", paso.modulo, *argumentos], cwd=RAIZ, env=entorno).returncode == 0
        if ok or intento == intentos:
            break
        print(f"    intento {intento} fallido: espero {ESPERA_REINTENTO} s y vuelvo a probar", flush=True)
        time.sleep(ESPERA_REINTENTO)
    print(f"<<< {paso.nombre}: {'OK' if ok else 'ERROR'} ({time.time() - inicio:.1f} s)", flush=True)
    return ok


def ejecutar(nombre, descripcion):
    """Ejecuta src/<nombre>.py desde la raíz del proyecto. Devuelve True si va bien."""
    print(f"\n{'=' * 70}\n>>> {nombre}: {descripcion}\n{'=' * 70}", flush=True)
    inicio = time.time()
    entorno = {**os.environ, "PYTHONUTF8": "1"}
    proceso = subprocess.run([sys.executable, str(RAIZ / "src" / f"{nombre}.py")],
                             cwd=RAIZ, env=entorno)
    ok = proceso.returncode == 0
    print(f"<<< {nombre}: {'OK' if ok else 'ERROR'} ({time.time() - inicio:.1f} s)", flush=True)
    return ok


def ejecutar_modulo(modulo, argumentos):
    """Lanza un módulo desde la raíz y devuelve su código de salida."""
    return subprocess.run([sys.executable, "-m", modulo, *argumentos], cwd=RAIZ, env={**os.environ, "PYTHONUTF8": "1"}).returncode


def ejecutar_ranking(args):
    """Imprime el ranking con los 7 modelos por factor (src/top_sitios.py) o, con --mejor-sitio, el del modelo de 9 factores
    (src/modelos/mejor_sitio.py) con las opciones pedidas."""
    if not args.mejor_sitio:
        return ejecutar_modulo("src.top_sitios", ["--top", str(args.top or 3)])
    resto = []
    for opcion, valor in (("--perfil", args.perfil), ("--peso-paro", args.peso_paro), ("--potencia-mw", args.potencia_mw),
                          ("--refrigeracion", args.refrigeracion), ("--wue-l-kwh", args.wue_l_kwh), ("--top", args.top)):
        if valor is not None:
            resto += [opcion, str(valor)]
    for opcion, lista in (("--sin", args.sin), ("--con", args.con)):
        if lista is not None:
            resto += [opcion, *lista]
    resto += [o for o, activa in (("--sin-filtro-cpd", args.sin_filtro_cpd), ("--sensibilidad", args.sensibilidad)) if activa]
    if args.estabilidad is not None:
        resto += ["--estabilidad", str(args.estabilidad)]
    return ejecutar_modulo("src.modelos.mejor_sitio", resto)


def main():
    parser = argparse.ArgumentParser(description="Pipeline Proyecto 3 · Viabilidad CPD")
    parser.add_argument("--descargar", action="store_true",
                        help="vuelve a descargar todos los datos de origen (AEMET, REE, SEPE, INE, Natura 2000) antes de limpiar")
    parser.add_argument("--solo", nargs="+", metavar="SCRIPT",
                        help="ejecuta solo estos scripts (ver --lista)")
    parser.add_argument("--lista", action="store_true", help="muestra los scripts y sale")
    parser.add_argument("--desde", metavar="SCRIPT", help="ejecuta este script y todos los siguientes (ver --lista)")
    parser.add_argument("--sin-descargas", action="store_true",
                        help="no usa internet: omite las descargas y trabaja solo con lo que ya hay en data/")
    parser.add_argument("--forzar", action="store_true", help="rehace también los pasos de modelos que ya están al día")
    parser.add_argument("--mejor-sitio", action="store_true",
                        help="incluye los pasos del modelo del mejor sitio de 9 factores (por defecto solo los 7 modelos por factor); "
                             "con --ranking imprime el ranking de ese modelo")
    ranking = parser.add_argument_group("ranking (con --ranking; las demás opciones de este grupo son del modelo de 9 factores y piden --mejor-sitio)")
    ranking.add_argument("--ranking", action="store_true", help="imprime el Top de los 7 modelos por factor y sale (con --mejor-sitio, el del modelo de 9 factores)")
    ranking.add_argument("--perfil", help="perfil de pesos de config.yaml (equilibrada, energia_verde, conectividad, refrigeracion, bajo_riesgo)")
    ranking.add_argument("--sin", nargs="*", metavar="FACTOR", help="excluye además estos factores (peso 0)")
    ranking.add_argument("--con", nargs="*", metavar="FACTOR", help="vuelve a incluir factores excluidos por defecto (p. ej. telecomunicaciones)")
    ranking.add_argument("--peso-paro", type=float, metavar="PORCENTAJE", help="peso del paro en la nota, en %% (0-100; por defecto 0)")
    ranking.add_argument("--sin-filtro-cpd", action="store_true", help="no comprueba si el CPD de referencia cabe (red y agua)")
    ranking.add_argument("--potencia-mw", type=float, metavar="MW", help="potencia TI del CPD para el filtro")
    ranking.add_argument("--refrigeracion", choices=["aire", "evaporativa", "adiabatica", "inmersion"], help="refrigeración del CPD para el filtro de agua")
    ranking.add_argument("--wue-l-kwh", type=float, metavar="L_POR_KWH", help="litros de agua por kWh del CPD")
    ranking.add_argument("--sensibilidad", action="store_true", help="cuántos municipios quedan según la distancia al nudo y el agua que se acepte")
    ranking.add_argument("--estabilidad", type=int, nargs="?", const=1000, metavar="SORTEOS", help="con cuánta frecuencia sale cada sitio al variar los pesos")
    ranking.add_argument("--top", type=int, help="cuántos sitios imprime (por defecto 3 con los 7 modelos)")
    parser.add_argument("--modelo-olalla", action="store_true",
                        help="imprime los resultados del modelo de ML de Olalla (elección de C, líneas base, importancia) y sale")
    args = parser.parse_args()

    if args.ranking or args.modelo_olalla:
        return ejecutar_ranking(args) if args.ranking else ejecutar_modulo("src.modelos.modelo_olalla", [])

    todos = {**DESCARGAS, **LIMPIEZAS, **CAPAS, **{n: p.descripcion for n, p in MODELOS.items()}}
    if args.lista:
        for nombre, descripcion in todos.items():
            if nombre in SOLO_A_MANO:
                extra = "  (solo con --descargar)"
            elif nombre in DESCARGAS:
                extra = "  (con --descargar o si faltan sus datos)"
            elif nombre in MEJOR_SITIO:
                extra = "  (solo con --mejor-sitio; se salta si ya está al día)"
            elif nombre in MODELOS:
                extra = "  (se salta si ya está al día)"
            else:
                extra = ""
            print(f"  {nombre:<26} {descripcion}{extra}")
        return 0

    if args.solo:
        desconocidos = [s for s in args.solo if s not in todos]
        if desconocidos:
            parser.error(f"scripts desconocidos: {', '.join(desconocidos)}. Usa --lista")
        pasos = {n: d for n, d in todos.items() if n in args.solo}
        if "movilidad_laboral" in args.solo and faltan_datos("movilidad_laboral_descarga"):
            pasos = {"movilidad_laboral_descarga": DESCARGAS["movilidad_laboral_descarga"], **pasos}
    else:
        descargas = {}
        for nombre, descripcion in DESCARGAS.items():
            if args.descargar:
                descargas[nombre] = descripcion
            elif faltan_datos(nombre) and nombre in SOLO_A_MANO:
                print(f"AVISO: faltan datos de {nombre} y no se descargan solos. Recupéralos con "
                      "'python run_pipeline.py --descargar' (con la clave de AEMET en .env)")
            elif faltan_datos(nombre):
                print(f"Faltan datos de {nombre}: se descargan antes de limpiar")
                descargas[nombre] = descripcion
        pasos = {**descargas, **LIMPIEZAS, **CAPAS, **{n: p.descripcion for n, p in MODELOS.items()}}

    if args.desde:
        if args.desde not in todos:
            parser.error(f"script desconocido en --desde: {args.desde}. Usa --lista")
        posicion = list(todos).index(args.desde)
        pasos = {n: d for n, d in pasos.items() if list(todos).index(n) >= posicion}
        if args.desde in DESCARGAS and args.desde not in pasos:
            pasos = {args.desde: DESCARGAS[args.desde], **pasos}
    if not (args.mejor_sitio or args.solo or args.desde in MEJOR_SITIO):
        pasos = {n: d for n, d in pasos.items() if n not in MEJOR_SITIO}
        print("Por defecto solo se usan los 7 modelos por factor; los pasos del mejor sitio de 9 factores "
              "(python run_pipeline.py --mejor-sitio) no se ejecutan.")
    if args.sin_descargas:
        quitados = [n for n in pasos if n in DESCARGAS]
        pasos = {n: d for n, d in pasos.items() if n not in DESCARGAS}
        if quitados:
            print(f"--sin-descargas: no se ejecutan las descargas ({', '.join(quitados)}); se usa lo que haya en data/raw/")

    # municipios.csv lo genera el paso "municipios"; sin él (ni el paso) no se puede seguir
    if not RUTA_MUNICIPIOS.exists() and "municipios" not in pasos:
        print(f"ERROR: falta la lista maestra de municipios: {RUTA_MUNICIPIOS.relative_to(RAIZ)}\n"
              "Casi todos los scripts la necesitan (codigo_ine, municipio, provincia, "
              "latitud, longitud). Genérala con: python run_pipeline.py --solo municipios")
        return 1

    inicio = time.time()
    hechos, saltados, omitidos, fallidos, opcionales_fallidos = [], [], [], [], []
    for nombre, descripcion in pasos.items():
        if nombre in MODELOS:
            paso = MODELOS[nombre]
            decision = decidir(paso, args.forzar, args.sin_descargas)
            if decision[0] == "saltar":
                saltados.append((nombre, decision[1]))
                print(f"\n--- {nombre}: saltado, {decision[1]}")
            elif decision[0] == "omitir":
                omitidos.append((nombre, decision[1], paso.opcional))
                print(f"\n--- {nombre}: omitido. {decision[1]}")
            elif ejecutar_modelo(paso, decision[1]):
                hechos.append(nombre)
            else:
                (opcionales_fallidos if paso.opcional else fallidos).append(nombre)
        elif ejecutar(nombre, descripcion):
            hechos.append(nombre)
        else:
            fallidos.append(nombre)

    print(f"\n{'=' * 70}\nResumen en {time.time() - inicio:.1f} s: {len(hechos)} ejecutados, {len(saltados)} saltados, "
          f"{len(omitidos)} omitidos, {len(fallidos) + len(opcionales_fallidos)} fallidos")
    if hechos:
        print(f"  Ejecutados: {', '.join(hechos)}")
    for nombre, motivo in saltados:
        print(f"  Saltado {nombre}: {motivo}")
    for nombre, motivo, opcional in omitidos:
        print(f"  Omitido {nombre}{' (opcional)' if opcional else ''}: {motivo}")
    if opcionales_fallidos:
        print(f"  Fallaron pasos opcionales: {', '.join(opcionales_fallidos)} (el resto sigue con lo disponible)")
    if fallidos:
        print(f"Fallaron: {', '.join(fallidos)} (mira el error encima de cada uno)")
        return 1
    if any(not opcional for _, _, opcional in omitidos):
        print("Hay pasos obligatorios sin hacer por falta de datos: sigue los comandos de arriba y vuelve a ejecutar.")
        return 1
    print("Resultados en data/processed/ (CSV), en data/silver/ y data/gold/ (Parquet) "
          "y en data/warehouse.duckdb (Data Warehouse)")
    if not args.solo:         # con los datos recién generados: el mejor sitio de España según los 7 modelos por factor
        print()
        ejecutar_modulo("src.top_sitios", [])
    return 0


if __name__ == "__main__":
    sys.exit(main())
