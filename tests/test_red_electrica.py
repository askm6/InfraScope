"""Tests de src/red_electrica.py (issue #71).

Usan tablas pequeñas hechas a mano: no necesitan los datos de data/ (fuera de Git).
Las coordenadas y capacidades son de prueba, no datos reales.
"""
import numpy as np
import pandas as pd
import pytest

from src import red_electrica as re_

FECHA = "2026-11-03"


# ---------------- Tablas de prueba ----------------
def ficha_cruda(filas):
    """Hoja con la misma estructura de cabecera que la ficha de REE (4 filas), con solo
    las columnas que usa el módulo. `filas`: lista de listas con los valores."""
    rdt = re_._DISP_RDT
    rdd = re_._DISP_RDD
    lim = re_._LIMITANTE_RDT
    cabecera = [
        # (fila 0, fila 1, fila 2, fila 3) de cada columna
        ("Nombre y tensión del nudo", None, None, None),
        ("Código de subestación", None, None, None),
        ("Comunidad Autónoma", None, None, None),
        ("SITUACIÓN NUDO CAPACIDAD DE ACCESO EN CURSO Y PENDIENTE DE RESOLVER",
         "Capacidad de acceso solicitada en curso y pendiente resolver demanda RdT", None, None),
        ("MARGEN CAPACIDAD DE ACCESO TOTAL PARA CONEXIÓN A LA RDT", "DEMANDA", "CEP", "CH"),
        (lim, "DEMANDA", "CEP", "CH"),
        (None, None, None, "SH"),
        (None, None, "NO CEP", None),
        ("CAPACIDAD DE ACCESO NO OTORGABLE EN RDD", "Motivo capacidad no otorgable en RdT",
         None, None),
        (rdt, "DEMANDA", "CEP", "CH"),
        (None, None, None, "SH"),
        (None, None, "NO CEP", None),
        (None, "ALMACENAMIENTO", "CEP (MPE)", None),
        (None, None, "NO CEP (MGES)", None),
        (rdd, re_._DENTRO_REF, "CEP conectado al primer nivel de transformación", "CH"),
        (None, None, None, "SH"),
        (None, None, "NO CEP o CEP no conectado al primer nivel de transformación RdD", None),
        (None, re_._FUERA_REF, "CEP conectado al primer nivel de transformación", "CH"),
        (None, None, None, "SH"),
        (None, None, "NO CEP o CEP no conectado al primer nivel de transformación RdD", None),
        ("Nudo de concurso", None, None, None),
    ]
    cab = pd.DataFrame(cabecera).T
    datos = pd.DataFrame(filas)
    datos.columns = cab.columns
    return pd.concat([cab, datos], ignore_index=True)


def fila(nudo, codigo, ccaa, ch, sh, no_cep, alm=0):
    #       nudo  código  ccaa  curso margen lim_ch lim_sh lim_nocep motivo
    return [nudo, codigo, ccaa, 0, ch, "WSCR_Nudo", "Din2_Zona", "Est_Dem_Nudo", None,
            # rdt: ch, sh, no_cep, mpe, mges
            ch, sh, no_cep, alm, alm,
            # rdd dentro: ch, sh, no_cep; fuera: ch, sh, no_cep; concurso
            ch, sh, np.nan, ch, sh, no_cep, None]


def nudos_de_prueba(filas):
    return re_.procesar_ficha(ficha_cruda(filas), FECHA, "MW", "test")


def osm_de_prueba(filas):
    """filas: (osm_id, nombre, voltaje_v, tipo, lat, lon, ccaa)"""
    osm = pd.DataFrame(filas, columns=["osm_id", "nombre", "voltaje_v", "tipo",
                                       "latitud", "longitud", "ccaa"])
    osm["tensiones_kv"] = osm["voltaje_v"].map(re_.tensiones_kv)
    osm["clave"] = osm["nombre"].map(re_.clave_nombre)
    osm["candidata"] = (~osm["tipo"].isin(re_.TIPOS_OSM_EXCLUIDOS)) & (osm["clave"] != "")
    return osm


MADRID = "Comunidad de Madrid"


# ---------------- Lectura de la ficha ----------------
def test_lee_cabecera_de_varias_filas_y_separa_demanda_y_almacenamiento():
    nudos = nudos_de_prueba([fila("ABADES 400", 52065, "Castilla y León", 753, 0, 1167, alm=345)])
    n = nudos.iloc[0]
    assert (n["nombre_base"], n["tension_kv"], n["codigo_subestacion"]) == ("ABADES", 400, 52065)
    assert n["ccaa"] == "Castilla y León"
    assert n["disp_rdt_demanda_cep_ch_mw"] == 753
    assert n["disp_rdt_demanda_no_cep_mw"] == 1167
    assert n["disp_rdt_almacenamiento_mpe_mw"] == 345      # almacenamiento, aparte
    assert n["disp_rdt_demanda_max_mw"] == 1167
    assert n["limitante_rdt_demanda_cep_ch"] == "WSCR_Nudo"
    assert (n["unidad_capacidad"], n["fecha_publicacion"]) == ("MW", FECHA)


def test_cero_se_distingue_de_desconocido():
    nudos = nudos_de_prueba([
        fila("CERO 220", 1, MADRID, 0, 0, 0),
        fila("VACIO 220", 2, MADRID, np.nan, np.nan, np.nan),
    ]).set_index("nudo")
    assert nudos.loc["CERO 220", "disp_rdt_demanda_max_mw"] == 0
    assert nudos.loc["CERO 220", "estado_capacidad_rdt"] == "sin capacidad (0 MW)"
    assert pd.isna(nudos.loc["VACIO 220", "disp_rdt_demanda_max_mw"])
    assert nudos.loc["VACIO 220", "estado_capacidad_rdt"] == "desconocida"


def test_columna_que_falta_da_error_claro():
    crudo = ficha_cruda([fila("A 220", 1, MADRID, 1, 0, 1)])
    crudo = crudo.drop(columns=crudo.columns[9])           # quita «disponible RdT CEP CH»
    with pytest.raises(ValueError, match="disp_rdt_demanda_cep_ch_mw"):
        re_.procesar_ficha(crudo, FECHA, "MW", "test")


def test_sin_unidad_da_error_y_con_unidad_en_otra_hoja_avisa(capsys):
    with pytest.raises(ValueError, match="unidad"):
        re_.detectar_unidad(["Capacidad de acceso nodal"], ["Margen zonal"])
    unidad, origen = re_.detectar_unidad(["Capacidad"], ["Capacidad zonal (MW)"])
    assert unidad == "MW" and "Zonas" in origen
    assert "no indica la unidad" in capsys.readouterr().out


def test_fecha_sale_del_nombre_del_archivo():
    assert re_.fecha_de_ruta("ree_capacidad_acceso_demanda_nudos_2026_11_03.xlsx") == FECHA
    with pytest.raises(ValueError, match="fecha"):
        re_.fecha_de_ruta("ree_sin_fecha.xlsx")


# ---------------- Emparejamiento con OSM ----------------
def test_emparejamiento_exacto_ambiguo_y_sin_pareja():
    nudos = nudos_de_prueba([
        fila("MAJADAHONDA 220", 1, MADRID, 10, 0, 10),
        fila("PINTO 220", 2, MADRID, 10, 0, 10),
        fila("INVENTADO 400", 3, MADRID, 10, 0, 10),
    ])
    madrid = "Madrid, Comunidad de"
    osm = osm_de_prueba([
        ("way/1", "Subestación de Majadahonda", "220000;132000", "transmission", 40.448, -3.884, madrid),
        # dos «Pinto» a ~11 km: no se sabe cuál es
        ("way/2", "Subestación Pinto", "220000", "transmission", 40.24, -3.70, madrid),
        ("way/3", "SET Pinto", "220000", "transmission", 40.34, -3.70, madrid),
    ])
    res = re_.emparejar_nudos(nudos, osm).set_index("nudo")
    assert res.loc["MAJADAHONDA 220", "estado_emparejamiento"] == "exacto"
    assert res.loc["MAJADAHONDA 220", "osm_id"] == "way/1"
    assert res.loc["PINTO 220", "estado_emparejamiento"] == "ambiguo"
    assert "way/2" in res.loc["PINTO 220", "nota_emparejamiento"]
    assert pd.isna(res.loc["PINTO 220", "latitud"])        # sin coordenadas inventadas
    assert res.loc["INVENTADO 400", "estado_emparejamiento"] == "sin pareja"


def test_varios_poligonos_en_el_mismo_sitio_no_son_ambiguos():
    nudos = nudos_de_prueba([fila("REQUENA 400", 1, "Comunidad Valenciana", 0, 0, 0)])
    val = "Comunitat Valenciana"
    osm = osm_de_prueba([
        ("way/9", "Subestación de Requena", "400000", "transmission", 39.5000, -1.1000, val),
        ("way/8", "Subestación de Requena", "400000", "transmission", 39.5010, -1.1000, val),
    ])
    res = re_.emparejar_nudos(nudos, osm).iloc[0]
    assert res["estado_emparejamiento"] == "exacto"
    assert res["osm_id"] == "way/8"                       # el de menor osm_id


# ---------------- Indicadores por municipio ----------------
def municipios_de_prueba():
    # 28079 = Madrid (Puerta del Sol); 28999 = punto inventado 1° más al norte
    return pd.DataFrame({"codigo_ine": ["28079", "28999"], "municipio": ["Madrid", "Norte"],
                         "latitud": [40.4168, 41.4168], "longitud": [-3.7038, -3.7038]})


def nudos_ubicados(filas_ree, coords):
    nudos = nudos_de_prueba(filas_ree)
    nudos["estado_emparejamiento"] = "exacto"
    nudos["latitud"] = [c[0] for c in coords]
    nudos["longitud"] = [c[1] for c in coords]
    return nudos


def test_nudo_conocido_da_la_distancia_y_la_capacidad_fechada():
    # Nudo en la Puerta del Sol: el municipio «Norte» está a 1° de latitud = 111,19 km
    nudos = nudos_ubicados([fila("SOL 220", 1, MADRID, 300, 0, 250)], [(40.4168, -3.7038)])
    res = re_.indicadores_municipios(municipios_de_prueba(), nudos).set_index("codigo_ine")
    assert res.loc["28079", "nudo_cercano_km"] == 0
    assert res.loc["28999", "nudo_cercano_km"] == pytest.approx(111.19, abs=0.01)
    assert res.loc["28999", "nudo_cercano_disp_rdt_demanda_mw"] == 300
    assert res.loc["28999", "fecha_capacidad"] == FECHA
    assert res.loc["28999", "unidad_capacidad"] == "MW"


def test_nudos_igual_de_cerca_se_eligen_por_tension_y_quedan_anotados():
    nudos = nudos_ubicados([fila("SOL 220", 1, MADRID, 0, 0, 0),
                            fila("SOL 400", 1, MADRID, 0, 0, 0)],
                           [(40.4168, -3.7038), (40.4168, -3.7038)])
    res = re_.indicadores_municipios(municipios_de_prueba(), nudos).iloc[0]
    assert res["nudo_cercano"] == "SOL 400"               # mayor tensión
    assert res["nudo_cercano_empatados"] == "SOL 400;SOL 220"


def test_estar_cerca_no_garantiza_el_suministro():
    nudos = nudos_ubicados([fila("CERCA 220", 1, MADRID, 0, 0, 0),
                            fila("LEJOS 400", 2, MADRID, np.nan, np.nan, np.nan),
                            fila("CON 400", 3, MADRID, 500, 0, 500)],
                           [(40.4168, -3.7038), (40.4168, -3.6038), (41.4168, -3.7038)])
    res = re_.indicadores_municipios(municipios_de_prueba(), nudos).set_index("codigo_ine")
    madrid = res.loc["28079"]
    assert madrid["nudo_cercano_km"] == 0
    assert madrid["nudo_cercano_estado_capacidad"] == "sin capacidad (0 MW)"
    assert "0 MW" in madrid["evaluacion_conexion"]
    assert madrid["nudo_con_capacidad_cercano"] == "CON 400"
    norte = res.loc["28999"]
    assert "no garantiza" in norte["evaluacion_conexion"]
    assert not res["evaluacion_conexion"].str.contains("suministro garantizado").any()


def test_no_se_buscan_nudos_de_otro_sistema_electrico():
    # Un municipio de Ceuta no debe quedar unido a un nudo de la península
    municipios = pd.DataFrame({"codigo_ine": ["51001"], "municipio": ["Ceuta"],
                               "latitud": [35.889], "longitud": [-5.319]})
    nudos = nudos_ubicados([fila("LOS BARRIOS 220", 1, "Andalucía", 50, 0, 50)],
                           [(36.18, -5.44)])
    res = re_.indicadores_municipios(municipios, nudos).iloc[0]
    assert pd.isna(res["nudo_cercano"])
    assert res["evaluacion_conexion"] == "sin nudo de REE localizado"
