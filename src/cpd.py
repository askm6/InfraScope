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
