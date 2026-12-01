from pathlib import Path

import yaml

from src.cpd import CPD, Refrigeracion, Tier


def cargar_cpd(ruta: str | Path) -> CPD:
    """Carga y valida el escenario de la sección cpd_referencia."""

    with Path(ruta).open(encoding="utf-8") as archivo:
        configuracion = yaml.safe_load(archivo)

    if not isinstance(configuracion, dict):
        raise TypeError("Configuration must be a mapping.")

    if "cpd_referencia" not in configuracion:
        raise ValueError("Missing cpd_referencia section.")

    seccion = configuracion["cpd_referencia"]

    if not isinstance(seccion, dict):
        raise TypeError("cpd_referencia must be a mapping.")

    parametros = seccion.copy()

    if "tier" in parametros:
        valor = parametros["tier"]

        if isinstance(valor, bool) or not isinstance(valor, int):
            raise TypeError("tier must be an integer in the configuration.")

        try:
            parametros["tier"] = Tier(valor)
        except ValueError as error:
            raise ValueError("tier must be between 1 and 4.") from error

    if "refrigeracion" in parametros:
        valor = parametros["refrigeracion"]

        if not isinstance(valor, str):
            raise TypeError("refrigeracion must be text in the configuration.")

        try:
            parametros["refrigeracion"] = Refrigeracion(valor)
        except ValueError as error:
            raise ValueError("Unsupported refrigeracion value.") from error

    if "inversion_inicial_meur" in parametros:
        if "inversion_inicial_eur" in parametros:
            raise ValueError("Specify investment in either EUR or MEUR.")

        millones = parametros.pop("inversion_inicial_meur")

        if isinstance(millones, bool) or not isinstance(
            millones, (int, float)
        ):
            raise TypeError("inversion_inicial_meur must be a number.")

        parametros["inversion_inicial_eur"] = millones * 1_000_000

    return CPD(**parametros)
