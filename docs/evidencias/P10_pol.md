# P10 (versión de Pol) · Verificación del entrenamiento del clasificador (#59)

| | |
|---|---|
| Issue | #59 · Train and evaluate the territorial ML model |
| Fecha | 2026-12-03 |
| Código | `src/modelos_pol.py`, rama local `modelos-pol` sobre `main` 0b0fd86, **sin commit** |
| Salida | `data/modelos/clasificador_pol.joblib` (`e3ee42bbc6a5`), `clasificador_pol.json` y `data/gold/probabilidad_cpd_pol.parquet` (`f5912639af5b`), sha256, 12 primeros caracteres |
| Entorno | Windows 11 · Python 3.12.10 · scikit-learn 1.9.1 · semilla 42 |

```powershell
python -m src.modelos_pol
pytest tests/test_modelos_pol.py
```

| Caso que pide la #59 | Esperado | Observado | Resultado |
|---|---|---|---|
| Repetir con la misma configuración da lo mismo | Igual | Tabla de métricas idéntica en dos ejecuciones | Cumple |
| Faltan variables o el esquema no es compatible | Error claro | «Faltan variables en los datos: renta_persona.» | Cumple |
| Cero positivos previstos o una sola clase | Se trata explícitamente | Precisión y recall 0 con el aviso «no da ningún positivo»; con una sola clase, PR-AUC y ROC-AUC vacíos con aviso | Cumple |
| El preprocesado nunca aprende de la evaluación | Solo de lo que se entrena | Las medianas del imputador son las del entrenamiento; en la validación cruzada, cada parte se predice con un modelo que no la ha visto | Cumple |
| Una referencia sencilla para comparar | Sí | La proporción de positivos (PR-AUC 0,006) | Cumple |
| Random Forest y un segundo estimador justificado | Sí | Random Forest, regresión logística y gradient boosting, cada uno con dos ajustes | Cumple |

## Resultados (validación cruzada en 5 partes en el 80 % y prueba en el 20 %)

| Candidato | Umbral | PR-AUC validación | CPD entre sus 10 primeros (validación) | CPD entre sus 50 primeros (validación, de 41) | PR-AUC prueba | ROC-AUC prueba | Precisión prueba | Recall prueba | F1 prueba | CPD entre sus 10 primeros (prueba, de 10) |
|---|---|---|---|---|---|---|---|---|---|---|
| referencia | — | 0,006 | 0 | 0 | 0,006 | 0,500 | 0,006 | 1,0 | 0,012 | 0 |
| regresion_logistica | — | 0,351 | 6 | 19 | 0,156 | 0,954 | 0,250 | 0,2 | 0,222 | 2 |
| **regresion_logistica_suave** (elegido) | — | **0,411** | **8** | **22** | 0,165 | 0,957 | 0,143 | 0,1 | 0,118 | 3 |
| random_forest | — | 0,344 | 5 | 21 | 0,152 | 0,915 | 0,167 | 0,2 | 0,182 | 1 |
| random_forest_hojas_5 | — | 0,338 | 6 | 18 | 0,135 | 0,911 | 0,231 | 0,3 | 0,261 | 1 |
| gradient_boosting | — | 0,287 | 5 | 18 | 0,174 | 0,975 | 0,250 | 0,3 | 0,273 | 2 |
| gradient_boosting_lento | — | 0,359 | 6 | 19 | 0,181 | 0,973 | 0,222 | 0,2 | 0,211 | 3 |

(Los umbrales de cada candidato están en `clasificador_pol.json`.)

## Comparación con la primera versión (una sola validación, sin el área metropolitana)

| Medida | Primera versión (Random Forest) | Ahora (regresión logística suavizada) |
|---|---|---|
| Positivos con los que se elige | 10 | 41 (5 partes) |
| ROC-AUC en la prueba | 0,920 | **0,957** |
| PR-AUC en la prueba | 0,162 | 0,165 |
| Probabilidad de los municipios con CPD (mediana) | 0,707 (inflada) | 0,285 (corregida a la proporción real) |

## Efecto de las variables del área metropolitana (PR-AUC de validación cruzada)

| Candidato | Sin ellas | Con ellas |
|---|---|---|
| regresion_logistica_suave | 0,394 | 0,411 |
| gradient_boosting_lento | 0,309 | 0,359 |
| random_forest | 0,339 | 0,344 |
| regresion_logistica | 0,355 | 0,351 |
| gradient_boosting | 0,288 | 0,287 |

- **Importancia** (permutación en validación, PR-AUC): población 0,34, densidad 0,23, índice de riesgo
  0,23, superficie 0,14, accesibilidad aérea 0,12 y crecimiento de la población 0,11.
- **Probabilidad (corregida):** 46 municipios pasan del 50 %. La mediana es de 0,285 en los que tienen
  CPD y de 0,000 en los demás.
- **Los que más se parecen sin tener CPD registrado:** Zaragoza (0,98), Vitoria-Gasteiz (0,98), Bilbao
  (0,97), Alicante (0,94), Cartagena (0,93), Girona (0,89), Torrejón de Ardoz (0,85) y Marbella (0,81).
- **Aviso:** la prueba ya se había mirado en la primera versión. La elección se ha hecho solo con la
  validación cruzada.
