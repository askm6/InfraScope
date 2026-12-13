"""Mapa del cuadro de mandos (pydeck).

- España: las 52 provincias con el color de su clase (muy recomendable, con reservas, poco
  recomendable) y su nombre y su nota escritos encima, como un mapa político. Canarias va en un
  recuadro y la provincia número 1 lleva el borde marcado y una insignia.
- Provincia elegida: plana, con cada municipio del color de su clase, sus mejores sitios numerados
  (como en la tarjeta) y los pueblos con más habitantes escritos; el resto de España, en gris.

El JSON del mapa se envía compacto (pydeck lo manda con sangrías y ocupa 4 veces más).
"""
import base64
import io
import json
import math
from functools import lru_cache
from enum import Enum

import pandas as pd
import pydeck as pdk
import streamlit as st
from PIL import Image, ImageDraw, ImageFilter
from pydeck.bindings.json_tools import default_serialize

from src.cuadro_mandos import datos as fuente
from src.cuadro_mandos import estado
from src.cuadro_mandos.datos import c
from src.cuadro_mandos.estilo import UMBRAL_MUY, UMBRAL_RESERVAS, tinta_sobre
from src.cuadro_mandos.idioma import motivo_del_modelo
from src.cuadro_mandos.idioma import numero as _texto_nota
from src.cuadro_mandos.idioma import traducir as tr

VUELO_MS = 750                      # duración del vuelo de la cámara al cambiar de vista (corto: responde antes)
# Con una provincia abierta, lo que no queda libre para ella: a la derecha la tarjeta, arriba la barra y la
# leyenda (px). En una ventana de 1600 × 900 deja un hueco de 1080 × 690
OCUPADO_PROVINCIA_PX = (520, 210)
CENTRO_HUECO_PX = (-195, 55)        # centro del hueco respecto al de la pantalla: la tarjeta tapa la derecha; arriba, la barra y la leyenda
MARGEN_ENCUADRE = 1.08
ZOOM_MAXIMO = 11.5                  # Ceuta y Melilla son diminutas
ENCIMA = {"depthCompare": "always", "depthWriteEnabled": False}
# pydeck convierte los textos en expresiones: van entre comillas para que lleguen tal cual. Letras en
# modo SDF: si el mapa se dibuja antes de que llegue la fuente Inter, el atlas normal corta las letras
# que se salen de su caja por la izquierda (la «j» de Badajoz salía como «|»)
TEXTO = dict(font_family="'Inter, sans-serif'", character_set="'auto'", get_text_anchor="'middle'",
             get_alignment_baseline="'center'", billboard=True, parameters=ENCIMA,
             font_settings={"sdf": True, "fontSize": 64, "buffer": 6, "radius": 12, "cutoff": 0.22})


# Sin mapa base: con este valor especial Streamlit no crea el segundo motor de mapas (maplibre) debajo,
# que se redibujaba al mover el mapa aunque no pintara nada (con "" o None pone su mapa por defecto).
# España flota sobre el degradado de la página.
SIN_MAPA_BASE = "__MAP_STYLE__"
# Mover y hacer zoom con la rueda, sí; sin zoom con doble clic (saltaba al pulsar provincias deprisa) ni
# giro o inclinación con el botón derecho (el mapa se torcía)
CONTROLES = {"doubleClickZoom": False, "dragRotate": False, "touchRotate": False}
# Sombra de España: una imagen ya desenfocada (un filtro CSS desenfocaba el lienzo en cada fotograma)
CAJA_SOMBRA = (-11.5, 33.5, 7.0, 45.5)  # oeste, sur, este, norte: con el recuadro de Canarias y sitio para el desenfoque
SOMBRA_ANCHO_PX = 700                   # con poca resolución basta: va desenfocada
SOMBRA_DESENFOQUE_PX = 7
SOMBRA_CAIDA_GRADOS = 0.14              # la sombra cae un poco hacia el sur


class Capa(Enum):
    """Identificadores de las capas (Streamlit los usa para saber qué se ha pulsado)."""
    PROVINCIAS = "provincias"
    MUNICIPIOS = "municipios"


class DeckCompacto(pdk.Deck):
    def to_json(self):
        return json.dumps(self, sort_keys=True, default=default_serialize, separators=(",", ":"))


def _texto_descarte(motivo):
    """Texto de un municipio sin nota: espacio protegido o, en modo Real, el motivo del modelo de Olalla
    (por ejemplo, «Faltan datos de: energia»)."""
    if not isinstance(motivo, str) or "protegido" in motivo:
        return tr("Descartado: espacio protegido")
    return tr("Sin nota: {motivo}", motivo=motivo_del_modelo(motivo))


# ---------------- España ----------------

def _texto_provincia_sin_nota(motivos):
    """«Sin nota» de una provincia con el porqué: cuántos de sus municipios fallan cada requisito del CPD."""
    if not motivos:
        return tr("Sin nota: ningún municipio cumple los requisitos del CPD")
    total = dict(motivos).get("_total", 0)
    desglose = ", ".join(f"{tr(nombre)}: {n}" for nombre, n in motivos if nombre != "_total")
    return tr("Sin nota: ningún municipio cumple los requisitos del CPD ({desglose}; {total} municipios)",
              desglose=desglose, total=total)


def _datos_provincias(poligonos, ranking, estilo, elegida, motivos=None):
    tabla = poligonos.merge(ranking, on="codigo_provincia", how="left")
    # En España, cada provincia con el color de su clase. Con una provincia elegida, todas en gris: el
    # resto solo sitúa, y en la elegida van encima sus municipios (el gris tapa los terrenos que no son
    # de ningún municipio, como las comunidades de tierra, que si no se verían como agujeros). La mejor, con el
    # amarillo más fuerte
    mejor = ranking.iloc[0]["codigo_provincia"]
    # Una provincia sin ningún municipio con nota (con el modelo de Olalla, p. ej. Ceuta y Melilla, que no
    # tienen datos de energía) no está en el ranking: se pinta en gris y se dice por qué, sin inventar nota
    sin_nota = tabla["nota"].isna()
    nombres = c.cargar_municipios().drop_duplicates("codigo_provincia").set_index("codigo_provincia")["provincia"]
    color = [(estilo.color_relleno(n, apto=not vacia, oro=codigo == mejor) if elegida is None else
              list(estilo.paleta.zocalo if codigo == elegida else estilo.paleta.vecina))
             for n, codigo, vacia in zip(tabla["nota"], tabla["codigo_provincia"], sin_nota)]
    return tabla.assign(
        color=color,
        titulo=tabla["provincia"].fillna(tabla["codigo_provincia"].map(nombres)),
        linea1=[_texto_provincia_sin_nota((motivos or {}).get(codigo)) if vacia else
                tr("Nota {nota} · {clase}", nota=_texto_nota(n), clase=tr(c.Semaforo[s].etiqueta))
                for n, s, vacia, codigo in zip(tabla["nota"], tabla["semaforo"], sin_nota, tabla["codigo_provincia"])],
        linea2=(tr("Mejor sitio: ") + tabla["municipio_recomendado"]).fillna(""))


def capa_provincias(poligonos, ranking, estilo, elegida, motivos=None):
    datos = _datos_provincias(poligonos, ranking, estilo, elegida, motivos)
    columnas = ["codigo_provincia", "contorno", "color", "titulo", "linea1", "linea2"]
    return pdk.Layer("PolygonLayer", data=datos[columnas], id=estado.id_capa(Capa.PROVINCIAS.value),
                     get_polygon="contorno", stroked=True, line_width_min_pixels=1.5 if elegida is None else 1,
                     get_fill_color="color", pickable=True, get_line_color=list(estilo.paleta.linea_provincia),
                     auto_highlight=elegida is None,       # con una provincia abierta, las demás no se iluminan
                     highlight_color=[255, 255, 255, 70],
                     transitions={"getFillColor": {"duration": 350}})   # al abrir o cerrar una provincia, el color se funde


# Nombres cortos para que quepan dentro de la provincia (los bilingües, con su forma en castellano)
NOMBRE_CORTO = {"València/Valencia": "Valencia", "Alacant/Alicante": "Alicante", "Castelló/Castellón": "Castellón",
                "Araba/Álava": "Álava", "Santa Cruz de Tenerife": "S. C. de Tenerife", "Illes Balears": "Baleares"}
# España entera (con Canarias en su recuadro, Ceuta y Melilla) en el hueco libre de la pantalla: a la
# izquierda la tarjeta y arriba la barra. Aire (px) alrededor para los rótulos (arriba, derecha, abajo, izquierda)
TARJETA_ESPANA_PX, BARRA_PX = 400, 75
AIRE_ESPANA_PX = (26, 22, 34, 22)
ZOOM_ESPANA = (4.6, 6.4)            # ni diminuta en una pantalla pequeña ni enorme en una grande
# Rótulo de cada provincia: letra (px) y desplazamiento vertical (px) del nombre y de la nota. Las
# provincias pequeñas (País Vasco, Ceuta y Melilla) llevan letra más pequeña para que no se pisen
ROTULO_NORMAL = {"nombre": (11, -9), "nota": (16, 8)}
ROTULO_PEQUENO = {"nombre": (9, -6), "nota": (12, 5)}
PEQUENA_KM2 = 3_500
# Opacidad del nombre y de la nota según la clase (muy, reservas, poco): las letras de lo flojo también se
# apagan, y el nombre va algo más suave que la nota (la nota es el dato)
ALFA_ROTULO = {"nombre": (215, 190, 150), "nota": (255, 220, 175)}
BRILLO_MEJOR = ((16, 34), (8, 90))      # (ancho en px, opacidad) de los dos bordes del brillo del n.º 1
INSIGNIA_PX = -30                       # la insignia «N.º 1», encima del nombre de la mejor provincia
# Los rótulos van en píxeles: con España más pequeña (pantallas bajas) se amontonaban. Se escalan con el zoom
# respecto al de una pantalla de 1600 × 900, dentro de unos límites para que se sigan leyendo
ZOOM_REFERENCIA, ESCALA_ROTULOS = 5.6, (0.75, 1.15)
# Halo claro y fino alrededor de los nombres y notas: la tinta es oscura (los colores del mapa son claros) y
# en la costa el rótulo a veces se sale de tierra
HALO_ROTULO, COLOR_HALO_ROTULO = 3, [255, 255, 255, 150]
# Los que caen fuera de tierra (Ceuta y Melilla, diminutas, y Canarias, con islas pequeñas en su recuadro) van
# con la tinta del texto y su halo: con tinta oscura y halo claro, sobre el fondo oscuro se veían letras huecas
FUERA_DE_TIERRA = {*c.PROVINCIAS_CANARIAS, "51", "52"}
MARGEN_RECUADRO = (0.3, 0.45)           # grados entre las islas y el marco: a los lados y abajo, y arriba (el título)
RADIO_ESQUINA = 0.22                    # grados de longitud del redondeo de las esquinas del recuadro
# Rótulos muy tenues de lo que rodea a España (no hay mapa base): solo para orientarse
PAISES = (("PORTUGAL", -8.05, 39.75), ("FRANCIA", 1.2, 43.45))
MARES = (("Mar Mediterráneo", 4.4, 38.5), ("Mar Cantábrico", -4.6, 44.0))
ESPACIO_FINO = "\u2009"                 # entre las letras de los países (TextLayer no tiene espaciado de letras)
SIN_ANCLA = {k: v for k, v in TEXTO.items() if k not in ("get_text_anchor", "get_alignment_baseline")}


def escala_rotulos(zoom):
    """Tamaño de los rótulos respecto al normal según el zoom de la cámara (más pequeños si España sale pequeña)."""
    return min(max(2 ** (zoom - ZOOM_REFERENCIA), ESCALA_ROTULOS[0]), ESCALA_ROTULOS[1])


def capas_sin_notas(poligonos, puntos, nombres, estilo, escala=1.0):
    """Modo Real con los modelos sin conectar: España en gris, con el nombre de cada provincia y sin ninguna
    nota (no se inventa nada hasta que lo digan los modelos)."""
    p = estilo.paleta
    relleno = pdk.Layer("PolygonLayer", data=poligonos[["contorno"]], id="provincias_sin_notas", get_polygon="contorno",
                        get_fill_color=[*p.descartado, 255], stroked=True, get_line_color=list(p.linea_provincia),
                        line_width_min_pixels=1.5)
    tabla = nombres.merge(puntos, on="codigo_provincia")
    datos_rotulos = pd.DataFrame({"posicion_mapa": [[lo, la] for lo, la in zip(tabla["longitud"], tabla["latitud"])],
                                  "texto": [NOMBRE_CORTO.get(n, n) for n in tabla["provincia"]]})
    rotulos = pdk.Layer("TextLayer", data=datos_rotulos, id="rotulo_nombre", get_position="posicion_mapa",
                        get_text="texto", get_size=round(ROTULO_NORMAL["nombre"][0] * escala, 1),
                        get_color=[*tinta_sobre(p.descartado), 190], font_weight=600, **TEXTO)
    return [relleno, rotulos]


def capas_nombres(ranking, puntos, estilo, escala=1.0):
    """Nombre de cada provincia y, debajo y más grande, su nota (el dato que importa), en tinta oscura
    sobre los colores claros (con un halo claro) y en blanco sobre los oscuros."""
    tabla = ranking.merge(puntos, on="codigo_provincia", suffixes=("", "_etiqueta"))
    pequena = (tabla["km2"] < PEQUENA_KM2) & ~tabla["codigo_provincia"].isin(c.PROVINCIAS_CANARIAS)
    mejor = ranking.iloc[0]["codigo_provincia"]
    tinta = [tinta_sobre(estilo.color_relleno(n, oro=codigo == mejor)[:3])
             for n, codigo in zip(tabla["nota"], tabla["codigo_provincia"])]
    clase = [0 if n >= UMBRAL_MUY else 1 if n >= UMBRAL_RESERVAS else 2 for n in tabla["nota"]]
    base = pd.DataFrame({"posicion_mapa": [[lo, la] for lo, la in
                                           zip(tabla["longitud_etiqueta"], tabla["latitud_etiqueta"])]})
    # Peso 600 (no 500): deck.gl guarda 3 juegos de letras (600, 700 y la cursiva de los mares); con un
    # cuarto, los regeneraba en cada clic
    partes = (("nombre", [NOMBRE_CORTO.get(p, p) for p in tabla["provincia"]], 600),
              ("nota", [_texto_nota(n) for n in tabla["nota"]], 700))
    fuera = tabla["codigo_provincia"].isin(FUERA_DE_TIERRA).tolist()
    tinta = [estilo.paleta.etiqueta_texto if f else t for t, f in zip(tinta, fuera)]
    capas = []
    for parte, textos, peso in partes:
        medidas = [(ROTULO_PEQUENO if p else ROTULO_NORMAL)[parte] for p in pequena]
        color = [[*t, ALFA_ROTULO[parte][k]] for t, k in zip(tinta, clase)]
        datos = base.assign(texto=textos, color=color, tamano=[round(m[0] * escala, 1) for m in medidas],
                            desplazamiento=[[0, round(m[1] * escala, 1)] for m in medidas], fuera=fuera)
        for sufijo, filas, halo in (("", ~datos["fuera"], COLOR_HALO_ROTULO), ("_fuera", datos["fuera"], list(estilo.paleta.halo))):
            capas.append(pdk.Layer("TextLayer", data=datos[filas].drop(columns="fuera"), id=f"rotulo_{parte}{sufijo}",
                                   get_position="posicion_mapa", get_text="texto", get_size="tamano", get_color="color",
                                   get_pixel_offset="desplazamiento", font_weight=peso,
                                   outline_width=HALO_ROTULO, outline_color=halo, **TEXTO))
    return capas


def _contorno_mejor(poligonos, ranking):
    return poligonos[poligonos["codigo_provincia"] == ranking.iloc[0]["codigo_provincia"]][["contorno"]]


def capas_brillo_mejor(poligonos, ranking, estilo):
    """Brillo amarillo alrededor de la provincia número 1 (va debajo de los nombres, para no taparlos): dos
    bordes anchos y transparentes (más barato que un desenfoque); la mitad de fuera cae sobre las vecinas
    y parece que la provincia se ilumina."""
    return [pdk.Layer("PolygonLayer", data=_contorno_mejor(poligonos, ranking), id=f"mejor_brillo_{ancho}",
                      get_polygon="contorno", filled=False, stroked=True,
                      get_line_color=[*estilo.paleta.torre_mejor, alfa], line_width_min_pixels=ancho)
            for ancho, alfa in BRILLO_MEJOR]


def capas_mejor(poligonos, ranking, puntos, estilo, escala=1.0):
    """La provincia número 1 (ya con el amarillo más fuerte y su brillo): el borde marcado y una insignia
    «N.º 1» encima de su nombre."""
    p = estilo.paleta
    mejor = ranking.iloc[0]["codigo_provincia"]
    contorno = _contorno_mejor(poligonos, ranking)
    borde = pdk.Layer("PolygonLayer", data=contorno, id="mejor_borde", get_polygon="contorno", filled=False,
                      stroked=True, get_line_color=list(p.contorno_mejor), line_width_min_pixels=2.5)
    punto = puntos[puntos["codigo_provincia"] == mejor].iloc[0]
    datos = pd.DataFrame([{"posicion_mapa": [punto["longitud"], punto["latitud"]], "texto": "N.º 1"}])
    insignia = pdk.Layer("TextLayer", data=datos, id="mejor_insignia", get_position="posicion_mapa", get_text="texto",
                         get_size=11, get_color=[*p.torre_mejor, 255], get_pixel_offset=[0, round(INSIGNIA_PX * escala, 1)],
                         font_weight=700, background=True, get_background_color=list(p.etiqueta_fondo),
                         get_border_color=[*p.torre_mejor, 200], get_border_width=1,
                         background_padding=[7, 3, 7, 3], **TEXTO)
    return [borde, insignia]


def _rectangulo_redondeado(oeste, sur, este, norte):
    """Contorno [[lon, lat], ...] de un rectángulo con las esquinas redondeadas (en latitud el radio se
    encoge con el coseno, para que en el mapa la esquina se vea redonda y no ovalada)."""
    radio_lon = RADIO_ESQUINA
    radio_lat = RADIO_ESQUINA * math.cos(math.radians((sur + norte) / 2))
    centros = ((este - radio_lon, norte - radio_lat, 0), (oeste + radio_lon, norte - radio_lat, 90),
               (oeste + radio_lon, sur + radio_lat, 180), (este - radio_lon, sur + radio_lat, 270))
    return [[round(x + radio_lon * math.cos(math.radians(inicio + paso)), 4),
             round(y + radio_lat * math.sin(math.radians(inicio + paso)), 4)]
            for x, y, inicio in centros for paso in range(0, 91, 15)]


def capas_recuadro_canarias(poligonos, estilo):
    """Recuadro de Canarias (como en los mapas de España), con un fondo tenue y su título."""
    p = estilo.paleta
    islas = [punto for contorno in poligonos[poligonos["codigo_provincia"].isin(c.PROVINCIAS_CANARIAS)]["contorno"]
             for anillo in contorno for punto in anillo]
    lados, arriba = MARGEN_RECUADRO
    oeste, este = min(lo for lo, _ in islas) - lados, max(lo for lo, _ in islas) + lados
    sur, norte = min(la for _, la in islas) - lados, max(la for _, la in islas) + arriba
    marco = pdk.Layer("PolygonLayer", data=pd.DataFrame([{"contorno": _rectangulo_redondeado(oeste, sur, este, norte)}]),
                      id="recuadro_canarias", get_polygon="contorno", get_fill_color=list(p.recuadro), stroked=True,
                      get_line_color=list(p.linea_recuadro), line_width_min_pixels=1)
    titulo = pd.DataFrame([{"posicion_mapa": [oeste + lados, norte - 0.1], "texto": "Islas Canarias"}])
    rotulo = pdk.Layer("TextLayer", data=titulo, id="titulo_canarias", get_position="posicion_mapa", get_text="texto",
                       get_size=11, get_color=[*p.rotulo[:3], 210], get_text_anchor="'start'",
                       get_alignment_baseline="'top'", font_weight=600, **SIN_ANCLA)
    return [marco, rotulo]


def capas_geografia(estilo):
    """Portugal, Francia y los mares, escritos muy tenues: con el fondo vacío ayudan a situarse."""
    color = list(estilo.paleta.rotulo)
    paises = pd.DataFrame([{"posicion_mapa": [lo, la], "texto": ESPACIO_FINO.join(n)} for n, lo, la in PAISES])
    mares = pd.DataFrame([{"posicion_mapa": [lo, la], "texto": n} for n, lo, la in MARES])
    sin_fuente = {k: v for k, v in TEXTO.items() if k != "font_family"}
    # La cursiva entra por el peso: deck.gl escribe «peso tamaño familia» en la fuente del canvas
    return [pdk.Layer("TextLayer", data=paises, id="paises", get_position="posicion_mapa", get_text="texto",
                      get_size=10, get_color=color, font_weight=600, **TEXTO),
            pdk.Layer("TextLayer", data=mares, id="mares", get_position="posicion_mapa", get_text="texto",
                      get_size=15, get_color=color, font_family="'Instrument Serif, Georgia, serif'",
                      font_weight="'italic 400'", **sin_fuente)]


# ---------------- Provincia elegida ----------------
# Plana y desde arriba, como el mapa de España (en 3D las alturas parecidas no se distinguían)

PUEBLOS = 5                         # pueblos con más habitantes que se escriben en el mapa
SEPARACION_PUEBLOS = 0.14           # mínimo entre dos rótulos de pueblo: esta parte de la diagonal de la provincia
RADIO_PUESTO_PX = (13, 11)          # círculo numerado del n.º 1 y de los demás
HALO_PUESTO_PX = 3                  # anillo oscuro (o claro) alrededor: separa el marcador del color de debajo
RAYAS_PX = 9                        # lado en pantalla de la baldosa de rayas de los espacios protegidos
BALDOSA_PX = 16                     # lado de la baldosa en la imagen
ALFA_BORDE_MUNICIPIO = 150          # bordes de municipio suaves: se leen las zonas, no una red
METROS_POR_PIXEL_ZOOM_0 = 156_543.03   # en el ecuador, con zoom 0 (Web Mercator)
HALO = 7                            # contorno de las letras (en píxeles del atlas SDF, que es de 64 px)


def _miles(numero):
    return _texto_nota(int(numero), 0)


def _y_mercator(lat):
    return math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))


def _lat_mercator(y):
    return math.degrees(2 * math.atan(math.exp(y)) - math.pi / 2)


def capa_vecinas(ranking, puntos, elegida, estilo):
    """Los nombres de las demás provincias, muy tenues, para saber qué hay alrededor (se pueden pulsar
    para ir a ellas: la provincia de debajo es pulsable)."""
    tabla = ranking[ranking["codigo_provincia"] != elegida].merge(puntos, on="codigo_provincia",
                                                                   suffixes=("", "_etiqueta"))
    datos = pd.DataFrame({
        "posicion_mapa": [[lo, la] for lo, la in zip(tabla["longitud_etiqueta"], tabla["latitud_etiqueta"])],
        "texto": [ESPACIO_FINO.join(NOMBRE_CORTO.get(p, p).upper()) for p in tabla["provincia"]]})
    return pdk.Layer("TextLayer", data=datos, id="vecinas", get_position="posicion_mapa", get_text="texto",
                     get_size=10, get_color=list(estilo.paleta.rotulo), font_weight=600, **TEXTO)


def _capa_municipios(tabla, contornos, estilo):
    """Los municipios, planos, con el color de su nota (el mismo degradado que las provincias en España)."""
    columnas_tabla = ["codigo_ine", "municipio", "nota", "apto", "ranking"]
    if "motivo_descarte" in tabla:
        columnas_tabla.append("motivo_descarte")
    datos = contornos.merge(tabla[columnas_tabla], on="codigo_ine")
    motivos = datos["motivo_descarte"] if "motivo_descarte" in datos else [None] * len(datos)
    datos = datos.assign(
        color=[estilo.color_relleno(n, a) for n, a in zip(datos["nota"], datos["apto"])],
        titulo=datos["municipio"],
        linea1=[tr("Nota {nota} · {clase}", nota=_texto_nota(n), clase=tr(c.Semaforo.de_nota(n).etiqueta))
                if a else _texto_descarte(m)
                for n, a, m in zip(datos["nota"], datos["apto"], motivos)],
        linea2=[tr("Puesto {puesto} de España · pulsa para verlo", puesto=_miles(r))
                if a else tr("Pulsa para verlo en la tarjeta")
                for r, a in zip(datos["ranking"], datos["apto"])])
    columnas = ["codigo_ine", "contorno", "color", "titulo", "linea1", "linea2"]
    return pdk.Layer("PolygonLayer", data=datos[columnas], id=estado.id_capa(Capa.MUNICIPIOS.value),
                     get_polygon="contorno", get_fill_color="color", stroked=True,
                     get_line_color=[*estilo.paleta.linea_provincia[:3], ALFA_BORDE_MUNICIPIO],
                     line_width_min_pixels=0.5, pickable=True,
                     auto_highlight=True, highlight_color=[255, 255, 255, 80],
                     transitions={"getFillColor": {"duration": 350}})


@lru_cache(maxsize=1)
def _baldosa_rayas():
    """Imagen (PNG como «data:») de una baldosa con rayas a 45° que encajan al repetirse; se usa de
    máscara, así que las rayas salen del color que se pida."""
    baldosa = Image.new("RGBA", (BALDOSA_PX, BALDOSA_PX), (0, 0, 0, 0))
    dibujo = ImageDraw.Draw(baldosa)
    for desplazamiento in (-BALDOSA_PX, 0, BALDOSA_PX):
        dibujo.line([(desplazamiento, BALDOSA_PX), (desplazamiento + BALDOSA_PX, 0)], fill=(255, 255, 255, 255), width=3)
    salida = io.BytesIO()
    baldosa.save(salida, format="PNG")
    return "data:image/png;base64," + base64.b64encode(salida.getvalue()).decode()


def _capa_rayas(tabla, contornos, caja, estilo, hueco):
    """Rayas encima de los municipios descartados (espacio protegido), como en los mapas de verdad. La
    escala de la baldosa va en metros: se calcula para que mida RAYAS_PX en pantalla con el zoom del encuadre."""
    descartados = contornos[contornos["codigo_ine"].isin(tabla.loc[~tabla["apto"], "codigo_ine"])]
    metros_por_pixel = METROS_POR_PIXEL_ZOOM_0 * math.cos(math.radians((caja[1] + caja[3]) / 2)) / 2 ** _zoom(caja, hueco)
    return pdk.Layer("PolygonLayer", data=descartados[["contorno"]], id="rayas", get_polygon="contorno", stroked=False,
                     get_fill_color=list(estilo.paleta.rayas),
                     extensions=[{"@@type": "FillStyleExtension", "pattern": True}],
                     fill_pattern_atlas=pdk.types.String(_baldosa_rayas()),
                     fill_pattern_mapping={"rayas": {"x": 0, "y": 0, "width": BALDOSA_PX, "height": BALDOSA_PX, "mask": True}},
                     get_fill_pattern="'rayas'", get_fill_pattern_scale=RAYAS_PX * metros_por_pixel / BALDOSA_PX,
                     fill_pattern_mask=True)


@st.cache_data(show_spinner=False, max_entries=2)
def _imagen_sombra(alfa):
    """PNG (como «data:») con la silueta de España desenfocada, en Mercator como el mapa."""
    oeste, sur, este, norte = CAJA_SOMBRA
    escala = SOMBRA_ANCHO_PX / math.radians(este - oeste)
    alto = round((_y_mercator(norte) - _y_mercator(sur)) * escala)
    mascara = Image.new("L", (SOMBRA_ANCHO_PX, alto), 0)
    dibujo = ImageDraw.Draw(mascara)
    for contorno in fuente.poligonos_provincias(recuadro=True)["contorno"]:
        dibujo.polygon([((math.radians(lo) - math.radians(oeste)) * escala,
                         (_y_mercator(norte) - _y_mercator(la - SOMBRA_CAIDA_GRADOS)) * escala) for lo, la in contorno[0]],
                       fill=alfa)
    mascara = mascara.filter(ImageFilter.GaussianBlur(SOMBRA_DESENFOQUE_PX))
    imagen = Image.merge("LA", (Image.new("L", mascara.size, 0), mascara))
    salida = io.BytesIO()
    imagen.save(salida, format="PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(salida.getvalue()).decode()


def capa_sombra(estilo):
    """Sombra suave bajo España: una imagen fija, no cuesta nada al mover el ratón ni el mapa."""
    return pdk.Layer("BitmapLayer", data=None, id="sombra",
                     image=pdk.types.String(_imagen_sombra(estilo.paleta.alfa_sombra_mapa)), bounds=list(CAJA_SOMBRA))


def _borde(datos, ident, estilo, ancho_px):
    return pdk.Layer("PolygonLayer", data=datos[["contorno"]], id=ident, get_polygon="contorno", filled=False,
                     stroked=True, get_line_color=list(estilo.paleta.contorno_mejor), line_width_min_pixels=ancho_px)


def _pueblos(tabla, ocupados):
    """Los pueblos con más habitantes, sin que sus rótulos se pisen entre sí ni con los sitios numerados."""
    coseno = math.cos(math.radians(tabla["latitud"].mean()))

    def distancia(a, b):
        return math.hypot((a[0] - b[0]) * coseno, a[1] - b[1])

    diagonal = distancia((tabla["longitud"].min(), tabla["latitud"].min()), (tabla["longitud"].max(), tabla["latitud"].max()))
    minima = SEPARACION_PUEBLOS * diagonal
    puestos, elegidos = list(ocupados), []
    for _, m in tabla.sort_values("poblacion", ascending=False).iterrows():
        punto = (m["longitud"], m["latitud"])
        if all(distancia(punto, otro) > minima for otro in puestos):
            elegidos.append(m)
            puestos.append(punto)
        if len(elegidos) == PUEBLOS:
            break
    return pd.DataFrame(elegidos)


def _capas_pueblos(tabla, ocupados, estilo):
    """Punto y nombre de los pueblos con más habitantes (con halo, para leerse sobre cualquier color)."""
    p = estilo.paleta
    pueblos = _pueblos(tabla, ocupados)
    if pueblos.empty:
        return []
    datos = pd.DataFrame({"posicion_mapa": [[lo, la] for lo, la in zip(pueblos["longitud"], pueblos["latitud"])],
                          "texto": pueblos["municipio"].tolist()})
    puntos = pdk.Layer("ScatterplotLayer", data=datos, id="pueblos_punto", get_position="posicion_mapa", get_radius=1,
                       radius_min_pixels=3.5, radius_max_pixels=3.5, get_fill_color=[*p.etiqueta_texto, 255],
                       stroked=True, get_line_color=list(p.halo), line_width_min_pixels=1.5, parameters=ENCIMA)
    nombres = pdk.Layer("TextLayer", data=datos, id="pueblos", get_position="posicion_mapa", get_text="texto",
                        get_size=12, get_color=[*p.etiqueta_texto, 255], get_pixel_offset=[9, 0],
                        get_text_anchor="'start'", get_alignment_baseline="'center'", font_weight=600,
                        outline_width=HALO, outline_color=list(p.halo), **SIN_ANCLA)
    return [puntos, nombres]


def _capas_puestos(top, estilo):
    """Los mejores sitios, numerados como en la tarjeta (el n.º 1, más grande y con el borde dorado)."""
    p = estilo.paleta
    numeros = list(range(1, len(top) + 1))
    datos = pd.DataFrame({
        "codigo_ine": top["codigo_ine"].tolist(),
        "posicion_mapa": [[lo, la] for lo, la in zip(top["longitud"], top["latitud"])],
        "numero": [str(i) for i in numeros],
        "radio": [RADIO_PUESTO_PX[0] if i == 1 else RADIO_PUESTO_PX[1] for i in numeros],
        # El n.º 1, como la insignia «N.º 1» de España: disco oscuro (claro en modo claro) con aro y
        # número dorados, que destaca sobre cualquier color; los demás, disco claro y número oscuro
        "relleno": [[*(p.etiqueta_fondo[:3] if i == 1 else p.etiqueta_texto), 255] for i in numeros],
        "tinta": [[*(p.torre_mejor if i == 1 else tinta_sobre(p.etiqueta_texto)), 255] for i in numeros],
        "aro": [[*(p.torre_mejor if i == 1 else p.halo[:3]), 255] for i in numeros],
        "titulo": [f"{i}. {m}" for i, m in zip(numeros, top["municipio"])],
        "linea1": [tr("Nota {nota} · puesto {puesto} de España", nota=_texto_nota(n), puesto=_miles(r))
                   for n, r in zip(top["nota"], top["ranking"])],
        "linea2": tr("Pulsa para verlo en la tarjeta")})
    circulos = pdk.Layer("ScatterplotLayer", data=datos, id=estado.id_capa("puestos"), get_position="posicion_mapa",
                         get_radius="radio", radius_units="'pixels'", get_fill_color="relleno",
                         stroked=True, get_line_color="aro", line_width_min_pixels=HALO_PUESTO_PX, pickable=True,
                         auto_highlight=True, highlight_color=[255, 255, 255, 60], parameters=ENCIMA)
    textos = pdk.Layer("TextLayer", data=datos[["posicion_mapa", "numero", "tinta"]], id="numeros_puestos",
                       get_position="posicion_mapa", get_text="numero", get_size=12,
                       get_color="tinta", font_weight=700, **TEXTO)
    return [circulos, textos]


def _capas_elegido(fila, numero, estilo):
    """Nombre y nota del municipio que se ve en la tarjeta, encima de su número (o de un anillo, si no
    es de los mejores)."""
    p = estilo.paleta
    datos = pd.DataFrame([{"posicion_mapa": [fila["longitud"], fila["latitud"]],
                           "texto": f"{fila['municipio']}   {_texto_nota(fila['nota'])}"}])
    capas = []
    if numero is None:
        capas.append(pdk.Layer("ScatterplotLayer", data=datos, id="anillo", get_position="posicion_mapa", get_radius=9,
                               radius_units="'pixels'", filled=False, stroked=True,
                               get_line_color=list(p.contorno_mejor), line_width_min_pixels=2.5, parameters=ENCIMA))
    arriba = -(RADIO_PUESTO_PX[0 if numero == 1 else 1] + 17) if numero else -24
    borde = [*p.torre_mejor, 220] if numero == 1 else [*p.etiqueta_texto, 90]
    capas.append(pdk.Layer("TextLayer", data=datos, id="nombre", get_position="posicion_mapa", get_text="texto",
                           get_size=13, get_color=list(p.etiqueta_texto), get_pixel_offset=[0, arriba],
                           font_weight=600, background=True, get_background_color=list(p.etiqueta_fondo),
                           get_border_color=borde, get_border_width=1, background_padding=[9, 5, 9, 5], **TEXTO))
    return capas


def _recomendado(aptos):
    """Código INE del sitio recomendado de la provincia: el de mejor nota con suelo industrial registrado (la misma
    regla que modelos_reales.ranking_provincias); si ninguno tiene suelo, el de mejor nota. None si no hay aptos."""
    if aptos.empty:
        return None
    if "superficie_industrial_ha" in aptos:
        con_suelo = aptos[aptos["superficie_industrial_ha"].fillna(0) > 0]
        if not con_suelo.empty:
            aptos = con_suelo
    return aptos.sort_values("nota", ascending=False).iloc[0]["codigo_ine"]


def _capa_recomendado(contornos, recomendado, estilo):
    """El municipio recomendado, relleno en amarillo (dorado) para que se vea de un vistazo en el mapa."""
    datos = contornos[contornos["codigo_ine"] == recomendado][["contorno"]]
    return pdk.Layer("PolygonLayer", data=datos, id="recomendado", get_polygon="contorno", stroked=True,
                     get_fill_color=[*estilo.paleta.torre_mejor[:3], 190], get_line_color=[*estilo.paleta.torre_mejor[:3], 255],
                     line_width_min_pixels=2, pickable=False)


def capas_provincia(tabla, contornos, contorno_provincia, fila, estilo, cuantos, hueco):
    """Todo lo de la provincia elegida: municipios, contornos, pueblos, mejores sitios y el elegido."""
    aptos = tabla[tabla["apto"]]
    recomendado = _recomendado(aptos)
    # El sitio recomendado (mejor nota con suelo industrial) va el primero: es el n.º 1 dorado del mapa
    top = pd.concat([aptos[aptos["codigo_ine"] == recomendado],
                     aptos[aptos["codigo_ine"] != recomendado]]).head(cuantos) if recomendado else aptos.head(cuantos)
    numero_de = dict(zip(top["codigo_ine"], range(1, len(top) + 1)))
    ocupados = list(zip(top["longitud"], top["latitud"])) + [(fila["longitud"], fila["latitud"])]
    elegido = contornos[contornos["codigo_ine"] == fila["codigo_ine"]]
    return [_capa_municipios(tabla, contornos, estilo), _capa_recomendado(contornos, recomendado, estilo),
            _capa_rayas(tabla, contornos, _caja(contornos), estilo, hueco),
            _borde(contorno_provincia, "borde_provincia", estilo, 2),
            _borde(elegido, "borde_elegido", estilo, 2.5), *_capas_pueblos(tabla, ocupados, estilo),
            *_capas_puestos(top, estilo), *_capas_elegido(fila, numero_de.get(fila["codigo_ine"]), estilo)]


ALREDEDOR = 1.0                     # con una provincia abierta, las demás se dibujan hasta esta distancia (en veces su tamaño)
ALREDEDOR_MINIMO_GRADOS = 0.6


def provincias_alrededor(poligonos, contornos):
    """Solo las provincias que caen en pantalla (y algo más) alrededor de la elegida: mandar las 52 al
    navegador en cada clic pesaba el doble y no se ven."""
    oeste, sur, este, norte = _caja(contornos)
    margen_lon = max((este - oeste) * ALREDEDOR, ALREDEDOR_MINIMO_GRADOS)
    margen_lat = max((norte - sur) * ALREDEDOR, ALREDEDOR_MINIMO_GRADOS)
    return poligonos[(poligonos["este"] >= oeste - margen_lon) & (poligonos["oeste"] <= este + margen_lon)
                     & (poligonos["norte"] >= sur - margen_lat) & (poligonos["sur"] <= norte + margen_lat)]


def _caja(contornos):
    """(oeste, sur, este, norte) de los contornos."""
    puntos = [punto for contorno in contornos["contorno"] for anillo in contorno for punto in anillo]
    return (min(lo for lo, _ in puntos), min(la for _, la in puntos),
            max(lo for lo, _ in puntos), max(la for _, la in puntos))


def hueco_provincia(ancho, alto):
    """(ancho, alto) en px que queda libre para la provincia en una ventana de ese tamaño."""
    return max(ancho - OCUPADO_PROVINCIA_PX[0], 300), max(alto - OCUPADO_PROVINCIA_PX[1], 250)


def _zoom(caja, hueco):
    """Zoom con el que la caja cabe entera en el hueco que deja la tarjeta (en Mercator, como el mapa)."""
    oeste, sur, este, norte = caja
    ancho = (este - oeste) * MARGEN_ENCUADRE
    alto = math.degrees(_y_mercator(norte) - _y_mercator(sur)) * MARGEN_ENCUADRE
    return min(math.log2(min(hueco[0] / max(ancho, 0.01), hueco[1] / max(alto, 0.01)) * 360 / 512), ZOOM_MAXIMO)


def vista_espana(poligonos, ancho, alto):
    """Cámara plana sobre España entera, lo más grande que quepa en el hueco libre de una ventana de ese
    tamaño (antes iba con un zoom fijo para 1600 × 900: en pantallas más bajas se cortaba Canarias y
    Melilla, y el norte quedaba bajo la barra)."""
    oeste, sur = poligonos["oeste"].min(), poligonos["sur"].min() - MARGEN_RECUADRO[0]   # el marco de Canarias
    este, norte = poligonos["este"].max(), poligonos["norte"].max()
    aire_arriba, aire_derecha, aire_abajo, aire_izquierda = AIRE_ESPANA_PX
    x0, x1 = TARJETA_ESPANA_PX + aire_izquierda, ancho - aire_derecha
    y0, y1 = BARRA_PX + aire_arriba, alto - aire_abajo
    ancho_mundo = min((x1 - x0) / (este - oeste) * 360,
                      (y1 - y0) / (_y_mercator(norte) - _y_mercator(sur)) * 2 * math.pi)  # px de la vuelta al mundo
    zoom = min(max(math.log2(max(ancho_mundo, 1) / 512), ZOOM_ESPANA[0]), ZOOM_ESPANA[1])
    pixeles = 512 * 2 ** zoom
    desvio_x, desvio_y = (x0 + x1) / 2 - ancho / 2, (y0 + y1) / 2 - alto / 2     # centro del hueco - centro de la pantalla
    longitud = (oeste + este) / 2 - desvio_x * 360 / pixeles
    latitud = _lat_mercator((_y_mercator(sur) + _y_mercator(norte)) / 2 + desvio_y * 2 * math.pi / pixeles)
    return pdk.ViewState(latitude=latitud, longitude=longitud, zoom=zoom, pitch=0, bearing=0,
                         transition_duration=VUELO_MS)


def encuadre_provincia(contornos, hueco):
    """Cámara plana sobre la provincia, entera y centrada en el hueco que deja la tarjeta."""
    oeste, sur, este, norte = caja = _caja(contornos)
    zoom = _zoom(caja, hueco)
    pixeles = 512 * 2 ** zoom                       # píxeles que mide la vuelta al mundo con ese zoom
    longitud = (oeste + este) / 2 - CENTRO_HUECO_PX[0] * 360 / pixeles
    latitud = _lat_mercator((_y_mercator(sur) + _y_mercator(norte)) / 2 + CENTRO_HUECO_PX[1] * 2 * math.pi / pixeles)
    return pdk.ViewState(latitude=latitud, longitude=longitud, zoom=zoom, pitch=0, bearing=0,
                         transition_duration=VUELO_MS)           # la cámara vuela hasta la provincia


# ---------------- Deck ----------------

def tooltip(estilo):
    p = estilo.paleta
    css = {"backgroundColor": p.panel_solido, "color": p.texto, "border": f"1px solid {p.borde_fuerte}",
           "borderRadius": "10px", "padding": "9px 12px", "fontFamily": "Inter, sans-serif", "fontSize": "12px",
           "boxShadow": "0 8px 24px rgba(0,0,0,0.25)"}
    html = ("<div style='font-weight:650;font-size:13px;margin-bottom:3px'>{titulo}</div>"
            "<div style='opacity:.85'>{linea1}</div><div style='opacity:.6'>{linea2}</div>")
    return {"html": html, "style": css}


def deck(capas, vista, estilo):
    # Sin proveedor: con uno, pydeck cambia el valor especial por su mapa por defecto
    return DeckCompacto(layers=capas, initial_view_state=vista, map_style=SIN_MAPA_BASE, map_provider=None,
                        views=[pdk.View("MapView", controller=CONTROLES)], tooltip=tooltip(estilo))
