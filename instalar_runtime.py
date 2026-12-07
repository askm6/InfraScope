"""Incorpora un ZIP versionado a un checkout limpio antes de servirlo."""

import argparse
import hashlib
import json
import re
import shutil
import stat
import tempfile
from pathlib import Path, PurePosixPath
from zipfile import BadZipFile, ZipFile

from comprobar_runtime import comprobar


def instalar(raiz, paquete, sha256, tipo):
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
        manifiesto = json.loads((datos / "runtime.json").read_text(encoding="utf-8"))
        if (
            not isinstance(manifiesto, dict)
            or manifiesto.get("tipo") != tipo
            or not isinstance(manifiesto.get("version"), str)
            or not re.fullmatch(r"[A-Za-z0-9._-]+", manifiesto.get("version", ""))
            or not manifiesto.get("procedencia")
        ):
            raise ValueError("Manifiesto sin versión, procedencia o tipo esperado")
        errores, avisos = comprobar(preparado)
        if errores:
            raise ValueError("\n".join(errores))
        if destino.is_symlink():
            raise ValueError(f"El destino es un enlace: {destino}")
        if destino.exists():
            for entrada in destino.rglob("*"):
                if entrada.is_symlink() or (entrada.is_file() and entrada.name != ".gitkeep"):
                    raise ValueError(f"El destino ya contiene datos: {entrada}")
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
    parser.add_argument("paquete", type=Path)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--tipo", choices=("candidato", "definitivo"), default="definitivo")
    args = parser.parse_args()
    try:
        manifiesto, avisos = instalar(
            Path(__file__).resolve().parent, args.paquete, args.sha256, args.tipo
        )
    except (OSError, ValueError, BadZipFile) as error:
        parser.exit(1, f"Paquete rechazado: {error}\n")
    print(f"Paquete {manifiesto['version']} ({manifiesto['tipo']}) instalado.")
    for aviso in avisos:
        print(f"AVISO: {aviso}")


if __name__ == "__main__":
    main()
