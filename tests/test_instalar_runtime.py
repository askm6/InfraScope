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


def test_paquete_incluido_rechaza_inventario_incorrecto(raiz, monkeypatch):
    paquete = raiz / runtime.PAQUETE_INCLUIDO
    paquete.parent.mkdir()
    with ZipFile(paquete, "w") as zip_datos:
        zip_datos.writestr("data/serie.csv", "fecha,demanda")
        zip_datos.writestr("data/runtime.json", json.dumps({
            "tipo": "candidato",
            "version": "prueba",
            "procedencia": {"archivos": {"data/serie.csv": "0" * 64}},
        }))
    huella = hashlib.sha256(paquete.read_bytes()).hexdigest()
    paquete.with_suffix(".sha256").write_text(f"{huella}  {paquete.name}\n")
    assert runtime.huella_incluida(paquete) == huella
    monkeypatch.setattr(runtime, "comprobar", lambda _: ([], []))

    with pytest.raises(ValueError, match="SHA-256 de archivo incompatible"):
        runtime.instalar(
            raiz, paquete, huella, "candidato", verificar_inventario=True,
        )
    assert list((raiz / "data").iterdir()) == [raiz / "data/.gitkeep"]



def paquete_incluido(raiz):
    paquete = raiz / runtime.PAQUETE_INCLUIDO
    paquete.parent.mkdir()
    contenido = b"fecha,demanda"
    with ZipFile(paquete, "w") as zip_datos:
        zip_datos.writestr("data/serie.csv", contenido)
        zip_datos.writestr("data/runtime.json", json.dumps({
            "tipo": "candidato",
            "version": "prueba",
            "procedencia": {"archivos": {
                "data/serie.csv": hashlib.sha256(contenido).hexdigest(),
            }},
        }))
    huella = hashlib.sha256(paquete.read_bytes()).hexdigest()
    paquete.with_suffix(".sha256").write_text(f"{huella}  {paquete.name}\n")
    return paquete, huella


def test_preparar_instala_y_reutiliza_sin_fuente(raiz, monkeypatch):
    paquete, _ = paquete_incluido(raiz)
    monkeypatch.setattr(runtime, "comprobar", lambda _: ([], []))
    monkeypatch.setenv("INFRASCOPE_RUNTIME_URL", "https://example.invalid/v1.zip")
    monkeypatch.setenv("INFRASCOPE_RUNTIME_SHA256", "0" * 64)

    assert runtime.preparar_runtime(raiz)[2] is True
    paquete.unlink()
    assert runtime.preparar_runtime(raiz)[2] is False
    assert (raiz / "data/serie.csv").read_bytes() == b"fecha,demanda"


@pytest.mark.parametrize('por_entorno', [True, False])
def test_preparar_fuente_configurada(raiz, monkeypatch, por_entorno):
    paquete, huella = paquete_incluido(raiz)
    contenido = paquete.read_bytes()
    paquete.unlink()
    paquete.with_suffix(".sha256").unlink()
    monkeypatch.setattr(runtime, "comprobar", lambda _: ([], []))
    url = "https://example.invalid/v1.zip"
    monkeypatch.delenv("INFRASCOPE_RUNTIME_URL", raising=False)
    monkeypatch.delenv("INFRASCOPE_RUNTIME_SHA256", raising=False)
    if por_entorno:
        monkeypatch.setenv("INFRASCOPE_RUNTIME_URL", url)
        monkeypatch.setenv("INFRASCOPE_RUNTIME_SHA256", huella)
    else:
        (paquete.parent / "fuente.json").write_text(json.dumps({
            "url": url, "sha256": huella,
        }))
    solicitudes = []

    def descargar(origen, destino):
        solicitudes.append(origen)
        destino.write_bytes(contenido)

    monkeypatch.setattr(runtime, "descargar_paquete", descargar)
    assert runtime.preparar_runtime(raiz)[2] is True
    assert runtime.preparar_runtime(raiz)[2] is False
    assert solicitudes == [url]


def test_preparar_rechaza_paquete_corrupto(raiz):
    paquete, _ = paquete_incluido(raiz)
    paquete.write_bytes(b"ZIP corrupto")

    with pytest.raises(ValueError, match="SHA-256"):
        runtime.preparar_runtime(raiz)
    assert list((raiz / "data").iterdir()) == [raiz / "data/.gitkeep"]


def test_preparar_protege_datos_incompatibles(raiz):
    paquete_incluido(raiz)
    manifiesto = raiz / "data/runtime.json"
    manifiesto.write_text("{}")

    with pytest.raises(ValueError, match="incompatibles y se han conservado"):
        runtime.preparar_runtime(raiz)
    assert manifiesto.read_text() == "{}"
