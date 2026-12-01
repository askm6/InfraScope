# Component interfaces

## CPD scenario

`src/cpd.py` defines the `CPD` dataclass and the `Tier`
and `Refrigeracion` enums.

The model receives validated Python values. Configuration files
are loaded through `cargar_cpd` in `src/cpd_config.py`.

### Required constructor arguments

- `potencia_ti_mw`: positive finite number.
- `pue`: finite number greater than or equal to 1.
- `renovable_requerida_pct`: finite number between 0 and 100.

Other fields currently have defaults defined in the dataclass.
Defaults are scenario assumptions and require team review.

### Options

- Tier: `Tier.TIER_I`, `Tier.TIER_II`,
  `Tier.TIER_III` or `Tier.TIER_IV`.
- Cooling: `Refrigeracion.AIRE`, `Refrigeracion.EVAPORATIVA`,
  `Refrigeracion.ADIABATICA` or `Refrigeracion.INMERSION`.

### Optional values

These fields accept `None` when unspecified:

- `consumo_anual_previsto_mwh`
- `potencia_maxima_mw`
- `agua_refrigeracion_l_dia`
- `coste_operativo_previsto_eur_anio`

`None` means unknown or unspecified. Zero remains an explicit value
and is accepted only where the field's validation permits it.

### Validation

- Boolean values are rejected for numeric fields.
- Numeric values must be finite.
- Counts must be integers.
- Each field must satisfy its implemented range.
- Average traffic must not exceed peak traffic.
- Invalid types raise `TypeError`.
- Invalid values raise `ValueError`.
- Validation errors identify the affected field.

### Configuration loading

`cargar_cpd(path)` reads the `cpd_referencia` YAML section
and returns a validated `CPD`.

The loader converts:

- Tier integers into `Tier` members.
- Cooling strings into `Refrigeracion` members.
- `inversion_inicial_meur` into `inversion_inicial_eur`.

Investment must be specified in either EUR or MEUR.

### Pending integration decisions

Document how expected consumption and costs will be compared
with simulator calculations before connecting those calculations.

The effect of Tier and cooling on infrastructure, consumption
and costs must use documented assumptions.

## Review

Draft for team review. Other component interfaces will be added
as their contracts are agreed.