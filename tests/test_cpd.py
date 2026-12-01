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
    [
        "potencia_ti_mw",
        "pue",
        "renovable_requerida_pct",
        "superficie_m2",
        "almacenamiento_pb",
        "capacidad_tflops",
        "fv_propia_mw",
        "eolica_propia_mw",
    ],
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


@pytest.mark.parametrize(
    "campo",
    ["salas_tecnicas", "racks", "servidores"],
)
@pytest.mark.parametrize(
    "valor, error",
    [
        (2.5, TypeError),
        ("2", TypeError),
        (True, TypeError),
        (0, ValueError),
        (-1, ValueError),
    ],
)
def test_rechazar_cantidades_invalidas(campo, valor, error):
    parametros = {
        "potencia_ti_mw": 30,
        "pue": 1.35,
        "renovable_requerida_pct": 70,
    }
    parametros[campo] = valor

    with pytest.raises(error, match=campo):
        CPD(**parametros)


@pytest.mark.parametrize(
    "salas, racks, servidores",
    [
        (1, 1, 1),
        (8, 2000, 40000),
        (2, 20, 100),
    ],
)
def test_aceptar_cantidades_validas(salas, racks, servidores):
    cpd = CPD(
        potencia_ti_mw=30,
        pue=1.35,
        renovable_requerida_pct=70,
        salas_tecnicas=salas,
        racks=racks,
        servidores=servidores,
    )

    assert cpd.salas_tecnicas == salas
    assert cpd.racks == racks
    assert cpd.servidores == servidores


@pytest.mark.parametrize(
    "campo, valor",
    [
        ("superficie_m2", 0),
        ("superficie_m2", -1),
        ("almacenamiento_pb", -1),
        ("capacidad_tflops", -1),
    ],
)
def test_rechazar_dimensiones_fuera_de_rango(campo, valor):
    parametros = {
        "potencia_ti_mw": 30,
        "pue": 1.35,
        "renovable_requerida_pct": 70,
    }
    parametros[campo] = valor

    with pytest.raises(ValueError, match=campo):
        CPD(**parametros)


@pytest.mark.parametrize(
    "superficie, almacenamiento, proceso",
    [
        (1, 0, 0),
        (20000, 200, 500000),
    ],
)
def test_aceptar_dimensiones_validas(
    superficie, almacenamiento, proceso
):
    cpd = CPD(
        potencia_ti_mw=30,
        pue=1.35,
        renovable_requerida_pct=70,
        superficie_m2=superficie,
        almacenamiento_pb=almacenamiento,
        capacidad_tflops=proceso,
    )

    assert cpd.superficie_m2 == superficie
    assert cpd.almacenamiento_pb == almacenamiento
    assert cpd.capacidad_tflops == proceso


@pytest.mark.parametrize(
    "campo",
    ["fv_propia_mw", "eolica_propia_mw"],
)
def test_rechazar_generacion_propia_negativa(campo):
    parametros = {
        "potencia_ti_mw": 30,
        "pue": 1.35,
        "renovable_requerida_pct": 70,
    }
    parametros[campo] = -1

    with pytest.raises(ValueError, match=campo):
        CPD(**parametros)


@pytest.mark.parametrize(
    "fotovoltaica, eolica",
    [(0, 0), (5, 0), (0, 2.5)],
)
def test_aceptar_generacion_propia_valida(fotovoltaica, eolica):
    cpd = CPD(
        potencia_ti_mw=30,
        pue=1.35,
        renovable_requerida_pct=70,
        fv_propia_mw=fotovoltaica,
        eolica_propia_mw=eolica,
    )

    assert cpd.fv_propia_mw == fotovoltaica
    assert cpd.eolica_propia_mw == eolica


@pytest.mark.parametrize(
    "campo, valor, error",
    [
        ("consumo_anual_previsto_mwh", -1, ValueError),
        ("potencia_maxima_mw", 0, ValueError),
        ("agua_refrigeracion_l_dia", -1, ValueError),
        ("wue_l_kwh", -1, ValueError),
        ("trafico_medio_gbps", -1, ValueError),
        ("trafico_pico_gbps", 0, ValueError),
        ("operadores_requeridos", 0, ValueError),
        ("latencia_max_ms", 0, ValueError),
        ("inversion_inicial_eur", 0, ValueError),
        ("coste_operativo_previsto_eur_anio", -1, ValueError),
        ("vida_util_anios", 0, ValueError),
        ("personal", -1, ValueError),
        ("operadores_requeridos", 1.5, TypeError),
        ("personal", True, TypeError),
        ("inversion_inicial_eur", "450", TypeError),
        ("wue_l_kwh", float("nan"), ValueError),
        ("latencia_max_ms", float("inf"), ValueError),
        ("wue_l_kwh", None, TypeError),
    ],
)
def test_rechazar_entradas_adicionales_invalidas(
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
    "campo",
    [
        "consumo_anual_previsto_mwh",
        "potencia_maxima_mw",
        "agua_refrigeracion_l_dia",
        "coste_operativo_previsto_eur_anio",
    ],
)
def test_aceptar_entrada_opcional_sin_especificar(campo):
    parametros = {
        "potencia_ti_mw": 30,
        "pue": 1.35,
        "renovable_requerida_pct": 70,
    }
    parametros[campo] = None

    cpd = CPD(**parametros)

    assert getattr(cpd, campo) is None


def test_aceptar_ceros_y_traficos_iguales():
    cpd = CPD(
        potencia_ti_mw=30,
        pue=1.35,
        renovable_requerida_pct=70,
        wue_l_kwh=0,
        personal=0,
        trafico_medio_gbps=100,
        trafico_pico_gbps=100,
    )

    assert cpd.wue_l_kwh == 0
    assert cpd.personal == 0
    assert cpd.trafico_medio_gbps == cpd.trafico_pico_gbps


def test_rechazar_trafico_medio_superior_al_pico():
    with pytest.raises(ValueError, match="trafico_medio_gbps"):
        CPD(
            potencia_ti_mw=30,
            pue=1.35,
            renovable_requerida_pct=70,
            trafico_medio_gbps=200,
            trafico_pico_gbps=100,
        )
