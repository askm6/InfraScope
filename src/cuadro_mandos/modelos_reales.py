"""Enganche de los modelos del proyecto: el modo «Real» del cuadro de mandos.

La app tiene dos fuentes de datos (botón «Vista previa / Real» de la barra de arriba):

- Vista previa: la nota y el ranking del modelo de Olalla (con_nota_del_modelo) y los costes provisionales
  del prototipo (contrato.estimar_costes; ver AVISO_COSTES).
- Real: lo que den los modelos. Cada función de abajo es el sitio donde se conecta uno. Mientras lleve
  @pendiente, la app sabe que falta y lo enseña, en vez de inventarse datos.

Para conectar un modelo: quitar @pendiente de su función y hacer que devuelva lo que dice su docstring.
Conectados: el índice (modelo de Olalla, src/modelos/viabilidad_olalla.py) y los consumos (simulador,
src/simulador.py). El ranking de provincias del modo Real usa la misma regla que el modelo de Olalla
(ranking_provincias, más abajo).
En cuanto estén los dos necesarios (índice y consumos), el mapa, las tarjetas y el ranking salen con los
datos reales sin tocar nada más: municipios() devuelve la misma tabla que la vista previa (mismas
columnas). El test test_al_conectar_los_modelos_el_modo_real_da_las_mismas_tablas comprueba ese contrato.
"""
import functools
from dataclasses import dataclass, replace

import pandas as pd
import streamlit as st

from src.cuadro_mandos import contrato as c


@dataclass(frozen=True)
class Modelo:
    nombre: str
    issue: str            # solo para el equipo (código y documentación): la app no lo enseña
    da: str               # qué aporta a la app, en una frase
    necesario: bool       # sin él no hay mapa (la nota y el coste de cada sitio)


INDICE = Modelo("Índice de viabilidad", "#56", "la nota de 0 a 10 de cada municipio", True)
CLASIFICADOR = Modelo("Clasificador con los CPD que ya existen", "#59", "cuánto se parece cada sitio a los CPD reales", False)
CONSUMOS = Modelo("Energía, agua e impacto del CPD", "#61", "la luz, el agua y lo que cuestan en cada sitio", True)
SIMULADOR = Modelo("Simulador económico", "#62", "el coste total, el VAN, la TIR y los años para recuperar la inversión", False)
PREVISIONES = Modelo("Previsiones a 10 años", "#60", "la demanda eléctrica, el precio de la luz y los embalses", False)
MODELOS = (INDICE, CLASIFICADOR, CONSUMOS, SIMULADOR, PREVISIONES)

# Las columnas que tiene que dar el modelo de consumos (las mismas que contrato.estimar_costes)
COLUMNAS_CONSUMOS = ("potencia_mw", "energia_gwh_anual", "agua_m3_anual", "coste_energia_meur", "coste_agua_meur",
                     "coste_operativo_meur")
COLUMNAS_ECONOMIA = ("van_meur", "tir_pct", "anios_recuperacion")


class ModeloNoConectado(Exception):
    """Se ha llamado a la función de un modelo que aún no está conectado."""


class ModelosPendientes(Exception):
    """El modo Real aún no puede dar el mapa: falta conectar algún modelo necesario."""

    def __init__(self, pendientes):
        self.pendientes = tuple(pendientes)
        super().__init__("Faltan por conectar: " + ", ".join(m.nombre for m in self.pendientes))


def pendiente(modelo):
    """Marca la función de un modelo que aún no está conectado: al llamarla, avisa en vez de inventar datos."""
    def marcar(funcion):
        @functools.wraps(funcion)
        def sin_conectar(*args, **kwargs):
            raise ModeloNoConectado(f"{modelo.nombre} aún no está conectado")
        sin_conectar.modelo_pendiente = modelo
        return sin_conectar
    return marcar


# ---------------- Aquí se conecta cada modelo ----------------

# Columnas del modelo de Olalla que se pasan a la tabla del mapa
COLUMNAS_MODELO = ("nota", "estado", "motivo", *(d.columna for d in c.Dimension), "superficie_industrial_ha")
FUENTE_NOTA = "viabilidad_olalla"         # columna fuente_nota: de dónde sale la nota en modo Real


@st.cache_data(show_spinner=False)
def _tabla_modelo():
    """Los datos de entrada del modelo de Olalla (Gold + Silver), una vez por sesión: tarda unos segundos."""
    from src.modelos import viabilidad_olalla
    return viabilidad_olalla.cargar_tabla()


COLUMNAS_SITIO = ("sitio_poligono", "sitio_hectareas", "sitio_latitud", "sitio_longitud")


@st.cache_data(show_spinner=False)
def _sitios_modelo():
    """El polígono industrial que elige el modelo de Olalla en cada municipio que tiene alguno, con la misma
    regla que viabilidad_olalla.por_provincia: elegir_sitio con la superficie del CPD de referencia y el nudo de
    REE con capacidad más cercano. Una fila por municipio (índice codigo_ine) con COLUMNAS_SITIO."""
    import yaml

    from src import lago
    from src.modelos import viabilidad_olalla
    areas = lago.leer("suelo_industrial_areas")
    nudos = lago.leer("red_electrica_nudos", ["nudo", "latitud", "longitud"])
    with open(c.CONFIG, encoding="utf-8") as f:
        superficie_cpd = yaml.safe_load(f)["cpd_referencia"]["superficie_m2"]
    coordenadas_nudo = nudos.dropna(subset=["latitud", "longitud"]).drop_duplicates("nudo").set_index("nudo")
    tabla = _tabla_modelo()
    nudo_de = tabla.set_index(tabla["codigo_ine"].astype(str).str.zfill(5))["nudo_con_capacidad_cercano"]
    filas = []
    for codigo, grupo in areas.dropna(subset=["codigo_ine"]).groupby(areas["codigo_ine"].astype(str).str.zfill(5)):
        nudo = nudo_de.get(codigo)
        lat_nudo = lon_nudo = None
        if isinstance(nudo, str) and nudo in coordenadas_nudo.index:
            lat_nudo, lon_nudo = coordenadas_nudo.loc[nudo, ["latitud", "longitud"]]
        sitio = viabilidad_olalla.elegir_sitio(grupo, lat_nudo, lon_nudo, superficie_cpd)
        if sitio is not None:
            filas.append({"codigo_ine": codigo, "sitio_poligono": sitio["id_area"],
                          "sitio_hectareas": round(sitio["superficie_m2"] / 10_000, 1),
                          "sitio_latitud": sitio["lat_punto_interior"], "sitio_longitud": sitio["lon_punto_interior"]})
    return pd.DataFrame(filas, columns=["codigo_ine", *COLUMNAS_SITIO]).set_index("codigo_ine")


def anadir_sitios(municipios, sitios):
    """Añade COLUMNAS_SITIO (vacías si el municipio no tiene polígono industrial registrado)."""
    codigos = municipios["codigo_ine"].astype(str).str.zfill(5)
    elegidos = sitios.reindex(codigos)
    return municipios.assign(**{columna: elegidos[columna].to_numpy() for columna in COLUMNAS_SITIO})


def pesos_de_la_nota(pesos):
    """{Dimension: peso} con los que el modelo de Olalla calcula de verdad la nota (pesos_del_modelo), para
    enseñarlos en la ficha y en el menú: con «Equilibrada» son los de config.yaml, no los de pesos_score."""
    from src.modelos import viabilidad_olalla
    del_modelo = pesos_del_modelo(pesos, viabilidad_olalla.cargar_configuracion())
    return c.normalizar_pesos({d: del_modelo.get(d.clave, 0.0) for d in c.Dimension})


def pesos_del_modelo(pesos, configuracion):
    """{Dimension: peso} del cuadro de mandos -> {dimension: peso} para viabilidad_olalla.

    La prioridad «Equilibrada» del cuadro de mandos usa pesos_score, que no son los del modelo. En modo
    Real, si el usuario deja «Equilibrada», se usan los pesos del modelo (sección viabilidad_olalla de
    config.yaml) para que el mapa dé lo mismo que `python -m src.modelos.viabilidad_olalla`. Los otros
    perfiles ya son iguales en los dos sitios."""
    pesos = c.normalizar_pesos(pesos)
    equilibrada = c.normalizar_pesos(c.Prioridad.EQUILIBRADA.pesos)
    if all(abs(pesos[d] - equilibrada[d]) < 1e-6 for d in c.Dimension):
        return dict(configuracion.pesos)
    return {d.clave: float(p) for d, p in pesos.items()}


@pendiente(INDICE)
def _sin_conectar(municipios, pesos):
    """Solo para los tests: así es como se ve el índice sin conectar."""


def nota_viabilidad(municipios, pesos):
    """El índice del modo Real: la nota del modelo de Olalla (ver nota_del_modelo)."""
    return nota_del_modelo(municipios, pesos)


def con_nota_del_modelo(municipios, pesos):
    """La tabla del mapa con la nota del modelo de Olalla, semáforo, color y ranking (1 = mejor de España).
    Es lo que usa la vista previa: así las dos vistas dan las mismas notas y el mismo ranking."""
    tabla = anadir_sitios(unir_modelo(municipios, nota_del_modelo(municipios, pesos)), _sitios_modelo())
    return _con_semaforo(tabla, tabla["nota"])


def _con_semaforo(tabla, nota):
    semaforo = nota.map(c.Semaforo.de_nota)
    return tabla.assign(nota=nota, semaforo=semaforo.map(lambda s: s.name), color=semaforo.map(lambda s: s.color),
                        ranking=nota.rank(ascending=False, method="min").astype(int))


def nota_del_modelo(municipios, pesos):
    """Nota de 1 a 10 de cada municipio con el modelo de Olalla (src/modelos/viabilidad_olalla.py).

    `pesos` es {Dimension: peso}, lo que elige el usuario en «¿Qué es lo más importante para ti?».
    Devuelve un DataFrame con el mismo índice que `municipios` y las columnas de COLUMNAS_MODELO: nota
    (vacía si el modelo no da nota), estado y motivo del modelo, dim_* (1-10) y el suelo industrial."""
    from src.modelos import viabilidad_olalla
    configuracion = viabilidad_olalla.cargar_configuracion()
    configuracion = replace(configuracion, pesos=pesos_del_modelo(pesos, configuracion))
    tabla = _tabla_modelo()
    resultado = viabilidad_olalla.calcular(tabla, configuracion).municipios
    resultado = resultado.merge(tabla[["codigo_ine", "superficie_industrial_ha"]], on="codigo_ine", how="left")
    resultado = resultado.set_index(resultado["codigo_ine"].astype(str).str.zfill(5))
    codigos = municipios["codigo_ine"].astype(str).str.zfill(5)
    return resultado.reindex(codigos)[list(COLUMNAS_MODELO)].set_axis(municipios.index)


def unir_modelo(municipios, modelo):
    """Pone en la tabla del mapa la nota y las dimensiones del modelo de Olalla.

    Los municipios sin nota del modelo («datos insuficientes» o «descartado») quedan como no aptos, con
    el motivo del modelo: el mapa los pinta en gris y no entran en el ranking. Como el mapa necesita un
    número, su nota se guarda como 0 (no es una nota: la tarjeta enseña el motivo)."""
    sin_nota = modelo["nota"].isna()
    apto = municipios["apto"].fillna(False).astype(bool) & ~sin_nota if "apto" in municipios else ~sin_nota
    motivo = modelo["motivo"].where(sin_nota, None)
    if "motivo_descarte" in municipios:
        motivo = motivo.fillna(municipios["motivo_descarte"].where(~apto))
    columnas = {d.columna: modelo[d.columna] for d in c.Dimension}
    return municipios.assign(**columnas, nota=modelo["nota"].fillna(0.0), apto=apto,
                             motivo_descarte=motivo, estado_modelo=modelo["estado"],
                             superficie_industrial_ha=modelo["superficie_industrial_ha"], fuente_nota=FUENTE_NOTA)


def ranking_provincias(tabla):
    """Ranking de provincias con la regla del modelo de Olalla (viabilidad_olalla.por_provincia): el
    municipio recomendado es el de mejor nota que tiene suelo industrial registrado; si ninguno lo tiene,
    el de mejor nota. Mismas columnas que contrato.ranking_provincias."""
    if "superficie_industrial_ha" not in tabla:
        return c.ranking_provincias(tabla)
    aptos = tabla[tabla["apto"]]
    con_suelo = aptos["superficie_industrial_ha"].fillna(0) > 0
    provincia_con_suelo = con_suelo.groupby(aptos["codigo_provincia"]).transform("any")
    candidatos = aptos[con_suelo | ~provincia_con_suelo]
    ranking = c.ranking_provincias(candidatos).drop(columns=["n_aptos", "nota_media"])
    resumen = aptos.groupby("codigo_provincia").agg(n_aptos=("codigo_ine", "size"), nota_media=("nota", "mean"))
    ranking = ranking.merge(resumen, on="codigo_provincia")
    sitio = [s for s in COLUMNAS_SITIO if s in tabla]
    if sitio:                                       # coordenadas del polígono que elige el modelo
        ranking = ranking.merge(tabla.set_index("codigo_ine")[sitio], left_on="codigo_ine_recomendado",
                                right_index=True, how="left")
    return ranking


@pendiente(CLASIFICADOR)
def probabilidad_cpd(municipios):
    """De 0 a 1, cuánto se parece cada sitio a los CPD que ya existen: pd.Series con el mismo índice."""


def personal_del_proyecto(referencia, potencia_mw):
    """Empleo directo del CPD del usuario. SUPUESTO: la plantilla crece en proporción a la potencia, con la
    misma relación que el CPD de referencia de config.yaml (120 personas / 30 MW = 4 por MW). No hay fuente
    de empleo por MW; al menos 1 persona."""
    return max(1, round(referencia.personal * potencia_mw / referencia.potencia_ti_mw))


def balance_del_proyecto(proyecto):
    """Balance anual (src/simulador.py, issue #61) del CPD que pide el usuario: el CPD de referencia de
    config.yaml con la potencia que da su inversión, el PUE y WUE de su refrigeración y la plantilla
    escalada a esa potencia (personal_del_proyecto)."""
    from src.cpd import Refrigeracion
    from src.cpd_config import cargar_cpd
    from src.simulador import calcular_balance, cargar_hipotesis
    referencia = cargar_cpd(c.CONFIG)
    cpd = replace(referencia, potencia_ti_mw=proyecto.potencia_mw, pue=proyecto.refrigeracion.pue,
                  personal=personal_del_proyecto(referencia, proyecto.potencia_mw),
                  wue_l_kwh=proyecto.refrigeracion.wue_l_kwh,
                  refrigeracion=Refrigeracion[proyecto.refrigeracion.name],
                  inversion_inicial_eur=proyecto.inversion_meur * 1_000_000)
    return calcular_balance(cpd, cargar_hipotesis(c.CONFIG))


def consumos(municipios, proyecto):
    """DataFrame con el mismo índice que `municipios` y las columnas de COLUMNAS_CONSUMOS, para el
    `proyecto` del usuario (inversión, años y refrigeración). La energía y el agua salen del simulador
    (calcular_balance); el coste usa la energía comprada a la red × el precio medio de la luz y el agua ×
    el coste del agua de cada municipio, durante los años del proyecto."""
    balance = balance_del_proyecto(proyecto)
    coste_energia = balance.energia_red_mwh * municipios["precio_medio_eur_mwh"] * proyecto.anios / 1e6
    coste_agua = balance.agua_m3_anio * municipios["coste_unitario_eur_m3"] * proyecto.anios / 1e6
    return pd.DataFrame({
        "potencia_mw": round(proyecto.potencia_mw, 1),
        "energia_gwh_anual": round(balance.energia_total_mwh / 1000, 1),
        "agua_m3_anual": round(balance.agua_m3_anio),
        "coste_energia_meur": coste_energia.round(2),
        "coste_agua_meur": coste_agua.round(3),
        "coste_operativo_meur": (coste_energia + coste_agua).round(2),
    }, index=municipios.index)


# ---------------- Datos de la ficha: las preguntas del enunciado ----------------
# La ficha de cada municipio responde, sin escribir la pregunta, a lo que pide el enunciado: cuánto pesa el
# CPD sobre el municipio, si la red eléctrica y el agua aguantan, el coste, el entorno y la demanda futura.

COLUMNAS_FICHA = ("nudo_con_capacidad_cercano", "nudo_con_capacidad_km", "nudo_con_capacidad_disp_rdt_demanda_mw",
                  "suministro_total_l_hab_dia", "anio_agua", "riesgo_ambiental")


@st.cache_data(show_spinner=False)
def _datos_ficha():
    """Una fila por municipio (índice codigo_ine) con COLUMNAS_FICHA: el nudo de REE con capacidad más cercano
    (de red_electrica_municipios, la misma tabla que usa el modelo de Olalla), el agua suministrada del último año con dato y el riesgo ambiental.
    Si falta algún archivo del lago, esas columnas quedan vacías (la ficha dice «sin datos»)."""
    from src import lago
    partes = []
    try:
        red = lago.leer("red_electrica_municipios", ["codigo_ine", *COLUMNAS_FICHA[:3]])
        partes.append(red.assign(codigo_ine=red["codigo_ine"].astype(str)).drop_duplicates("codigo_ine")
                      .set_index("codigo_ine"))
    except (FileNotFoundError, KeyError):
        pass
    try:
        agua = lago.leer("agua_suministro_municipios", ["codigo_ine", "anio", "suministro_total_l_hab_dia"])
        agua = (agua.dropna(subset=["suministro_total_l_hab_dia"]).sort_values("anio")
                .drop_duplicates("codigo_ine", keep="last").rename(columns={"anio": "anio_agua"}))
        partes.append(agua.assign(codigo_ine=agua["codigo_ine"].astype(str)).set_index("codigo_ine"))
    except (FileNotFoundError, KeyError):
        pass
    try:
        espacios = lago.leer("espacios_protegidos_municipios", ["codigo_ine", "riesgo_ambiental"])
        partes.append(espacios.assign(codigo_ine=espacios["codigo_ine"].astype(str))
                      .drop_duplicates("codigo_ine").set_index("codigo_ine"))
    except (FileNotFoundError, KeyError):
        pass
    datos = pd.concat(partes, axis=1) if partes else pd.DataFrame()
    return datos.reindex(columns=list(COLUMNAS_FICHA))


@st.cache_data(show_spinner=False)
def _previsiones_demanda():
    """Previsión mensual de la demanda eléctrica (MWh) del modelo elegido para cada serie (data/gold/previsiones).
    Columnas ambito, fecha, prevision y dentro_horizonte_evaluado. Vacía si falta el archivo."""
    from src import lago
    try:
        previsiones = lago.leer("previsiones")
    except FileNotFoundError:
        return pd.DataFrame(columns=["ambito", "fecha", "prevision", "dentro_horizonte_evaluado"])
    elegidas = previsiones[previsiones["seleccionado"] & (previsiones["variable"] == "demanda_electrica")]
    return elegidas[["ambito", "fecha", "prevision", "dentro_horizonte_evaluado"]]


@st.cache_data(show_spinner=False)
def _factor_emision():
    """Factor de emisión de la red (tCO2/MWh) del simulador, o None si faltan los datos de REE."""
    from src import simulador
    try:
        return simulador.factor_emision(pd.read_csv(simulador.RAIZ / simulador.RUTA_EMISIONES),
                                        pd.read_csv(simulador.RAIZ / simulador.RUTA_DEMANDA_NACIONAL))
    except (FileNotFoundError, ValueError):
        return None


def _normalizar(texto):
    """'Cataluña/Catalunya' → 'cataluna': sin tildes, en minúsculas y sin el nombre en la otra lengua."""
    import unicodedata
    sin_tildes = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return sin_tildes.split("/")[0].strip().lower()


def demanda_anual_ccaa(previsiones, ccaa):
    """Demanda eléctrica prevista de la comunidad `ccaa` por año completo: DataFrame con anio, gwh y
    comprobado (True si todos sus meses caen en el horizonte que se comparó con datos reales).
    Las series se llaman más corto que las CCAA del INE ('Madrid' frente a 'Comunidad de Madrid'), así que
    se busca la serie con la que termina el nombre. None si no hay una única serie (p. ej. Ceuta y Melilla)."""
    if not isinstance(ccaa, str) or previsiones.empty:
        return None
    objetivo = _normalizar(ccaa)
    ambitos = [a for a in previsiones["ambito"].unique() if objetivo.endswith(_normalizar(a))]
    if len(ambitos) != 1:
        return None
    serie = previsiones[previsiones["ambito"] == ambitos[0]]
    anual = serie.groupby(pd.to_datetime(serie["fecha"]).dt.year).agg(
        gwh=("prevision", lambda s: s.sum() / 1000), meses=("prevision", "size"),
        comprobado=("dentro_horizonte_evaluado", "all"))
    anual = anual[anual["meses"] == 12].drop(columns="meses")
    return anual.rename_axis("anio").reset_index() if len(anual) else None


def ficha(fila, extra, balance, proyecto, factor=None):
    """Las cifras con las que la ficha responde al enunciado, para un municipio (`fila` de la tabla del mapa
    y `extra`, su fila de _datos_ficha). Lo que no se puede calcular queda en None."""
    from src.simulador import DIAS_ANIO, LITROS_POR_M3, porcentaje_impacto

    def dato(serie, columna):
        valor = serie.get(columna) if serie is not None else None
        return None if valor is None or pd.isna(valor) else valor

    luz_pct, _ = porcentaje_impacto(balance.energia_red_mwh, dato(fila, "demanda_mwh_estimada"))
    suministro, poblacion = dato(extra, "suministro_total_l_hab_dia"), dato(fila, "poblacion")
    agua_municipio = suministro * poblacion * DIAS_ANIO / LITROS_POR_M3 if suministro and poblacion else None
    agua_pct, _ = porcentaje_impacto(balance.agua_m3_anio, agua_municipio)
    libres = dato(extra, "nudo_con_capacidad_disp_rdt_demanda_mw")
    necesarios = proyecto.potencia_mw * proyecto.refrigeracion.pue
    coste = dato(fila, "coste_operativo_meur")
    return {
        "luz_pct": luz_pct, "agua_pct": agua_pct, "agua_municipio_m3": agua_municipio,
        "mw_necesarios": necesarios, "nudo": dato(extra, "nudo_con_capacidad_cercano"),
        "nudo_km": dato(extra, "nudo_con_capacidad_km"), "mw_libres": libres,
        "cabe_en_la_red": None if libres is None else libres >= necesarios,
        "coste_anual_meur": None if coste is None else coste / proyecto.anios,
        "energia_cpd_mwh": balance.energia_red_mwh, "agua_cpd_m3": balance.agua_m3_anio,
        "agua_cpd_m3_dia": balance.agua_m3_anio / DIAS_ANIO,
        # Habitantes del municipio que gastan en un año la misma agua que el CPD (suministro por habitante)
        "agua_habitantes": (balance.agua_m3_anio / (suministro * DIAS_ANIO / LITROS_POR_M3)) if suministro else None,
        "refrigeracion": proyecto.refrigeracion,
        "empleo_directo": balance.empleo_directo,
        "co2_t_anio": None if factor is None else balance.energia_red_mwh * factor.tco2_por_mwh,
        "riesgo_ambiental": dato(extra, "riesgo_ambiental"),
    }


# Umbrales para explicar con palabras el peso del CPD sobre el municipio (% de su consumo). SUPUESTO: son
# orientativos, elegidos para leer la cifra, no salen de ninguna norma.
PESO_POCO, PESO_MUCHO = 10, 50


def _num(valor, decimales=1):
    texto = f"{valor:,.{decimales}f}"
    return texto.replace(",", "§").replace(".", ",").replace("§", ".")


def explicaciones(f, fila, demanda=None):
    """Una frase por bloque de la ficha que dice, en lenguaje llano, qué significa el dato de ficha().
    `demanda` es la de demanda_anual_ccaa (o None). Devuelve un dict bloque → texto (o None si no hay datos)."""
    municipio = fila.get("municipio", "el municipio")
    textos = {}

    luz = f["luz_pct"]
    if luz is None:
        textos["peso"] = None
    elif luz < PESO_POCO:
        textos["peso"] = (f"Poco: por cada 100 kWh que gasta hoy {municipio}, el CPD gastaría otros {_num(luz)}. "
                          "La red local lo puede absorber sin cambios grandes.")
    elif luz < PESO_MUCHO:
        textos["peso"] = (f"Bastante: el CPD sumaría un {_num(luz, 0)} % a la luz de {municipio}. Se notaría en la "
                          "red local y conviene hablar antes con la distribuidora.")
    elif luz < 100:
        textos["peso"] = (f"Mucho: el CPD gastaría casi tanto como todo {municipio}. Haría falta reforzar la "
                          "conexión de la zona.")
    else:
        textos["peso"] = (f"Más que todo el municipio: el CPD gastaría {_num(luz / 100)} veces la luz de "
                          f"{municipio}. Sería con diferencia su mayor consumidor y necesitaría su propia "
                          "conexión a la red de alta tensión.")

    if f["cabe_en_la_red"] is None:
        textos["red"] = "No se puede saber si cabe: no hay datos de nudos con capacidad cerca."
    elif f["cabe_en_la_red"]:
        veces = f["mw_libres"] / f["mw_necesarios"]
        textos["red"] = (f"Cabe: el nudo tiene {_num(veces)} veces la potencia que necesitas. Es la capacidad "
                         "publicada por REE; no garantiza el permiso de conexión.")
    else:
        textos["red"] = (f"No cabe: el nudo solo tiene {_num(f['mw_libres'], 0)} MW libres y necesitas "
                         f"{_num(f['mw_necesarios'])}. Habría que buscar otro nudo o un CPD más pequeño.")

    refrigeracion = f.get("refrigeracion")
    if refrigeracion is None:
        textos["refrigeracion"] = None
    else:
        from src.cuadro_mandos.contrato import Refrigeracion
        menos_agua = min(Refrigeracion, key=lambda r: r.wue_l_kwh)
        texto = (f"El agua se usa para enfriar los servidores. Con la refrigeración elegida ({refrigeracion.etiqueta}) "
                 f"se gastan {_num(refrigeracion.wue_l_kwh, 2)} litros por cada kWh de los servidores")
        if f.get("agua_habitantes"):
            texto += f": lo mismo que gastan en un año unas {_num(f['agua_habitantes'], 0)} personas de {municipio}"
        texto += "."
        if refrigeracion is not menos_agua:
            ahorro = f["agua_cpd_m3"] * menos_agua.wue_l_kwh / refrigeracion.wue_l_kwh
            texto += (f" Con {menos_agua.etiqueta} bajaría a unos {_num(ahorro, 0)} m³ al año; "
                      "puedes cambiarla arriba, en Tu proyecto.")
        textos["refrigeracion"] = texto

    perdidas = fila.get("pct_perdidas_reales")
    if perdidas is None or pd.isna(perdidas):
        textos["agua"] = None
    else:
        textos["agua"] = (f"De cada 100 litros que entran en la red de {municipio}, se pierden {_num(perdidas, 0)} "
                          "antes de llegar al grifo (fugas). Cuantas más pérdidas, más presión sobre el agua.")

    distancia = fila.get("dist_min_km")
    if distancia is None or pd.isna(distancia):
        textos["entorno"] = None
    else:
        textos["entorno"] = ("La luz renovable no emite CO₂: cuanto más alto el %, más limpio el CPD. Y cuanto "
                             "más cerca de un espacio protegido, más exigente puede ser la evaluación ambiental "
                             f"(aquí está a {_num(distancia)} km).")

    energia, agua = fila.get("coste_energia_meur"), fila.get("coste_agua_meur")
    if energia is None or agua is None or pd.isna(energia) or pd.isna(agua) or energia + agua <= 0:
        textos["coste"] = None
    else:
        textos["coste"] = (f"Es lo que pagarías de luz y agua para que funcione. La luz es el {_num(energia / (energia + agua) * 100, 0)} % "
                           "del total; el agua casi no cuenta. No incluye construir el edificio ni los sueldos.")

    if demanda is None or len(demanda) < 2:
        textos["demanda"] = None
    else:
        cambio = (demanda["gwh"].iloc[-1] / demanda["gwh"].iloc[0] - 1) * 100
        tendencia = ("casi no cambia" if abs(cambio) < 2 else "sube" if cambio > 0 else "baja")
        textos["demanda"] = (f"La previsión dice que la luz que gasta la comunidad {tendencia} "
                             f"({'+' if cambio >= 0 else ''}{_num(cambio)} % de {demanda['anio'].iloc[0]} a "
                             f"{demanda['anio'].iloc[-1]}). Si sube mucho, la red irá más apretada y la luz "
                             "podría encarecerse.")
    return textos


def ficha_del_municipio(fila, proyecto):
    """ficha() con los datos del lago y el balance del proyecto del usuario (lo que usa la app)."""
    datos = _datos_ficha()
    codigo = str(fila["codigo_ine"]).zfill(5)
    extra = datos.loc[codigo] if codigo in datos.index else None
    return ficha(fila, extra, balance_del_proyecto(proyecto), proyecto, _factor_emision())


def demanda_de_la_comunidad(ccaa):
    return demanda_anual_ccaa(_previsiones_demanda(), ccaa)


@pendiente(SIMULADOR)
def economia(municipios, proyecto):
    """DataFrame con el mismo índice que `municipios` y las columnas de COLUMNAS_ECONOMIA."""


@pendiente(PREVISIONES)
def previsiones(proyecto):
    """Series a 10 años (demanda eléctrica, precio de la luz y embalses) para la vista de previsiones."""


FUNCION = {INDICE: "nota_viabilidad", CLASIFICADOR: "probabilidad_cpd", CONSUMOS: "consumos",
           SIMULADOR: "economia", PREVISIONES: "previsiones"}


def conectado(modelo):
    """True si la función del modelo ya no lleva @pendiente (se mira la del módulo en ese momento)."""
    return not hasattr(globals()[FUNCION[modelo]], "modelo_pendiente")


def municipios(proyecto):
    """La tabla de municipios del modo Real: las mismas columnas que la vista previa, con los datos de los
    modelos. Si falta un modelo necesario, lanza ModelosPendientes (la app enseña cuáles)."""
    faltan = [m for m in MODELOS if m.necesario and not conectado(m)]
    if faltan:
        raise ModelosPendientes(faltan)
    tabla = c.cargar_municipios()
    modelo = nota_viabilidad(tabla, proyecto.pesos_dict)
    if isinstance(modelo, pd.DataFrame):                 # el modelo de Olalla: nota, dimensiones y motivos
        tabla = anadir_sitios(unir_modelo(tabla, modelo), _sitios_modelo())
        nota = tabla["nota"]
    else:                                                # un modelo que solo da la nota (p. ej. en los tests)
        nota = modelo
    tabla = _con_semaforo(tabla, nota)
    tabla = tabla.join(consumos(tabla, proyecto)[list(COLUMNAS_CONSUMOS)])
    if conectado(CLASIFICADOR):
        tabla = tabla.assign(probabilidad_cpd=probabilidad_cpd(tabla))
    if conectado(SIMULADOR):
        tabla = tabla.join(economia(tabla, proyecto)[list(COLUMNAS_ECONOMIA)])
    return tabla
