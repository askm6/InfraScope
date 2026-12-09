# P09 (versión de Pol) · Verificación del objetivo y el reparto del clasificador (#58)

| | |
|---|---|
| Issue | #58 · Define the ML target and validation strategy |
| Fecha | 2026-12-02 |
| Código | `src/modelos_pol.py`, rama local `modelos-pol` sobre `main` 0b0fd86, **sin commit** |
| Datos | `cpd_existentes` (Silver, 88 CPD), contornos del IGN (`data/gold/cuadro_mandos/municipios_geometria.parquet`) y `tabla_integrada` (huella `8cdd3dca1261`) |
| Entorno | Windows 11 · Python 3.12.10 · scikit-learn 1.9.1 |

```powershell
pytest tests/test_modelos_pol.py
```

| Caso que pide la #58 | Esperado | Observado | Resultado |
|---|---|---|---|
| Varios CPD en un municipio dan una sola etiqueta de presencia | Una etiqueta | 88 CPD dan 51 municipios con etiqueta 1 (Madrid tiene varios) | Cumple |
| Entrenamiento y evaluación sin municipios en común | Sin solapes | Las tres partes no comparten ningún código INE | Cumple |
| Una parte con una sola clase da un diagnóstico claro | Error claro | «Solo hay 2 positivos: hacen falta al menos 5…» y error si una parte se queda con una clase | Cumple |
| Las variables derivadas de los CPD no entran | Excluidas | `n_cpd_*`, `dist_cpd_km`, `redes_*`, `cpd_mas_cercano`, `n_hiperescala_*` y coordenadas, fuera | Cumple |

## Datos de los CPD revisados

- **Origen:** PeeringDB y OSM, unidos y sin duplicados (`n_registros` dice cuántos registros juntaba cada
  uno).
- **Asignación a municipios:**
  - 85 CPD por el contorno del IGN;
  - 2 sin coordenadas, por el nombre de su ciudad (Arganda del Rey y Barcelona);
  - 1 sin ubicar («Hereña»).
- **El campo `ciudad` no basta:** en 35 CPD no coincide con el municipio donde está el edificio. Por
  ejemplo, «Cogent Madrid» está en San Sebastián de los Reyes.
- **Desequilibrio:** 51 positivos de 8.132 municipios (0,6 %).

## Reparto (60/20/20 estratificado, semilla 42)

| Parte | Municipios | Con CPD |
|---|---|---|
| Entrenamiento | 4.879 | 31 |
| Validación | 1.626 | 10 |
| Prueba | 1.627 | 10 |

**Cómo se elige (actualizado el 2026-12-03):** el entrenamiento y la validación juntos (80 %, 41 municipios
con CPD) se usan con validación cruzada en 5 partes estratificadas. La prueba (20 %, 10 con CPD) queda
para la nota final.

**Variables añadidas:** dos del área metropolitana, `poblacion_50km` y `dist_ciudad_grande_km`. Salen
solo de la población y la posición de los municipios, no de los CPD, así que no hay fuga.

**Referencia:** la proporción de positivos (PR-AUC 0,006, ROC-AUC 0,5).
**Métricas acordadas:** PR-AUC para elegir y PR-AUC, ROC-AUC, precisión, recall y F1 para informar.
