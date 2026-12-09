# Las fórmulas de cada modelo

La función matemática de cada modelo de Pol (rama `modelos-pol`), con **qué significa cada letra** y **en palabras**, con los ajustes que se usan de verdad en el código. Donde se nombra a Olalla es para señalar en qué se diferencia su versión. La explicación general está en [la guía de los modelos](guia_modelos_pol.md) y las palabras, en [el glosario](glosario_modelos.md).

> [!TIP]
> **Cómo leer las fórmulas.**
> - $\hat y$ (y con gorro) es lo **previsto**; $y$ es lo **real**.
> - $\sum$ es «sumar todo»; $t$ es el mes (o el año); $h$ es cuántos meses hacia delante se predice.
> - $\alpha, \beta, \gamma, \phi, \theta$ son números que el modelo **aprende** de los datos (los «parámetros»).

---

## 1. Nota de viabilidad de 1 a 10 · `src/scoring.py`

**Paso 1. Cada indicador pasa a su puesto, de 0 a 1:**

$$p_{i,k} = \frac{r_{i,k} - 1}{n_k - 1}$$

- $r_{i,k}$ es el puesto del municipio $i$ en el indicador $k$ (de menor a mayor; los empates comparten el puesto medio).
- $n_k$ es cuántos municipios tienen dato.
- Si «más es peor» (por ejemplo, el coste del agua), se da la vuelta: $p \to 1 - p$.
- Si todos valen lo mismo, $p = 0{,}5$.

**Paso 2. Cada dimensión es la media de sus indicadores con dato:**

$$D_{i,d} = \frac{1}{|K_{i,d}|} \sum_{k \in K_{i,d}} p_{i,k} \qquad (\text{sin ningún dato: } D_{i,d}=0{,}5)$$

**Paso 3. La nota:**

$$N_i = 1 + 9 \sum_{d} w_d \, D_{i,d} \qquad \text{con} \qquad w_d = \frac{w'_d}{\sum_d w'_d}$$

- $w'_d$ son los pesos del perfil (`config.yaml`); se normalizan para que sumen 1.
- Si todas las dimensiones valen 1, la nota es 10; si todas valen 0, es 1.

**Cobertura:**

$$\text{cobertura}_i = 100 \cdot \frac{\text{indicadores con dato}}{\text{indicadores totales}}$$

**Comparar perfiles (correlación de Spearman):** es la correlación de Pearson calculada sobre los puestos. Sin empates:

$$\rho = 1 - \frac{6 \sum_i d_i^2}{n (n^2 - 1)}$$

donde $d_i$ es la diferencia de puesto de cada municipio entre los dos perfiles.

---

## 2. Previsiones · `src/previsiones_pol.py`

$y_t$ es el valor del mes $t$, $T$ es el último mes conocido y $m = 12$ son los meses de un año.

### Estacional ingenuo (la referencia)

$$\hat y_{T+h} = y_{T+h-12k}, \qquad k = \left\lceil \tfrac{h}{12} \right\rceil$$

Cada mes repite el mismo mes del último año.

### Media anual

$$\hat y_{T+h} = \frac{1}{12} \sum_{j=0}^{11} y_{T-j}$$

### Holt-Winters (suavizado exponencial, tendencia amortiguada y estaciones aditivas)

**Se actualizan tres «memorias» cada mes:**

$$\begin{aligned}
\text{nivel:}\quad \ell_t &= \alpha\,(y_t - s_{t-m}) + (1-\alpha)(\ell_{t-1} + \phi\, b_{t-1}) \\
\text{tendencia:}\quad b_t &= \beta\,(\ell_t - \ell_{t-1}) + (1-\beta)\,\phi\, b_{t-1} \\
\text{estación:}\quad s_t &= \gamma\,(y_t - \ell_{t-1} - \phi\, b_{t-1}) + (1-\gamma)\, s_{t-m}
\end{aligned}$$

**Previsión:**

$$\hat y_{T+h} = \ell_T + (\phi + \phi^2 + \dots + \phi^h)\, b_T + s_{T+h-m(k+1)}, \qquad k = \left\lfloor \tfrac{h-1}{m} \right\rfloor$$

- $\alpha, \beta, \gamma \in [0,1]$ deciden cuánto pesa lo reciente.
- $\phi < 1$ **amortigua** la tendencia, que se va aplanando: es más prudente a largo plazo.
- Se aprenden minimizando $\sum (y_t - \hat y_t)^2$.
- La versión de Olalla (ETS(A,Ad,A)) usa las mismas ecuaciones, pero estima los parámetros por máxima verosimilitud.

### SARIMA(1,1,1)(0,1,1)₁₂

Con el operador «retraso» $B$, que hace $B\,y_t = y_{t-1}$ y $B^{12} y_t = y_{t-12}$:

$$(1 - \phi_1 B)\,(1 - B)\,(1 - B^{12})\, y_t = (1 + \theta_1 B)\,(1 + \Theta_1 B^{12})\, \varepsilon_t$$

- $(1-B)$ y $(1-B^{12})$ son las **diferencias**: quitan la tendencia y la estacionalidad.
- $\phi_1$ (la parte **AR**) dice cuánto se parece cada mes al anterior.
- $\theta_1$ y $\Theta_1$ (la parte **MA**) corrigen con los errores del mes anterior y del mismo mes del año anterior.
- $\varepsilon_t$ es el error aleatorio (ruido blanco).

**La versión de Olalla** elige el orden con el AIC, y gana el más bajo:

$$\text{AIC} = 2k - 2 \ln \hat L$$

- $k$ es el número de parámetros;
- $\hat L$ es la verosimilitud, lo bien que el modelo explica los datos.

### Regresión estacional

$$\hat y_t = \beta_0 + \beta_1\, t + \sum_{j=2}^{12} \gamma_j \, \mathbb{1}[\text{mes}(t) = j]$$

- Una recta (la tendencia, $\beta_1$) más un ajuste por cada mes ($\gamma_j$; el $\mathbb{1}$ vale 1 si es ese mes y 0 si no: es un *one-hot* del mes).
- Se ajusta por mínimos cuadrados: se eligen los $\beta$ y $\gamma$ que hacen mínimo $\sum (y_t - \hat y_t)^2$.

### Gradient boosting con lags (series)

$$\hat y_t = F_M(x_t), \qquad x_t = (y_{t-1},\, y_{t-2},\, y_{t-3},\, y_{t-12},\, \text{mes}_t)$$

$$F_M(x) = F_0 + \nu \sum_{m=1}^{M} h_m(x)$$

- Es una suma de $M = 300$ árboles pequeños $h_m$ (de profundidad 2).
- Cada árbol aprende el **error que dejan los anteriores** (los residuos $r = y - F_{m-1}(x)$).
- $\nu = 0{,}05$ es el ritmo de aprendizaje, y cada árbol ve un 80 % de los datos.
- Para predecir varios meses, cada previsión se usa como lag del mes siguiente (es **recursivo**).

### Theta

**Se quitan las estaciones** (descomposición clásica aditiva) y la serie que queda se prevé con:

$$\hat y_{T+h} = \underbrace{\tilde y_{T+h}}_{\text{suavizado simple}} + \frac{\theta - 1}{\theta}\, b_0 \left[ h - 1 + \frac{1}{\alpha} - \frac{(1-\alpha)^T}{\alpha} \right]$$

- $\tilde y$ es el suavizado exponencial simple.
- $b_0$ es la pendiente de una recta ajustada a la serie.
- $\theta = 2$: la mitad de la tendencia de la recta.

Al final se vuelven a sumar las estaciones.

### STL + suavizado

**Se descompone la serie** con LOESS (regresión local), de forma robusta a los valores raros:

$$y_t = T_t + S_t + R_t \qquad (\text{tendencia} + \text{estación} + \text{resto})$$

- Lo que queda sin la estación, $y_t - S_t$, se prevé con Holt (tendencia amortiguada).
- Después se suma la estación del último año: $\hat y_{T+h} = \hat a_{T+h} + S_{T+h-12}$.

### Combinación

$$\hat y^{\text{comb}}_{T+h} = \operatorname{mediana}\big\{\hat y^{\text{ingenuo}},\ \hat y^{\text{HW}},\ \hat y^{\text{SARIMA}},\ \hat y^{\text{Theta}},\ \hat y^{\text{STL}}\big\}$$

### Coste del agua (solo 5 datos)

$$\hat c(\text{año}) = \beta_0 + \beta_1 \cdot \text{año} \qquad (\text{recta por mínimos cuadrados, nunca por debajo de } 0)$$

### Métricas de las series

$$\text{MAE} = \frac{1}{n}\sum |y_t - \hat y_t| \qquad \text{RMSE} = \sqrt{\frac{1}{n}\sum (y_t - \hat y_t)^2} \qquad \text{MAPE} = \frac{100}{n}\sum \left|\frac{y_t - \hat y_t}{y_t}\right|$$

El MAPE no se calcula si algún $y_t = 0$, porque se dividiría por 0.

**Validación año a año** (se elige el candidato con el menor valor):

$$\text{MAE}_{\text{validación}} = \frac{1}{A} \sum_{a=1}^{A} \text{MAE}_a$$

donde $\text{MAE}_a$ es el error al predecir el año $a$ entrenando con todos los anteriores.

**Intervalo de predicción** (aproximado: supone que el modelo se equivocará como en la prueba; se abre más allá de lo evaluado):

$$\hat y_{T+h} \pm 1{,}96 \cdot \text{RMSE}_{\text{prueba}} \cdot \sqrt{\max\!\left(1, \tfrac{h}{H}\right)}$$

- $H$ son los meses evaluados en la prueba (unos 26).
- 1,96 es el valor de la distribución normal que deja dentro el 95 %.

---

## 3. Clasificador · `src/modelos_pol.py`

### Preparar las variables (en la regresión logística)

$$g(x) = \operatorname{signo}(x)\,\ln(1 + |x|) \qquad\qquad \tilde x_j = \frac{g(x_j) - \mu_j}{\sigma_j}$$

- Primero el logaritmo con signo, que comprime los valores enormes.
- Después el **z-score**: restar la media $\mu_j$ y dividir por la desviación típica $\sigma_j$, ambas **del entrenamiento**.
- Los huecos se rellenan antes con la mediana del entrenamiento.

### Regresión logística (el modelo elegido)

$$z = \beta_0 + \sum_{j=1}^{22} \beta_j\, \tilde x_j \qquad\qquad p(\text{CPD}) = \sigma(z) = \frac{1}{1 + e^{-z}}$$

La función **sigmoide** $\sigma$ convierte cualquier número en una probabilidad entre 0 y 1.

**Se entrena minimizando la log-loss ponderada más la regularización:**

$$\min_{\beta}\; \frac{1}{2}\lVert\beta\rVert^2 \;-\; C \sum_i w_{y_i}\big[\,y_i \ln p_i + (1-y_i)\ln(1-p_i)\,\big]$$

- $C = 0{,}1$ (la versión «suave»): cuanto más pequeña, más regularización y menos sobreajuste.
- $w_{y_i}$ son los **pesos equilibrados** de cada clase:

  $$w_c = \frac{n}{2\, n_c}$$

  Los 51 municipios con CPD pesan tanto como los más de 8.000 sin CPD.

### Random Forest

$$\hat p(x) = \frac{1}{B} \sum_{b=1}^{B} \hat p_b(x), \qquad B = 500 \text{ árboles}$$

**Cada árbol** se hace con una muestra al azar (*bootstrap*) y, en cada corte, con solo algunas variables:
- $\lfloor\sqrt{22}\rfloor = 4$ variables, u 11 (la mitad) en la versión «hojas 5»;
- hojas de al menos 2 (o 5) municipios.

**Elige el corte que más reduce la impureza de Gini:**

$$G = 1 - \sum_{c} p_c^2$$

$G$ vale 0 si en el grupo todos son de la misma clase.

### Gradient boosting de histogramas (clasificador)

$$p(x) = \sigma\big(F_M(x)\big), \qquad F_M(x) = F_0 + \nu \sum_{m=1}^{M} h_m(x)$$

- Cada árbol aprende el gradiente de la log-loss, $r_i = y_i - p_i$ (lo que falta para acertar).
- Las variables se agrupan en histogramas para ir rápido.
- Los ajustes son la profundidad 3 con $\nu = 0{,}05$ y 300 árboles, o la profundidad 2 con $\nu = 0{,}03$ y 500 árboles.

### Corregir la probabilidad a la proporción real

$$\text{odds} = \frac{p}{1-p} \qquad \text{odds}' = \text{odds} \cdot \frac{\pi}{1-\pi} \qquad p' = \frac{\text{odds}'}{1+\text{odds}'}$$

- $\pi = 51 / 8.132 \approx 0{,}0063$ es la proporción real de municipios con CPD.
- Entrenar «equilibrado» es como suponer $\pi = 0{,}5$, y esto lo deshace.
- No cambia el orden, solo hace creíble el porcentaje.

### Métricas del clasificador

**Las cuatro casillas de la matriz de confusión:** $TP$, $TN$, $FP$ y $FN$.

$$\text{precisión} = \frac{TP}{TP+FP} \qquad \text{recall} = \text{TPR} = \frac{TP}{TP+FN} \qquad \text{FPR} = \frac{FP}{FP+TN} \qquad \text{accuracy} = \frac{TP+TN}{\text{total}}$$

$$F_1 = \frac{2 \cdot \text{precisión} \cdot \text{recall}}{\text{precisión} + \text{recall}} \qquad (\text{el umbral elegido es el de mayor } F_1)$$

$$\text{ROC-AUC} = P\big(\text{nota de un municipio con CPD} > \text{nota de uno sin CPD}\big)$$

- Es el área bajo la curva TPR-FPR.
- Vale 0,5 al azar. El nuestro, **0,957**.

$$\text{PR-AUC (average precision)} = \sum_{n} (R_n - R_{n-1})\, P_n$$

$P_n$ y $R_n$ son la precisión y el recall al bajar el umbral hasta el municipio $n$.

$$\text{log-loss} = -\frac{1}{n}\sum_i \big[y_i \ln p_i + (1-y_i)\ln(1-p_i)\big]$$

$$\text{aciertos entre los } K \text{ primeros} = \sum_{i \in \text{top } K} y_i$$

$$\text{importancia de la variable } j = s - \frac{1}{R}\sum_{r=1}^{R} s_{r,j}$$

- $s$ es el PR-AUC normal.
- $s_{r,j}$ es el PR-AUC con la variable $j$ desordenada, y se repite $R = 10$ veces.

### Las dos variables del área metropolitana

**Distancia entre dos municipios** (fórmula del haversine, $R = 6.371$ km):

$$d = 2R \arcsin \sqrt{\sin^2\!\tfrac{\Delta\varphi}{2} + \cos\varphi_1 \cos\varphi_2 \sin^2\!\tfrac{\Delta\lambda}{2}}$$

$\varphi$ es la latitud y $\lambda$, la longitud.

$$\text{población}_{50\text{km}}(i) = \sum_{j:\ d_{ij} \le 50} \text{población}_j \qquad \text{dist\_ciudad\_grande}(i) = \min_{j:\ \text{pob}_j \ge 100.000} d_{ij}$$

### Asignar cada CPD a su municipio (regla del rayo)

Desde el punto se traza una semirrecta hacia la derecha y se cuenta cuántas veces corta el borde del municipio:

$$\text{dentro} \iff (\text{número de cortes}) \bmod 2 = 1$$

(Si el municipio tiene huecos, el punto no puede estar en un hueco.)

---

## 4. Consumos · `src/simulador_pol.py`

$$P = \frac{I}{15} \quad (\text{MW, con la inversión } I \text{ en M€}) \qquad E_{TI} = P \cdot u \cdot 8.760 \quad (\text{MWh})$$

$$\text{PUE}(T) = \max\!\big(1{,}03,\ \text{PUE}_0 + a\,(T - 15)\big) \qquad \text{WUE}(T) = \max\!\big(0,\ \text{WUE}_0\,(1 + b\,(T-15))\big)$$

| Refrigeración | $\text{PUE}_0$ | $a$ (por °C) | $\text{WUE}_0$ (l/kWh) | $b$ (por °C) |
|---|---|---|---|---|
| Aire | 1,50 | 0,020 | 0,20 | 0 |
| Evaporativa | 1,35 | 0,010 | 1,20 | 0,06 |
| Adiabática | 1,25 | 0,012 | 0,50 | 0,05 |
| Inmersión | 1,10 | 0,003 | 0,05 | 0 |

$$E_{\text{total}} = E_{TI} \cdot \text{PUE} \qquad E_{\text{propia}} = P \cdot 0{,}1667 \cdot 0{,}18 \cdot 8.760 \qquad E_{\text{red}} = \max(E_{\text{total}} - E_{\text{propia}},\ 0)$$

$$\text{agua (m}^3) = E_{TI}\,(\text{MWh}) \cdot \text{WUE}\,(\text{l/kWh}) \qquad \text{CO}_2\,(t) = 0{,}115 \cdot E_{\text{red}} \qquad \text{empleo} = 4P$$

$$\text{peso sobre la demanda local} = 100 \cdot \frac{E_{\text{red}}}{\text{demanda del municipio}} \quad (\text{vacío si la demanda es 0 o desconocida})$$

- $u$ es la utilización (0,7).
- $T$ es la temperatura media del municipio.
- 0,1667 son los MW de solar propia por MW de TI, y 0,18 es su factor de capacidad.
- La unidad del agua cuadra porque MWh × l/kWh = 1.000 kWh × l/kWh = 1.000 l = 1 m³.

---

## 5. Rentabilidad · `src/simulador_pol.py`

**Cada año $t = 1 \dots N$**, con la ocupación $o_t$ (0,40, 0,65 y desde el tercer año 0,85) y el precio de la luz previsto $p_t$:

$$\begin{aligned}
\text{ingresos}_t &= P \cdot 1.000 \cdot o_t \cdot 300 \cdot 12 \\
\text{luz}_t &= E_{\text{red},t} \cdot (p_t + 15) \\
\text{agua}_t &= E_{TI,t} \cdot \text{WUE} \cdot c_{\text{agua}} \\
\text{personal} &= 4P \cdot 55.000 \cdot r, \qquad r = \operatorname{recorte}\!\Big(\tfrac{\text{renta}_i}{\text{mediana}},\ 0{,}8,\ 1{,}25\Big) \\
\text{mantenimiento} &= 0{,}02 \cdot I
\end{aligned}$$

**Flujos de caja:**

$$F_0 = -I \qquad F_t = \text{ingresos}_t - (\text{luz}_t + \text{agua}_t + \text{personal} + \text{mantenimiento})$$

**Indicadores** (con la tasa de descuento $i = 0{,}08$ real):

$$\text{VAN} = \sum_{t=0}^{N} \frac{F_t}{(1+i)^t} \qquad\qquad \sum_{t=0}^{N} \frac{F_t}{(1+\text{TIR})^t} = 0$$

La TIR se busca con el método de Brent.

$$\text{ROI} = 100 \cdot \frac{\sum_{t=1}^{N} F_t - I}{I} \qquad\qquad \text{años para recuperar} = (t^* - 1) + \frac{-C_{t^*-1}}{F_{t^*}}$$

- $C_t = \sum_{k=0}^{t} F_k$ es el flujo acumulado.
- $t^*$ es el primer año en que $C_t \ge 0$; si no llega nunca, «no se recupera».

**Ejemplo de la issue:** $I = 100$ y $F_1 = F_2 = 60$.
- ROI $= \frac{120 - 100}{100} = 20\,\%$.
- Al 10 %, VAN $= -100 + \frac{60}{1{,}1} + \frac{60}{1{,}1^2} = 4{,}13$.
- Se recupera en $1 + \frac{40}{60} = 1{,}67$ años.
