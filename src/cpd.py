from dataclasses import dataclass
from enum import Enum
from math import isfinite


class Tier(Enum):
    TIER_I = 1
    TIER_II = 2
    TIER_III = 3
    TIER_IV = 4


class Refrigeracion(Enum):
    AIRE = "aire"
    EVAPORATIVA = "evaporativa"
    ADIABATICA = "adiabatica"
    INMERSION = "inmersion"


@dataclass
class CPD:
    """Parámetros iniciales de un escenario de CPD."""

    potencia_ti_mw: float
    pue: float
    renovable_requerida_pct: float

    tier: Tier = Tier.TIER_III
    refrigeracion: Refrigeracion = Refrigeracion.EVAPORATIVA

    salas_tecnicas: int = 8
    racks: int = 2000
    servidores: int = 40000

    superficie_m2: float = 20000
    almacenamiento_pb: float = 200
    capacidad_tflops: float = 500000

    fv_propia_mw: float = 5
    eolica_propia_mw: float = 0

    consumo_anual_previsto_mwh: float | None = None
    potencia_maxima_mw: float | None = None

    agua_refrigeracion_l_dia: float | None = None
    wue_l_kwh: float = 1.2

    trafico_medio_gbps: float = 400
    trafico_pico_gbps: float = 1200
    operadores_requeridos: int = 3
    latencia_max_ms: float = 10

    inversion_inicial_eur: float = 450_000_000
    coste_operativo_previsto_eur_anio: float | None = None
    vida_util_anios: int = 20
    personal: int = 120

    def __post_init__(self):
        """Comprueba los rangos de los parámetros numéricos."""

        if not isinstance(self.tier, Tier):
            raise TypeError("tier must be a Tier.")

        if not isinstance(self.refrigeracion, Refrigeracion):
            raise TypeError(
                "refrigeracion must be a Refrigeracion."
            )

        parametros = {
            "potencia_ti_mw": self.potencia_ti_mw,
            "pue": self.pue,
            "renovable_requerida_pct": self.renovable_requerida_pct,
            "superficie_m2": self.superficie_m2,
            "almacenamiento_pb": self.almacenamiento_pb,
            "capacidad_tflops": self.capacidad_tflops,
            "fv_propia_mw": self.fv_propia_mw,
            "eolica_propia_mw": self.eolica_propia_mw,
        }

        for campo, valor in parametros.items():
            if isinstance(valor, bool) or not isinstance(
                valor, (int, float)
            ):
                raise TypeError(f"{campo} must be a number.")

            if not isfinite(valor):
                raise ValueError(f"{campo} must be finite.")

        if self.potencia_ti_mw <= 0:
            raise ValueError("potencia_ti_mw must be greater than 0.")

        if self.pue < 1:
            raise ValueError("pue must be at least 1.")

        if not 0 <= self.renovable_requerida_pct <= 100:
            raise ValueError(
                "renovable_requerida_pct must be between 0 and 100."
            )
        cantidades = {
            "salas_tecnicas": self.salas_tecnicas,
            "racks": self.racks,
            "servidores": self.servidores,
        }

        for campo, valor in cantidades.items():
            if isinstance(valor, bool) or not isinstance(valor, int):
                raise TypeError(f"{campo} must be an integer.")

            if valor <= 0:
                raise ValueError(f"{campo} must be greater than 0.")

        if self.superficie_m2 <= 0:
            raise ValueError("superficie_m2 must be greater than 0.")

        valores_no_negativos = {
            "almacenamiento_pb": self.almacenamiento_pb,
            "capacidad_tflops": self.capacidad_tflops,
            "fv_propia_mw": self.fv_propia_mw,
            "eolica_propia_mw": self.eolica_propia_mw,
        }

        for campo, valor in valores_no_negativos.items():
            if valor < 0:
                raise ValueError(f"{campo} must be non-negative.")

        numeros_adicionales = {
            "wue_l_kwh": self.wue_l_kwh,
            "trafico_medio_gbps": self.trafico_medio_gbps,
            "trafico_pico_gbps": self.trafico_pico_gbps,
            "latencia_max_ms": self.latencia_max_ms,
            "inversion_inicial_eur": self.inversion_inicial_eur,
        }

        numeros_opcionales = {
            "consumo_anual_previsto_mwh": self.consumo_anual_previsto_mwh,
            "potencia_maxima_mw": self.potencia_maxima_mw,
            "agua_refrigeracion_l_dia": self.agua_refrigeracion_l_dia,
            "coste_operativo_previsto_eur_anio":
                self.coste_operativo_previsto_eur_anio,
        }

        for campo, valor in numeros_opcionales.items():
            if valor is not None:
                numeros_adicionales[campo] = valor

        for campo, valor in numeros_adicionales.items():
            if isinstance(valor, bool) or not isinstance(
                valor, (int, float)
            ):
                raise TypeError(f"{campo} must be a number.")

            if not isfinite(valor):
                raise ValueError(f"{campo} must be finite.")

            if valor < 0:
                raise ValueError(f"{campo} must be non-negative.")

        positivos = {
            "trafico_pico_gbps": self.trafico_pico_gbps,
            "latencia_max_ms": self.latencia_max_ms,
            "inversion_inicial_eur": self.inversion_inicial_eur,
        }

        if self.potencia_maxima_mw is not None:
            positivos["potencia_maxima_mw"] = self.potencia_maxima_mw

        for campo, valor in positivos.items():
            if valor == 0:
                raise ValueError(f"{campo} must be greater than 0.")

        enteros_adicionales = {
            "operadores_requeridos": self.operadores_requeridos,
            "vida_util_anios": self.vida_util_anios,
            "personal": self.personal,
        }

        for campo, valor in enteros_adicionales.items():
            if isinstance(valor, bool) or not isinstance(valor, int):
                raise TypeError(f"{campo} must be an integer.")

            if valor < 0:
                raise ValueError(f"{campo} must be non-negative.")

        if self.operadores_requeridos == 0:
            raise ValueError("operadores_requeridos must be greater than 0.")

        if self.vida_util_anios == 0:
            raise ValueError("vida_util_anios must be greater than 0.")

        if self.trafico_medio_gbps > self.trafico_pico_gbps:
            raise ValueError(
                "trafico_medio_gbps must not exceed trafico_pico_gbps."
            )
