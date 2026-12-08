import os

from fastapi.testclient import TestClient
import pandas as pd
import pytest
from streamlit.proto.BackMsg_pb2 import BackMsg
from streamlit.proto.ForwardMsg_pb2 import ForwardMsg

from src import api
from src.servir_local import crear_servidor, direccion


def test_puerto_de_revision_es_independiente_del_port_de_render(monkeypatch):
    monkeypatch.setenv("PORT", "10000")
    assert direccion([]) == ("127.0.0.1", 8504)
    assert direccion(["--render"]) == ("0.0.0.0", 10000)
    assert direccion(["--puerto-prueba", "18504"]) == ("127.0.0.1", 18504)
    monkeypatch.delenv("PORT")
    with pytest.raises(SystemExit):
        direccion(["--render"])


@pytest.mark.parametrize("base_url", [
    "http://127.0.0.1:8504", "https://infrascope-example.onrender.com",
])
def test_swagger_usa_el_mismo_origen(base_url):
    with TestClient(api.app, base_url=base_url) as cliente:
        for ruta in ("/docs", "/api", "/api/"):
            respuesta = cliente.get(ruta, follow_redirects=False)
            assert respuesta.status_code == 307
            assert respuesta.headers["location"] == "/api/docs"

        swagger = cliente.get("/api/docs")
        assert swagger.status_code == 200
        assert "url: '/api/openapi.json'" in swagger.text
        esquema = cliente.get("/api/openapi.json").json()
        assert "servers" not in esquema
        assert all(ruta.startswith("/api/") for ruta in esquema["paths"])
        assert cliente.get("/api/live").json() == {"estado": "activo"}


def test_salud_y_disponibilidad_se_distinguen(monkeypatch, tmp_path):
    monkeypatch.setattr(api.contrato, "RAIZ", tmp_path)
    with TestClient(api.app) as cliente:
        assert cliente.get("/api/live").json() == {"estado": "activo"}
        respuesta = cliente.get("/api/ready")
        assert respuesta.status_code == 503
        assert "datos válidos" in respuesta.json()["detail"]


def test_contrato_rechaza_parametros_fuera_de_rango():
    with TestClient(api.app) as cliente:
        assert cliente.get("/api/docs").status_code == 200
        rutas = cliente.get("/api/openapi.json").json()["paths"]
        assert "/api/v1/ranking" in rutas
        assert cliente.get("/api/v1/ranking?inversion_meur=0").status_code == 422
        assert cliente.get("/api/v1/municipios/no-ine").status_code == 422
        assert cliente.get("/api/no-existe").status_code == 404


def test_ficha_publica_resultados_y_no_columnas_de_entrada(monkeypatch):
    tabla = pd.DataFrame([{
        "codigo_ine": "28079", "municipio": "Madrid", "nota": 7.0,
        "probabilidad_cpd": 0.6, "cpd_mas_cercano": "Nombre de origen",
        "n_cpd_50km": 17, "redes_max_50km": 100, "columna_interna_futura": "omitida",
    }])
    monkeypatch.setattr(api.datos, "municipios", lambda proyecto: tabla)
    monkeypatch.setattr(api.modelos_reales, "ficha_del_municipio", lambda fila, proyecto: {})
    monkeypatch.setitem(api.app.dependency_overrides, api.paquete, lambda: {"tipo": "candidato"})
    with TestClient(api.app) as cliente:
        respuesta = cliente.get("/api/v1/municipios/28079")
    assert respuesta.status_code == 200
    assert respuesta.json()["municipio"] == {
        "codigo_ine": "28079", "municipio": "Madrid", "nota": 7.0, "probabilidad_cpd": 0.6,
    }


def test_dashboard_y_api_comparten_cache_del_escenario(monkeypatch):
    if not (api.contrato.RAIZ / "data/runtime.json").is_file():
        pytest.skip("Requiere un paquete de runtime instalado")

    llamadas = []
    calcular = api.modelos_reales.municipios

    def registrar(proyecto):
        llamadas.append((os.getpid(), proyecto))
        return calcular(proyecto)

    monkeypatch.setattr(api.modelos_reales, "municipios", registrar)
    api.datos.provincias.clear()
    api.datos.municipios.clear()
    with TestClient(crear_servidor()) as cliente:
        with cliente.websocket_connect("/_stcore/stream", subprotocols=["streamlit"]) as canal:
            peticion = BackMsg()
            peticion.rerun_script.SetInParent()
            canal.send_bytes(peticion.SerializeToString())
            for _ in range(500):
                mensaje = ForwardMsg.FromString(canal.receive_bytes())
                if mensaje.HasField("script_finished"):
                    break
            else:
                pytest.fail("El dashboard no completó la sesión")
        escenario, _ = api.escenario()
        assert llamadas == [(os.getpid(), escenario)]
        respuesta = cliente.get("/api/v1/municipios/28079")
        assert respuesta.status_code == 200
        assert respuesta.json()["municipio"]["codigo_ine"] == "28079"
        assert llamadas == [(os.getpid(), escenario)]
