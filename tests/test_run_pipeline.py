"""Tests de los pasos de modelos de run_pipeline.py (orden, --solo/--desde, sin red y saltos). No lanzan descargas reales."""
import os
import time

import pytest

import run_pipeline as rp


@pytest.fixture
def raiz(tmp_path, monkeypatch):
    monkeypatch.setattr(rp, "RAIZ", tmp_path)
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "config.yaml").write_text("x: 1", encoding="utf-8")
    return tmp_path


def _crear(raiz, ruta, antes=0):
    archivo = raiz / ruta
    archivo.parent.mkdir(parents=True, exist_ok=True)
    archivo.write_text("x", encoding="utf-8")
    if antes:
        marca = time.time() - antes
        os.utime(archivo, (marca, marca))


def _modulo(raiz, paso, antes=100):
    _crear(raiz, paso.modulo.replace(".", "/") + ".py", antes)


def test_el_orden_respeta_las_dependencias():
    orden = [p.nombre for p in rp.PASOS_MODELO]
    for antes, despues in (("factores_extra", "red_mercado"), ("red_mercado", "mejor_sitio"), ("viabilidad_olalla", "mejor_sitio"),
                           ("modelos_por_factor", "mejor_sitio"), ("mejor_sitio", "mejor_sitio_estabilidad")):
        assert orden.index(antes) < orden.index(despues)
    assert len(orden) == len(set(orden))


def test_los_pasos_nuevos_salen_en_la_lista_de_scripts():
    assert set(rp.MODELOS) == {p.nombre for p in rp.PASOS_MODELO}
    assert {"mejor_sitio", "red_mercado", "factores_extra", "clima_altitud", "nudos_coordenadas"} <= set(rp.MODELOS)


def test_sin_modulo_ni_resultado_se_omite_y_dice_que_falta_el_modulo(raiz):
    decision = rp.decidir(rp.MODELOS["modelos_por_factor"])
    assert decision[0] == "omitir" and "src.modelos.modelos_por_factor" in decision[1]


def test_sin_modulo_pero_con_resultado_se_salta(raiz):
    _crear(raiz, "data/gold/notas_factores.csv")
    assert rp.decidir(rp.MODELOS["modelos_por_factor"])[0] == "saltar"


def test_un_paso_al_dia_se_salta_y_con_forzar_se_ejecuta(raiz):
    paso = rp.MODELOS["factores_extra"]
    _modulo(raiz, paso)
    _crear(raiz, paso.salidas[0])
    assert rp.decidir(paso)[0] == "saltar"
    assert rp.decidir(paso, forzar=True)[0] == "ejecutar"


def test_si_el_codigo_es_mas_nuevo_que_el_resultado_se_rehace(raiz):
    paso = rp.MODELOS["factores_extra"]
    _crear(raiz, paso.salidas[0], antes=500)
    _modulo(raiz, paso, antes=0)
    assert rp.decidir(paso)[0] == "ejecutar"


def test_un_requisito_que_falta_omite_el_paso_con_el_comando_para_arreglarlo(raiz):
    paso = rp.MODELOS["mejor_sitio"]
    _modulo(raiz, paso)
    decision = rp.decidir(paso)
    assert decision[0] == "omitir" and "python run_pipeline.py --solo" in decision[1]


def test_sin_red_se_omite_la_descarga_que_falta_y_no_se_pide_descargar(raiz):
    paso = rp.MODELOS["clima_altitud"]
    _modulo(raiz, paso)
    assert rp.decidir(paso, sin_descargas=True)[0] == "omitir"
    decision = rp.decidir(paso)                       # con red y sin datos: añade --descargar
    assert decision[0] == "ejecutar" and "--descargar" in decision[1]


def test_con_los_datos_ya_descargados_no_se_vuelve_a_descargar(raiz):
    paso = rp.MODELOS["nudos_coordenadas"]
    _modulo(raiz, paso)
    _crear(raiz, paso.datos_red[0])
    decision = rp.decidir(paso, sin_descargas=True)   # sin salida pero con datos: se puede emparejar sin red
    assert decision[0] == "ejecutar" and "--descargar" not in decision[1]


def test_los_pasos_con_red_se_reintentan_con_espera_y_no_se_cuelgan(monkeypatch):
    llamadas, esperas = [], []

    class Resultado:
        returncode = 1
    monkeypatch.setattr(rp.subprocess, "run", lambda *a, **k: llamadas.append(a) or Resultado())
    monkeypatch.setattr(rp.time, "sleep", esperas.append)
    assert rp.ejecutar_modelo(rp.MODELOS["clima_altitud"], ["--descargar"]) is False
    assert len(llamadas) == 1 + rp.REINTENTOS and len(esperas) == rp.REINTENTOS
    llamadas.clear()
    assert rp.ejecutar_modelo(rp.MODELOS["red_mercado"], []) is False and len(llamadas) == 1     # sin red: un solo intento


def test_main_solo_y_desde_ejecutan_lo_pedido_en_orden(raiz, monkeypatch, capsys):
    (raiz / "data" / "processed").mkdir(parents=True)
    (raiz / "data" / "processed" / "municipios.csv").write_text("x", encoding="utf-8")
    ejecutados = []
    monkeypatch.setattr(rp, "ejecutar_modelo", lambda paso, args: ejecutados.append(paso.nombre) or True)
    monkeypatch.setattr(rp, "ejecutar", lambda nombre, descripcion: ejecutados.append(nombre) or True)
    for paso in rp.PASOS_MODELO:
        _modulo(raiz, paso)
    for ruta in ("data/processed/factores_extra_municipios.csv", "data/silver/red_electrica_municipios.parquet",
                 "data/gold/notas_factores.csv", "data/gold/notas_red_mercado.csv", "data/gold/viabilidad_olalla_municipios.parquet"):
        _crear(raiz, ruta, antes=500)
    monkeypatch.setattr(rp, "_faltan_archivos_cuadro", lambda: ["x"])
    monkeypatch.setattr(rp.sys, "argv", ["run_pipeline.py", "--solo", "red_mercado", "factores_extra"])
    assert rp.main() == 0
    assert ejecutados == ["factores_extra", "red_mercado"]                    # en el orden del pipeline, no el de la orden
    ejecutados.clear()
    monkeypatch.setattr(rp.sys, "argv", ["run_pipeline.py", "--sin-descargas", "--desde", "mejor_sitio"])
    assert rp.main() == 0
    assert ejecutados == ["mejor_sitio", "mejor_sitio_estabilidad"]
    assert "Resumen" in capsys.readouterr().out


def test_ranking_reenvia_las_opciones_al_modulo(monkeypatch):
    enviado = {}
    monkeypatch.setattr(rp, "ejecutar_modulo", lambda modulo, args: enviado.update(modulo=modulo, args=args) or 0)
    monkeypatch.setattr(rp.sys, "argv", ["run_pipeline.py", "--ranking", "--mejor-sitio", "--perfil", "refrigeracion",
                                         "--peso-paro", "40", "--sin", "transporte", "--sin-filtro-cpd", "--estabilidad"])
    assert rp.main() == 0
    assert enviado["modulo"] == "src.modelos.mejor_sitio"
    assert enviado["args"] == ["--perfil", "refrigeracion", "--peso-paro", "40.0", "--sin", "transporte", "--sin-filtro-cpd",
                               "--estabilidad", "1000"]


def test_ranking_sin_mejor_sitio_usa_los_7_modelos(monkeypatch):
    enviado = {}
    monkeypatch.setattr(rp, "ejecutar_modulo", lambda modulo, args: enviado.update(modulo=modulo, args=args) or 0)
    monkeypatch.setattr(rp.sys, "argv", ["run_pipeline.py", "--ranking", "--top", "5"])
    assert rp.main() == 0
    assert enviado == {"modulo": "src.top_sitios", "args": ["--top", "5"]}


def test_por_defecto_no_se_ejecutan_los_pasos_del_mejor_sitio_y_con_la_opcion_si(raiz, monkeypatch):
    (raiz / "data" / "processed").mkdir(parents=True)
    (raiz / "data" / "processed" / "municipios.csv").write_text("x", encoding="utf-8")
    ejecutados = []
    monkeypatch.setattr(rp, "ejecutar_modelo", lambda paso, args: ejecutados.append(paso.nombre) or True)
    monkeypatch.setattr(rp, "ejecutar", lambda nombre, descripcion: True)
    monkeypatch.setattr(rp, "ejecutar_modulo", lambda modulo, args: 0)          # el Top 3 final no se calcula aquí
    monkeypatch.setattr(rp, "decidir", lambda paso, forzar=False, sin_descargas=False: ("ejecutar", []))
    monkeypatch.setattr(rp.sys, "argv", ["run_pipeline.py", "--sin-descargas"])
    assert rp.main() == 0
    assert [n for n in ejecutados if n in rp.MEJOR_SITIO] == []
    assert {"validacion_modelos", "modelos_por_factor", "viabilidad_olalla", "preparar_datos"} <= set(ejecutados)
    ejecutados.clear()
    monkeypatch.setattr(rp.sys, "argv", ["run_pipeline.py", "--sin-descargas", "--mejor-sitio"])
    assert rp.main() == 0
    assert set(rp.MEJOR_SITIO) <= set(ejecutados)


def test_top_sitios_imprime_los_mejores_de_cada_provincia(monkeypatch):
    import pandas as pd
    from src import top_sitios
    from src.cuadro_mandos import modelos_reales
    ranking = pd.DataFrame({"codigo_ine_recomendado": ["19130", "45168"], "municipio_recomendado": ["Guadalajara", "Seseña"],
                            "provincia": ["Guadalajara", "Toledo"], "nota": [68.9, 65.1]})
    monkeypatch.setattr(top_sitios, "proyecto_por_defecto", lambda: None)
    monkeypatch.setattr(modelos_reales, "municipios", lambda proyecto: None)
    monkeypatch.setattr(modelos_reales, "ranking_provincias", lambda tabla: ranking)
    texto = top_sitios.texto_top(2)
    assert "1. Guadalajara (Guadalajara): 68.9" in texto and "2. Seseña (Toledo): 65.1" in texto
