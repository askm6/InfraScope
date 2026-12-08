# Contrato local de la API de InfraScope

La API es una ampliación solicitada fuera del enunciado original.

| Ruta | Resultado |
|---|---|
| `GET /api/live` | El proceso HTTP responde. No consulta los datos. |
| `GET /api/ready` | Versión, tipo y procedencia del paquete validado. Devuelve 503 si faltan datos o el manifiesto. |
| `GET /api/v1/ranking` | Ranking provincial calculado con el mismo escenario que el dashboard. |
| `GET /api/v1/municipios/{codigo_ine}` | Datos y ficha del municipio para ese escenario. |
| `GET /api/docs` | Swagger UI del contrato. |
| `GET /docs`, `GET /api`, `GET /api/` | Redirección a `/api/docs` en el mismo origen. |

Las rutas de cálculo aceptan `inversion_meur`, `anios`, `refrigeracion`
y `prioridad`. Sus valores predeterminados son los de la interfaz.
`prioridad` selecciona uno de los perfiles predefinidos del dashboard.
La API todavía no admite pesos personalizados. Para comparar ambas
salidas, usa el mismo perfil sin modificar sus pesos en la interfaz.
El objeto `municipio` de la ficha expone un conjunto expl?cito de
campos de identidad, puntuaci?n, emplazamiento y econom?a. Las columnas
de entrada del modelo no se exportan autom?ticamente en ese objeto.

Las unidades van en las claves de respuesta y los resultados ausentes
son `null`. Un código de municipio desconocido devuelve 404. Una entrada
inválida devuelve 422. Las respuestas incluyen el escenario y el tipo
de paquete, incluido `candidato` cuando corresponde.

Con un paquete instalado, usa Python 3.13 y un entorno local:

```sh
python -m pip install -r requirements-api.txt
python -m src.servir_local
```

`requirements.txt` instala las dependencias del dashboard. Para el
arranque integrado, instala `requirements-api.txt`, que añade las de
la API y fija Streamlit a la versión probada.

Consulta `http://127.0.0.1:8504/` y `/api/docs` en la misma URL base.
El arranque local usa siempre 8504 aunque exista una variable `PORT`.
Si no puede reservar el puerto, termina e indica el PID cuando el
sistema permite consultarlo. `--puerto-prueba` se reserva para pruebas internas.
Uvicorn ejecuta un worker ASGI. FastAPI monta Streamlit mediante
`st.App` dentro de ese worker. Las sesiones de Streamlit ejecutan
el dashboard en hilos y las rutas síncronas de FastAPI también
usan hilos del mismo proceso. Ambos importan los mismos módulos de
dominio. `st.cache_data` reutiliza entradas para las mismas claves
y entrega copias. `st.cache_resource` reutiliza el objeto en memoria.
El estado de cada sesión del dashboard es independiente. Las cachés
en memoria se pierden al reiniciar y no se comparten entre workers.

En Windows, el ejecutable del entorno virtual arranca el Python base
como hijo. Se verificó la relación padre-hijo y que solo Python base
escucha en el puerto. Ambos cuentan en una medición del árbol completo.
No se reprodujo el PID transitorio de la medición anterior. Ctrl+C inicia
el cierre de Uvicorn y del runtime de Streamlit. El prototipo conserva
la protección XSRF. La interfaz ASGI de Streamlit es experimental,
por lo que se fija su versión.

El proyecto usa `server.headless = true`. El comando integrado aplica
la misma opción. Streamlit 1.68 omite el ofrecimiento de instalar
skills en ese modo y el navegador se abre manualmente.

Para un futuro servicio web en Render, el comando de inicio previsto
es `python -m src.servir_local --render`. Durante la compilación, instala
`requirements-api.txt` e instala el ZIP autorizado siguiendo la sección
«Instalar un paquete versionado» del README. El arranque escucha en `0.0.0.0`
y requiere que `PORT` esté definido. El proxy debe conservar los
prefijos y permitir los WebSocket de Streamlit. El health check
puede consultar `/api/live`. Swagger carga `/api/openapi.json` y
ejecuta las operaciones bajo `/api` con el origen del navegador.
Las redirecciones relativas conservan el HTTPS externo.

## Traslado de la versión completa al servidor del máster

Paquete local de revisión: `infrascope-msi-2020-v3-cuencas.zip`
(`msi-2020-v3-cuencas`, candidato), con 24 archivos de datos y su manifiesto.
La huella del archivo, también disponible en el adjunto local
`.sha256`, es:

```text
bc3574360a9f1c8a0cfdabb6fff5cecfc53cd67c972e14644656ba7e32fd579f
```

Tras confirmar el permiso de ejecución y las condiciones de uso del
paquete en el centro, trasladar el ZIP y el archivo de huella por el
canal que autorice el centro. Ejecutar en PowerShell dentro de la
carpeta aislada asignada al proyecto. El ZIP se deja al lado del clon.

```powershell
git clone https://github.com/askm6/InfraScope.git
Set-Location InfraScope
git checkout --detach 8cc1f7a51cb6e0b6f4f3b06d2c3f580506a0fcd2
py -3.13 -m venv .venv
$python = ".\.venv\Scripts\python.exe"
& $python -m pip install -r requirements-api.txt
& $python instalar_runtime.py ..\infrascope-msi-2020-v3-cuencas.zip --sha256 bc3574360a9f1c8a0cfdabb6fff5cecfc53cd67c972e14644656ba7e32fd579f --tipo candidato
& $python comprobar_runtime.py
& $python -m src.servir_local
```

En la sesión RDP, abrir `http://127.0.0.1:8504/` y `/api/docs`.
Comprobar `/api/ready` para identificar los datos, después abrir una
ficha, cambiar el escenario y descargar el CSV. La escucha local
permite usar la aplicación desde el navegador del propio servidor.
Para acceso de otros equipos por la VPN, pedir al centro un proxy
interno que reenvíe HTTP y WebSocket al mismo puerto. El puerto externo
y los permisos quedan sujetos a la respuesta del centro.
Cerrar el proceso con Ctrl+C al terminar la sesión de demostración.
