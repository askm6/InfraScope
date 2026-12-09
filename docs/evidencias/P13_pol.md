# P13 (versión de Pol) · Verificación de la rentabilidad (#62)

| | |
|---|---|
| Issue | #62 · Evaluate scenario costs and investment returns |
| Fecha | 2026-12-02 |
| Código | `src/simulador_pol.py`, rama local `modelos-pol` sobre `main` 0b0fd86, **sin commit** |
| Datos | `tabla_integrada` (Gold) y Silver; precio de la luz de `data/gold/previsiones_pol.parquet` (`d099e06307fa`, validación año a año) |
| Entorno | Windows 11 · Python 3.12.10 · scipy 1.18.1 |

```powershell
pytest tests/test_simulador_pol.py
```

| Caso que pide la #62 | Esperado | Observado | Resultado |
|---|---|---|---|
| Inversión de 100 y 60 de entrada dos años | ROI sin descontar del 20 % | 20 % | Cumple |
| Un VAN conocido | −100 + 60/1,1 + 60/1,1² = 4,13 | 4,13 | Cumple |
| Horizonte, precios o tasa no válidos | Error claro | `ValueError` con 0 años, menos precios que años, un precio vacío, tasa −1, vacía o 5 | Cumple |
| Flujos que nunca recuperan la inversión | «No se recupera» explícito | Años para recuperar vacíos y aviso «La inversión no se recupera en 2 años» | Cumple |
| TIR indefinida o ambigua | Se dice claramente | Sin cambio de signo: «TIR indefinida»; con dos cambios: «TIR ambigua» | Cumple |
| Escenarios comparables con una métrica y un horizonte | VAN al 8 % real y años del usuario | `rentabilidad_municipios` para los 8.132 municipios | Cumple |

Además:
- la TIR de [−100, 60, 60] hace el VAN 0;
- [−100, 60, 60] se recupera en 1,67 años;
- más calor o agua más cara dan menos VAN;
- un presupuesto de 5 M€ (0,33 MW) avisa de que no cuadra con un CPD.

## Con los datos reales (450 M€, 20 años, evaporativa)

| Precio de la luz | VAN mediano | Mejor | Peor | TIR mediana | Con VAN > 0 |
|---|---|---|---|---|---|
| Media de 2025 (65,3 €/MWh) | 12,6 M€ | 32,8 (Cárdenas) | −14,3 (Bunyola) | 8,3 % | 7.254 |
| Media de 2016 a 2025 (72,8 €/MWh) | −7,7 M€ | 13,0 | −35,1 | 7,8 % | 1.483 |
| Previsión año a año (161 €/MWh en 2027 y 79 desde 2028) | −34,2 M€ | −12,8 (Cárdenas) | −62,4 | 7,1 % | 0 (todos se recuperan en unos 10 años) |

**Sensibilidad en Madrid** (media de 2025), VAN en M€ según el factor que multiplica cada variable:

| Variable | ×0,7 | ×0,85 | ×1 | ×1,15 | ×1,3 |
|---|---|---|---|---|---|
| Precio de la luz | 65,7 | 39,2 | 12,7 | −13,7 | −40,2 |
| Ocupación | −170,2 | −78,7 | 12,7 | 104,2 | 129,3 |

**Refrigeración en Madrid** (media de 2025):

| Refrigeración | VAN | TIR |
|---|---|---|
| Aire | −10,3 M€ | 7,7 % |
| Evaporativa | 12,8 M€ | 8,4 % |
| Adiabática | 31,4 M€ | 8,9 % |
| Inmersión | 59,9 M€ | 9,6 % |
