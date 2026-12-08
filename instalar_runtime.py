"""Incorpora un ZIP versionado a un checkout limpio antes de servirlo."""

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, build_opener
from zipfile import BadZipFile, ZipFile

from comprobar_runtime import comprobar


PAQUETE_INCLUIDO = Path("runtime/infrascope-runtime.zip")


def huella_incluida(paquete):
    if not paquete.is_file():
        raise FileNotFoundError(f"Falta el paquete incluido: {paquete}")
    campos = paquete.with_suffix(".sha256").read_text(encoding="ascii").split()
    if (len(campos) != 2 or not re.fullmatch(r"[a-fA-F0-9]{64}", campos[0])
            or campos[1] != paquete.name):
        raise ValueError("El archivo SHA-256 del paquete incluido es incompatible")
    return campos[0]


def comprobar_inventario(preparado, manifiesto):
    procedencia = manifiesto["procedencia"]
    archivos = procedencia.get("archivos") if isinstance(procedencia, dict) else None
    datos = preparado / "data"
    rutas = {p.relative_to(preparado).as_posix(): p for p in datos.rglob("*")
             if p.is_file() and p != datos / "runtime.json"}
    if not isinstance(archivos, dict) or not rutas or archivos.keys() != rutas.keys():
        raise ValueError("El inventario del paquete incluido no coincide con sus archivos")
    for nombre, ruta in rutas.items():
        with ruta.open("rb") as archivo:
            huella = hashlib.file_digest(archivo, "sha256").hexdigest()
        if huella != archivos[nombre]:
            raise ValueError(f"SHA-256 de archivo incompatible: {nombre}")


def leer_manifiesto(raiz, tipo=None):
    manifiesto = json.loads((raiz / "data/runtime.json").read_text(encoding="utf-8"))
    if (
        not isinstance(manifiesto, dict)
        or manifiesto.get("tipo") not in ("candidato", "definitivo")
        or (tipo is not None and manifiesto["tipo"] != tipo)
        or not isinstance(manifiesto.get("version"), str)
        or not re.fullmatch(r"[A-Za-z0-9._-]+", manifiesto["version"])
        or not manifiesto.get("procedencia")
    ):
        raise ValueError("Manifiesto sin versión, procedencia o tipo esperado")
    return manifiesto


def datos_existentes(destino):
    if destino.is_symlink() or (destino.exists() and not destino.is_dir()):
        return True
    return any(
        entrada.is_symlink()
        or (not entrada.is_dir() and entrada.name != ".gitkeep")
        for entrada in destino.rglob("*")
    )


def validar_url(url):
    destino = urlsplit(url)
    if destino.scheme != "https" or not destino.hostname or destino.username is not None:
        raise ValueError("La fuente del runtime debe ser una URL HTTPS sin credenciales")


class RedireccionHTTPS(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        validar_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def descargar_paquete(url, paquete):
    validar_url(url)
    try:
        with build_opener(RedireccionHTTPS()).open(url, timeout=30) as origen:
            with paquete.open("xb") as copia:
                total = 0
                while bloque := origen.read(1024 * 1024):
                    total += len(bloque)
                    if total > 100 * 1024 * 1024:
                        raise ValueError("El ZIP del runtime supera el límite de 100 MiB")
                    copia.write(bloque)
    except OSError as error:
        raise ValueError("No se pudo descargar el paquete del runtime") from error


def fuente_configurada(raiz):
    url = os.environ.get("INFRASCOPE_RUNTIME_URL")
    huella = os.environ.get("INFRASCOPE_RUNTIME_SHA256")
    if url is None and huella is None:
        referencia = raiz / "runtime/fuente.json"
        if referencia.is_file():
            config = json.loads(referencia.read_text(encoding="utf-8"))
            if not isinstance(config, dict):
                raise ValueError("runtime/fuente.json debe contener un objeto JSON")
            url, huella = config.get("url"), config.get("sha256")
    if (not isinstance(url, str) or not url
            or not isinstance(huella, str)
            or not re.fullmatch(r"[a-fA-F0-9]{64}", huella)):
        raise ValueError(
            "Falta el paquete incluido o una fuente HTTPS versionada con SHA-256. "
            "Configura runtime/fuente.json o las variables "
            "INFRASCOPE_RUNTIME_URL e INFRASCOPE_RUNTIME_SHA256."
        )
    return url, huella



def preparar_runtime(raiz, tipo=None):
    """Reutiliza datos compatibles o instala una sola vez desde la fuente configurada."""
    if datos_existentes(raiz / "data"):
        try:
            manifiesto = leer_manifiesto(raiz, tipo)
            errores, avisos = comprobar(raiz)
            if errores:
                raise ValueError("\n".join(errores))
        except (OSError, ValueError) as error:
            raise ValueError(
                f"Los datos existentes son incompatibles y se han conservado: {error}"
            ) from error
        return manifiesto, avisos, False

    paquete = raiz / PAQUETE_INCLUIDO
    if paquete.exists() or paquete.with_suffix(".sha256").exists():
        manifiesto, avisos = instalar(
            raiz, paquete, huella_incluida(paquete), tipo, verificar_inventario=True,
        )
        return manifiesto, avisos, True

    url, huella = fuente_configurada(raiz)
    with tempfile.TemporaryDirectory() as temporal:
        paquete = Path(temporal) / PAQUETE_INCLUIDO.name
        descargar_paquete(url, paquete)
        manifiesto, avisos = instalar(
            raiz, paquete, huella, tipo, verificar_inventario=True,
        )
    return manifiesto, avisos, True


def preparar_para_servir(raiz, tipo=None):
    try:
        manifiesto, avisos, instalado = preparar_runtime(raiz, tipo)
    except (OSError, ValueError, BadZipFile) as error:
        raise SystemExit(f"Runtime no disponible: {error}") from None
    accion = "instalado" if instalado else "ya disponible"
    print(f"Paquete {manifiesto['version']} ({manifiesto['tipo']}) {accion}.")
    for aviso in avisos:
        print(f"AVISO: {aviso}")



def instalar(raiz, paquete, sha256, tipo, *, verificar_inventario=False):
    with paquete.open("rb") as archivo:
        if hashlib.file_digest(archivo, "sha256").hexdigest() != sha256.lower():
            raise ValueError("El SHA-256 del paquete no coincide")
    destino = raiz / "data"
    with tempfile.TemporaryDirectory(dir=raiz) as temporal:
        preparado = Path(temporal)
        shutil.copytree(raiz / "config", preparado / "config")
        with ZipFile(paquete) as zip_datos:
            for miembro in zip_datos.infolist():
                ruta = PurePosixPath(miembro.filename)
                tipo_archivo = stat.S_IFMT(miembro.external_attr >> 16)
                if (
                    len(ruta.parts) < 2 or ruta.parts[0] != "data"
                    or any(not re.fullmatch(r"[A-Za-z0-9._-]+", p)
                           or p.endswith(".") for p in ruta.parts)
                    or tipo_archivo not in {0, stat.S_IFREG, stat.S_IFDIR}
                ):
                    raise ValueError(f"Ruta de paquete incompatible: {miembro.filename}")
                if miembro.is_dir():
                    continue
                salida = preparado.joinpath(*ruta.parts)
                salida.parent.mkdir(parents=True, exist_ok=True)
                with zip_datos.open(miembro) as origen, salida.open("xb") as copia:
                    shutil.copyfileobj(origen, copia)
        datos = preparado / "data"
        manifiesto = leer_manifiesto(preparado, tipo)
        if verificar_inventario:
            comprobar_inventario(preparado, manifiesto)
        errores, avisos = comprobar(preparado)
        if errores:
            raise ValueError("\n".join(errores))
        if datos_existentes(destino):
            raise ValueError(f"El destino ya contiene datos: {destino}")
        if destino.exists():
            for entrada in destino.rglob("*"):
                equivalente = datos / entrada.relative_to(destino)
                if entrada.is_dir():
                    equivalente.mkdir(parents=True, exist_ok=True)
                else:
                    equivalente.touch(exist_ok=True)
            respaldo = preparado / "data-original"
            destino.rename(respaldo)
            try:
                datos.rename(destino)
            except OSError:
                respaldo.rename(destino)
                raise
        else:
            datos.rename(destino)
        return manifiesto, avisos


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paquete", type=Path, nargs="?", help="ZIP externo opcional")
    parser.add_argument("--sha256", help="Huella requerida para un ZIP externo")
    parser.add_argument("--tipo", choices=("candidato", "definitivo"))
    args = parser.parse_args()
    if (args.paquete is None) != (args.sha256 is None):
        parser.error("Para un ZIP externo, indica el paquete y --sha256")
    raiz = Path(__file__).resolve().parent
    if args.paquete is None:
        preparar_para_servir(raiz, args.tipo)
        return
    try:
        manifiesto, avisos = instalar(
            raiz, args.paquete, args.sha256, args.tipo or "definitivo",
        )
    except (OSError, ValueError, BadZipFile) as error:
        parser.exit(1, f"Paquete rechazado: {error}\n")
    print(f"Paquete {manifiesto['version']} ({manifiesto['tipo']}) instalado.")
    for aviso in avisos:
        print(f"AVISO: {aviso}")


if __name__ == "__main__":
    main()
