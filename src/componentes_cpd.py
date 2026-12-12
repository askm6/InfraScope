"""Desglose de los componentes principales del CPD: cantidad × precio unitario = coste.

Es un REPARTO informativo de una parte de la inversión inicial, no un coste que se sume a ella: los
equipos TI ya están dentro de `inversion_inicial_eur`, así que aquí solo se compara su coste con ese
total (porcentaje y «resto no desglosado»). No cambia los flujos, el VAN, la TIR ni el payback.

Los precios salen de la sección `componentes_cpd` de config/config.yaml. Si un precio es null no tiene
fuente todavía: el componente queda «pendiente» y no entra en el total (no se inventa ninguna cifra).

Cantidades:
    servidores, racks y almacenamiento: de cpd_referencia, escaladas con la potencia TI
    (cantidad = valor de referencia × potencia del proyecto / potencia de referencia);
    RAM: servidores × ram_gb_por_servidor.

Uso:
    python -m src.componentes_cpd
"""
import sys
from dataclasses import dataclass, field, replace
from pathlib import Path

import pandas as pd
import yaml

try:                                    # python -m src.componentes_cpd
    from src.cpd import CPD
    from src.cpd_config import cargar_cpd
except ImportError:                     # python src/componentes_cpd.py
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from src.cpd import CPD
    from src.cpd_config import cargar_cpd

RAIZ = Path(__file__).resolve().parents[1]
RUTA_CONFIG = RAIZ / "config" / "config.yaml"
EUR_POR_MEUR = 1_000_000
TB_POR_PB = 1000                        # unidades del SI (1 PB = 1000 TB), como las fichas de los fabricantes

CLAVES = ("ram_gb_por_servidor", "precio_servidor_eur", "precio_ram_eur_gb",
          "precio_almacenamiento_eur_tb", "precio_rack_eur")
COLUMNAS = ["componente", "cantidad", "unidad", "precio_unitario_eur", "coste_eur", "pct_inversion"]


def _no_negativo(valor, nombre):
    """None se queda en None (sin fuente todavía); un número debe ser ≥ 0 y no un booleano."""
    if valor is None:
        return None
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        raise TypeError(f"{nombre} debe ser un número o null.")
    if valor < 0 or valor != valor:
        raise ValueError(f"{nombre} no puede ser negativo ni NaN.")
    return float(valor)


@dataclass(frozen=True)
class HipotesisComponentes:
    """Hipótesis de la sección `componentes_cpd`. None significa «sin fuente todavía»."""

    ram_gb_por_servidor: float | None = None
    precio_servidor_eur: float | None = None
    precio_ram_eur_gb: float | None = None
    precio_almacenamiento_eur_tb: float | None = None
    precio_rack_eur: float | None = None

    def __post_init__(self):
        for clave in CLAVES:
            object.__setattr__(self, clave, _no_negativo(getattr(self, clave), clave))

    def faltan(self):
        """Nombres de las hipótesis que siguen a null."""
        return [clave for clave in CLAVES if getattr(self, clave) is None]


def cargar_componentes(ruta=RUTA_CONFIG):
    """Lee la sección `componentes_cpd` de config.yaml y devuelve unas HipotesisComponentes validadas."""
    with Path(ruta).open(encoding="utf-8") as archivo:
        configuracion = yaml.safe_load(archivo)
    if not isinstance(configuracion, dict):
        raise TypeError("La configuración debe ser un diccionario.")
    if "componentes_cpd" not in configuracion:
        raise ValueError("Falta la sección «componentes_cpd» en la configuración.")
    if not isinstance(configuracion["componentes_cpd"], dict):
        raise TypeError("La sección «componentes_cpd» debe ser un diccionario.")
    return HipotesisComponentes(**configuracion["componentes_cpd"])


@dataclass(frozen=True)
class Desglose:
    """Resultado: la tabla por componente y los totales frente a la inversión inicial."""

    tabla: pd.DataFrame
    inversion_eur: float
    total_eur: float                    # suma SOLO de los componentes con precio
    resto_eur: float                    # inversión − total: obra civil, energía, refrigeración, red, etc.
    pendientes: list = field(default_factory=list)
    avisos: list = field(default_factory=list)


def desglosar(cpd: CPD, hipotesis: HipotesisComponentes, potencia_referencia_mw=None) -> Desglose:
    """Cantidades, precios y costes de los componentes de `cpd`.

    Si se da `potencia_referencia_mw`, servidores, racks y almacenamiento se escalan por
    cpd.potencia_ti_mw / potencia_referencia_mw (el CPD del usuario cambia de potencia pero conserva
    las cantidades de referencia)."""
    if potencia_referencia_mw is None:
        factor = 1.0
    else:
        if potencia_referencia_mw <= 0:
            raise ValueError("potencia_referencia_mw debe ser mayor que 0.")
        factor = cpd.potencia_ti_mw / potencia_referencia_mw
    servidores = cpd.servidores * factor
    ram_gb = None if hipotesis.ram_gb_por_servidor is None else servidores * hipotesis.ram_gb_por_servidor
    filas = [
        ("Servidores (sin RAM ni almacenamiento)", servidores, "unidades", hipotesis.precio_servidor_eur),
        ("Memoria RAM", ram_gb, "GB", hipotesis.precio_ram_eur_gb),
        ("Almacenamiento", cpd.almacenamiento_pb * factor * TB_POR_PB, "TB", hipotesis.precio_almacenamiento_eur_tb),
        ("Racks (con PDU)", cpd.racks * factor, "unidades", hipotesis.precio_rack_eur),
    ]
    tabla = pd.DataFrame(filas, columns=["componente", "cantidad", "unidad", "precio_unitario_eur"])
    # Pendiente = falta el precio o, en la RAM, también los GB por servidor (cantidad None).
    tabla["coste_eur"] = tabla["cantidad"] * tabla["precio_unitario_eur"]
    inversion = cpd.inversion_inicial_eur
    tabla["pct_inversion"] = tabla["coste_eur"] / inversion * 100
    tabla = tabla[COLUMNAS].astype({"cantidad": float, "precio_unitario_eur": float})

    pendientes = tabla.loc[tabla["coste_eur"].isna(), "componente"].tolist()
    total = float(tabla["coste_eur"].sum())      # los NaN no suman: el total solo cuenta lo que tiene precio
    avisos = []
    if pendientes:
        avisos.append("Total parcial: faltan el precio o la cantidad de " + ", ".join(pendientes) + ".")
    if total > inversion:
        avisos.append("Los componentes con precio suman más que la inversión inicial: revisa las hipótesis "
                      "de componentes_cpd o sube inversion_inicial_meur.")
    return Desglose(tabla, inversion, total, inversion - total, pendientes, avisos)


def con_inversion_efectiva(cpd: CPD, hipotesis: HipotesisComponentes, potencia_referencia_mw=None):
    """(cpd, aviso): el mismo CPD con la inversión inicial = max(inversión declarada, componentes con precio).

    Es la inversión que deben usar el VAN, la TIR, el payback y el mantenimiento: si los equipos con precio
    cuestan más que la inversión declarada, esta se queda corta y se sube a su coste (no se suman los dos:
    los equipos ya estaban dentro de la inversión). Si no pasa, devuelve el mismo CPD y aviso None.
    Los componentes sin precio no cuentan: no se inventa su coste."""
    total = desglosar(cpd, hipotesis, potencia_referencia_mw).total_eur
    if total <= cpd.inversion_inicial_eur:
        return cpd, None
    aviso = (f"La inversión se sube de {cpd.inversion_inicial_eur / EUR_POR_MEUR:,.0f} a {total / EUR_POR_MEUR:,.0f} M€ "
             "porque los componentes con precio (componentes_cpd) cuestan más que la inversión declarada.")
    return replace(cpd, inversion_inicial_eur=total), aviso


def mostrar(cpd=None, hipotesis=None, ruta=RUTA_CONFIG):
    """Imprime el desglose del CPD de referencia (o de uno dado)."""
    cpd = cpd or cargar_cpd(ruta)
    hipotesis = hipotesis or cargar_componentes(ruta)
    resultado = desglosar(cpd, hipotesis)
    print("Desglose de componentes del CPD de referencia (sección componentes_cpd de config.yaml)")
    for fila in resultado.tabla.itertuples():
        precio = "pendiente" if pd.isna(fila.precio_unitario_eur) else f"{fila.precio_unitario_eur:,.2f} €"
        coste = "pendiente" if pd.isna(fila.coste_eur) else f"{fila.coste_eur / EUR_POR_MEUR:,.2f} M€ ({fila.pct_inversion:.1f} %)"
        cantidad = "pendiente" if pd.isna(fila.cantidad) else f"{fila.cantidad:,.0f} {fila.unidad}"
        print(f"  {fila.componente:<42} {cantidad:<20} × {precio:<14} = {coste}")
    if resultado.total_eur > 0:
        print(f"  Con precio: {resultado.total_eur / EUR_POR_MEUR:,.2f} M€ de {resultado.inversion_eur / EUR_POR_MEUR:,.0f} M€ "
              "de inversión" + (f"; resto no desglosado (obra civil, energía, refrigeración, red…): "
                                f"{resultado.resto_eur / EUR_POR_MEUR:,.2f} M€" if resultado.resto_eur >= 0 else ""))
    for aviso in resultado.avisos:
        print("  Aviso:", aviso)


if __name__ == "__main__":
    mostrar()
