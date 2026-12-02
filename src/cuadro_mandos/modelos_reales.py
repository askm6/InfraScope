"""Enganche de los modelos del proyecto: el modo «Real» del cuadro de mandos.

La app tiene dos fuentes de datos (botón «Vista previa / Real» de la barra de arriba):

- Vista previa: lo de ahora. Nota y costes provisionales calculados en el prototipo con los datos limpios
  (contrato.calcular_nota y contrato.estimar_costes; ver AVISO_PROVISIONAL y AVISO_COSTES).
- Real: lo que den los modelos. Cada función de abajo es el sitio donde se conecta uno. Mientras lleve
  @pendiente, la app sabe que falta y lo enseña, en vez de inventarse datos.

Para conectar un modelo: quitar @pendiente de su función y hacer que devuelva lo que dice su docstring.
En cuanto estén los dos necesarios (índice y consumos), el mapa, las tarjetas y el ranking salen con los
datos reales sin tocar nada más: municipios() devuelve la misma tabla que la vista previa (mismas
columnas). El test test_al_conectar_los_modelos_el_modo_real_da_las_mismas_tablas comprueba ese contrato.
"""
import functools
from dataclasses import dataclass

from src.cuadro_mandos import contrato as c


@dataclass(frozen=True)
class Modelo:
    nombre: str
    issue: str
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
        super().__init__("Faltan por conectar: " + ", ".join(f"{m.nombre} ({m.issue})" for m in self.pendientes))


def pendiente(modelo):
    """Marca la función de un modelo que aún no está conectado: al llamarla, avisa en vez de inventar datos."""
    def marcar(funcion):
        @functools.wraps(funcion)
        def sin_conectar(*args, **kwargs):
            raise ModeloNoConectado(f"{modelo.nombre} ({modelo.issue}) aún no está conectado")
        sin_conectar.modelo_pendiente = modelo
        return sin_conectar
    return marcar


# ---------------- Aquí se conecta cada modelo ----------------

@pendiente(INDICE)
def nota_viabilidad(municipios, pesos):
    """Nota de 0 a 10 de cada municipio: pd.Series con el mismo índice que `municipios`. `pesos` es
    {Dimension: peso} (suman 1), lo que elige el usuario en «¿Qué es lo más importante para ti?»."""


@pendiente(CLASIFICADOR)
def probabilidad_cpd(municipios):
    """De 0 a 1, cuánto se parece cada sitio a los CPD que ya existen: pd.Series con el mismo índice."""


@pendiente(CONSUMOS)
def consumos(municipios, proyecto):
    """DataFrame con el mismo índice que `municipios` y las columnas de COLUMNAS_CONSUMOS, para el
    `proyecto` del usuario (inversión, años y refrigeración)."""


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
    nota = nota_viabilidad(tabla, proyecto.pesos_dict)
    semaforo = nota.map(c.Semaforo.de_nota)
    tabla = tabla.assign(nota=nota, semaforo=semaforo.map(lambda s: s.name), color=semaforo.map(lambda s: s.color),
                         ranking=nota.rank(ascending=False, method="min").astype(int))
    tabla = tabla.join(consumos(tabla, proyecto)[list(COLUMNAS_CONSUMOS)])
    if conectado(CLASIFICADOR):
        tabla = tabla.assign(probabilidad_cpd=probabilidad_cpd(tabla))
    if conectado(SIMULADOR):
        tabla = tabla.join(economia(tabla, proyecto)[list(COLUMNAS_ECONOMIA)])
    return tabla
