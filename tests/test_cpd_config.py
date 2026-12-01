from pathlib import Path

import pytest

from src.cpd import Refrigeracion, Tier
from src.cpd_config import cargar_cpd


def test_cargar_configuracion_y_convertir_valores(tmp_path):
    ruta = tmp_path / "config.yaml"
    ruta.write_text(
        """
cpd_referencia:
  potencia_ti_mw: 30
  pue: 1.35
  renovable_requerida_pct: 70
  tier: 3
  refrigeracion: evaporativa
  inversion_inicial_meur: 20
""",
        encoding="utf-8",
    )

    cpd = cargar_cpd(ruta)

    assert cpd.potencia_ti_mw == 30
    assert cpd.tier is Tier.TIER_III
    assert cpd.refrigeracion is Refrigeracion.EVAPORATIVA
    assert cpd.inversion_inicial_eur == 20_000_000


@pytest.mark.parametrize(
    "contenido, error, mensaje",
    [
        ("[]", TypeError, "mapping"),
        ("{}", ValueError, "cpd_referencia"),
        (
            "cpd_referencia: []",
            TypeError,
            "cpd_referencia",
        ),
        (
            "cpd_referencia:\n  tier: 5",
            ValueError,
            "tier",
        ),
        (
            "cpd_referencia:\n  refrigeracion: desconocida",
            ValueError,
            "refrigeracion",
        ),
        (
            """cpd_referencia:
            inversion_inicial_meur: 20
            inversion_inicial_eur: 20000000
            """,
            ValueError,
            "investment",
        ),
    ],
)
def test_rechazar_configuracion_invalida(
    tmp_path, contenido, error, mensaje
):
    ruta = tmp_path / "config.yaml"
    ruta.write_text(contenido, encoding="utf-8")

    with pytest.raises(error, match=mensaje):
        cargar_cpd(ruta)


def test_cargar_configuracion_del_repositorio():
    raiz = Path(__file__).resolve().parents[1]
    ruta = raiz / "config" / "config.yaml"

    cpd = cargar_cpd(ruta)

    assert isinstance(cpd.tier, Tier)
    assert isinstance(cpd.refrigeracion, Refrigeracion)
    assert cpd.inversion_inicial_eur > 0
