# P12 (versión de Pol) · Verificación de los consumos de energía y agua (#61)

| | |
|---|---|
| Issue | #61 · Calculate CPD energy, water and local impact |
| Fecha | 2026-12-02 |
| Código | `src/simulador_pol.py`, rama local `modelos-pol` sobre `main` 0b0fd86, **sin commit** |
| Datos | `tabla_integrada` (Gold) y Silver, con el clima rellenado desde la estación más cercana |
| Entorno | Windows 11 · Python 3.12.10 · scipy 1.18.1 |

```powershell
pytest tests/test_simulador_pol.py
```

| Caso que pide la #61 | Esperado | Observado | Resultado |
|---|---|---|---|
| 1 MW de TI a plena carga durante 8.760 h | 8.760 MWh antes del PUE | 8.760 MWh; con PUE 1,5, 13.140 MWh | Cumple |
| WUE 0 | Agua 0 | 0 m³ | Cumple |
| Utilización no válida o consumos incoherentes | Error claro | `ValueError` con utilización 0, −0,1, 1,2 o vacía, potencia 0 y PUE menor que 1 | Cumple |
| Demanda territorial desconocida o 0 | Sin porcentaje engañoso | Peso vacío (NaN) en los dos casos | Cumple |
| Las estimaciones regionales quedan identificadas | Marcadas | `demanda_local_estimada = True` en todos | Cumple |
| Unidades | MWh, m³ y t de CO₂ | 8.760 MWh × 1,2 l/kWh = 10.512 m³ | Cumple |

## Con los datos reales (450 M€ → 30 MW, evaporativa, utilización 0,7)

- **PUE:** de 1,333 a 1,407 según el clima.
- **Energía total:** de 245,2 a 258,8 GWh al año.
- **Agua:** de 198.235 a 296.249 m³ al año.
- **Empleo:** 120 personas.
- **Emisiones:** unas 27.970 t de CO₂ al año (mediana).
- **Peso sobre la demanda local:** mediana de 8.242 %, unas 80 veces la de todo el municipio. Sin dato
  en 2 municipios, que salen vacíos.
