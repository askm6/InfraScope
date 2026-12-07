import hashlib
import json
import stat
from zipfile import ZipFile, ZipInfo

import pytest

import instalar_runtime as runtime


@pytest.fixture
def raiz(tmp_path):
    destino = tmp_path / "checkout"
    (destino / "config").mkdir(parents=True)
    (destino / "data").mkdir()
    (destino / "data/.gitkeep").touch()
    return destino


def crear_zip(raiz, extra=()):
    ruta = raiz.parent / "runtime.zip"
    with ZipFile(ruta, "w") as paquete:
        paquete.writestr("data/runtime.json", json.dumps({
            "tipo": "candidato", "version": "msi-2020-v1",
            "procedencia": "MSI 2020, CNIG",
        }))
        for entrada in extra:
            paquete.writestr(entrada, "contenido")
    return ruta, hashlib.sha256(ruta.read_bytes()).hexdigest()


@pytest.mark.parametrize("entrada", ["data/../escaped", "/data/file", "data/C:/file"])
def test_rechaza_rutas_fuera_del_destino(raiz, entrada):
    ruta, huella = crear_zip(raiz, [entrada])
    with pytest.raises(ValueError, match="Ruta de paquete incompatible"):
        runtime.instalar(raiz, ruta, huella, "candidato")
    assert list((raiz / "data").iterdir()) == [raiz / "data/.gitkeep"]


def test_rechaza_enlace_simbolico(raiz):
    enlace = ZipInfo("data/enlace")
    enlace.create_system = 3
    enlace.external_attr = (stat.S_IFLNK | 0o777) << 16
    ruta, huella = crear_zip(raiz, [enlace])
    with pytest.raises(ValueError, match="Ruta de paquete incompatible"):
        runtime.instalar(raiz, ruta, huella, "candidato")
    assert not (raiz / "data/runtime.json").exists()


def test_rechaza_extraccion_parcial(raiz):
    ruta, huella = crear_zip(raiz, ["data/repetido", "data/repetido/archivo"])
    with pytest.raises(OSError):
        runtime.instalar(raiz, ruta, huella, "candidato")
    assert list((raiz / "data").iterdir()) == [raiz / "data/.gitkeep"]


def test_huella_y_tipo_del_paquete(raiz, monkeypatch):
    ruta, huella = crear_zip(raiz)
    with pytest.raises(ValueError, match="SHA-256"):
        runtime.instalar(raiz, ruta, "0" * 64, "candidato")
    with pytest.raises(ValueError, match="tipo esperado"):
        runtime.instalar(raiz, ruta, huella, "definitivo")
    monkeypatch.setattr(runtime, "comprobar", lambda _: ([], []))
    manifiesto, _ = runtime.instalar(raiz, ruta, huella, "candidato")
    assert manifiesto["tipo"] == "candidato"
    assert (raiz / "data/runtime.json").is_file()
    with pytest.raises(ValueError, match="ya contiene datos"):
        runtime.instalar(raiz, ruta, huella, "candidato")
