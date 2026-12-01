import pytest

from src.cpd import CPD, Refrigeracion, Tier


def test_crear_cpd_valido():
    cpd = CPD(
        potencia_ti_mw=30,
        pue=1.35,
        renovable_requerida_pct=70,
    )

    assert cpd.potencia_ti_mw == 30
    assert cpd.pue == 1.35
    assert cpd.renovable_requerida_pct == 70


def test_rechazar_potencia_cero():
    with pytest.raises(ValueError, match="potencia_ti_mw"):
        CPD(
            potencia_ti_mw=0,
            pue=1.35,
            renovable_requerida_pct=70,
        )


@pytest.mark.parametrize(
    "potencia, pue, renovables, campo",
    [
        (-1, 1.35, 70, "potencia_ti_mw"),
        (30, 0.9, 70, "pue"),
        (30, 1.35, -1, "renovable_requerida_pct"),
        (30, 1.35, 101, "renovable_requerida_pct"),
    ],
)
def test_rechazar_parametros_fuera_de_rango(
    potencia, pue, renovables, campo
):
    with pytest.raises(ValueError, match=campo):
        CPD(
            potencia_ti_mw=potencia,
            pue=pue,
            renovable_requerida_pct=renovables,
        )


@pytest.mark.parametrize("renovables", [0, 100])
def test_aceptar_limites_validos(renovables):
    cpd = CPD(
        potencia_ti_mw=30,
        pue=1,
        renovable_requerida_pct=renovables,
    )

    assert cpd.pue == 1
    assert cpd.renovable_requerida_pct == renovables


@pytest.mark.parametrize(
    "campo",
    ["potencia_ti_mw", "pue", "renovable_requerida_pct"],
)
@pytest.mark.parametrize(
    "valor, error",
    [
        ("30", TypeError),
        (True, TypeError),
        (None, TypeError),
        (float("nan"), ValueError),
        (float("inf"), ValueError),
        (float("-inf"), ValueError),
    ],
)
def test_rechazar_valores_no_numericos_o_no_finitos(
    campo, valor, error
):
    parametros = {
        "potencia_ti_mw": 30,
        "pue": 1.35,
        "renovable_requerida_pct": 70,
    }
    parametros[campo] = valor

    with pytest.raises(error, match=campo):
        CPD(**parametros)


@pytest.mark.parametrize(
    "tier",
    [
        Tier.TIER_I,
        Tier.TIER_II,
        Tier.TIER_III,
        Tier.TIER_IV,
    ],
)
def test_aceptar_tier_valido(tier):
    cpd = CPD(
        potencia_ti_mw=30,
        pue=1.35,
        renovable_requerida_pct=70,
        tier=tier,
    )

    assert cpd.tier is tier


@pytest.mark.parametrize("tier", [0, 3, 5, "III", True])
def test_rechazar_tier_sin_convertir_o_invalido(tier):
    with pytest.raises(TypeError, match="tier"):
        CPD(
            potencia_ti_mw=30,
            pue=1.35,
            renovable_requerida_pct=70,
            tier=tier,
        )


@pytest.mark.parametrize(
    "refrigeracion",
    [
        Refrigeracion.AIRE,
        Refrigeracion.EVAPORATIVA,
        Refrigeracion.ADIABATICA,
        Refrigeracion.INMERSION,
    ],
)
def test_aceptar_refrigeracion_valida(refrigeracion):
    cpd = CPD(
        potencia_ti_mw=30,
        pue=1.35,
        renovable_requerida_pct=70,
        refrigeracion=refrigeracion,
    )

    assert cpd.refrigeracion is refrigeracion


@pytest.mark.parametrize(
    "refrigeracion",
    ["aire", "desconocida", None, True, 1],
)
def test_rechazar_refrigeracion_sin_convertir_o_invalida(
    refrigeracion,
):
    with pytest.raises(TypeError, match="refrigeracion"):
        CPD(
            potencia_ti_mw=30,
            pue=1.35,
            renovable_requerida_pct=70,
            refrigeracion=refrigeracion,
        )
