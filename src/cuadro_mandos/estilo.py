"""Estilo visual de la versión D: paletas de los modos oscuro y claro y todo el CSS.

Dirección visual (inspirada en mapas editoriales de prensa y en herramientas profesionales de
selección de emplazamientos):
- La nota se pinta con viridis (morado → azul → verde → amarillo), la paleta estándar para datos
  ordenados: es perceptualmente uniforme (un punto de nota se ve igual de distinto en toda la
  escala), la leen las personas daltónicas y se entiende hasta en blanco y negro. Lo peor es morado
  oscuro y lo mejor amarillo brillante. Se descartó el semáforo (rojo y verde se confunden con el
  daltonismo más común) y el azul de un solo tono (no separaba bien notas parecidas).
- Dos tipografías: una serif para titulares y cifras grandes (Instrument Serif) y una sans para la
  interfaz (Inter). Números tabulares en todo lo que cambia.
- Pocas cajas encima del mapa: la marca, el titular y la lista van sobre un velo de color, sin panel.

Todo el aspecto sale de variables CSS (una paleta por modo), así que el botón de modo lo cambia al
instante.
"""
from base64 import b64encode
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

import streamlit as st


@dataclass(frozen=True)
class Paleta:
    fondo: str
    panel: str
    panel_solido: str
    borde: str
    borde_fuerte: str
    texto: str
    suave: str
    tenue: str
    acento: str
    acento_suave: str
    campo: str
    sombra: str
    velo: str              # velo de color sobre el mapa donde va texto sin panel
    velo_medio: str
    fondo_mapa: str        # degradado de fondo detrás del mapa (no hay mapa base: España flota)
    rampa: tuple           # ((nota, color), ...) de peor a mejor
    sentido_rampa: str     # cómo leer la rampa en la leyenda
    aura: tuple            # borde de las etiquetas del ranking
    torre: tuple           # torres del top 10
    torre_mejor: tuple     # el número 1: el amarillo más fuerte (su provincia, su brillo y su barra)
    linea_provincia: tuple
    punto: tuple           # punto del sitio recomendado
    punto_podio: tuple     # punto de los 3 mejores
    descartado: tuple      # municipios fuera de juego (espacio protegido): gris liso, debajo de las rayas
    suelo: tuple           # suelo de la provincia elegida
    suelo_espana: tuple    # suelo bajo las columnas de luz
    linea_suelo: tuple     # fronteras de provincia en ese suelo
    alfa_sombra_mapa: int  # opacidad de la sombra de España sobre el fondo (imagen ya desenfocada)
    recuadro: tuple        # relleno del recuadro de Canarias
    linea_recuadro: tuple  # su borde
    rotulo: tuple          # rótulos de países y mares (muy suaves: solo sirven para orientarse)
    contorno_mejor: tuple  # borde de la provincia número 1 (y, dentro de una provincia, de su contorno)
    vecina: tuple          # las demás provincias cuando hay una elegida (en gris: solo sitúan)
    halo: tuple            # contorno de las letras escritas sobre el mapa de colores
    rayas: tuple           # rayas sobre los municipios descartados (espacio protegido)
    zocalo: tuple          # suelo de la provincia elegida (se ve donde no hay municipio: comunidades de tierra)
    etiqueta_fondo: tuple  # etiquetas escritas sobre el mapa
    etiqueta_texto: tuple
    filtro_pista: str      # Streamlit pinta la barra del deslizador en azul: se corrige con un filtro


# Rampa de la nota: los colores de siempre (morado, turquesa y amarillo, de viridis, uno por clase del
# semáforo) en degradado: cuanto mejor la nota, más fuerte el color dentro de su clase (un 7 es crema y
# el 10, dorado intenso). Los mismos en oscuro y en claro: en oscuro, con colores más fuertes, el mapa
# se veía chillón (Pol: «quiero que en oscuro se vea igual que en claro»). Calculada en OKLCH (la luz y
# la viveza suben parejas) y pasada a sRGB. El lila (poco) va muy claro; el turquesa (reservas), más oscuro
# pero tranquilo (la mitad de vivo que el amarillo: si no, parecía lo más importante); y el amarillo, rico.
# Lila y turquesa se distinguen (ΔE 0,157; con daltonismo, 0,12).
RAMPA = ((0, "#f2edfc"), (4.99, "#efdfff"), (5, "#9ac4c1"), (6.99, "#83b8b5"),
         (7, "#f5cb75"), (8, "#f4bb4d"), (9, "#f0ac27"), (10, "#e2a800"))
ORO = (226, 168, 0)                       # el n.º 1: el final de la rampa
DESCARTADO, RAYAS = (208, 213, 221), (140, 148, 162, 230)   # espacio protegido: gris claro con rayas

OSCURO = Paleta(
    fondo="#070b14", panel="rgba(12, 17, 29, 0.94)", panel_solido="#0c111d",
    borde="rgba(255, 255, 255, 0.08)", borde_fuerte="rgba(255, 255, 255, 0.15)",
    texto="#eef1f7", suave="#9ba5b9", tenue="#5f6a80", acento="#5ec2bd", acento_suave="rgba(94, 194, 189, 0.14)",
    campo="rgba(255, 255, 255, 0.045)",
    sombra="0 1px 0 rgba(255,255,255,0.05) inset, 0 18px 40px rgba(0,0,0,0.45), 0 2px 8px rgba(0,0,0,0.3)",
    velo="rgba(7, 11, 20, 0.92)", velo_medio="rgba(7, 11, 20, 0.55)",
    fondo_mapa="radial-gradient(ellipse 60% 65% at 62% 52%, #0f1a2e 0%, #070b14 55%, #030509 100%)",
    rampa=RAMPA,
    sentido_rampa="amarillo = mejor", aura=(253, 231, 37), linea_provincia=(7, 11, 20, 255),
    torre=(232, 238, 246), torre_mejor=ORO,
    punto=(255, 255, 255), punto_podio=(255, 204, 102), descartado=DESCARTADO, suelo=(148, 163, 184, 30), suelo_espana=(10, 15, 27, 255),
    linea_suelo=(255, 255, 255, 26),
    alfa_sombra_mapa=150,
    recuadro=(255, 255, 255, 7), linea_recuadro=(255, 255, 255, 34), rotulo=(155, 165, 185, 120),
    contorno_mejor=(255, 255, 255, 235), vecina=(20, 26, 40, 255), halo=(7, 11, 20, 235),
    rayas=RAYAS,
    zocalo=(212, 217, 225, 255), etiqueta_fondo=(12, 17, 29, 238), etiqueta_texto=(238, 241, 247),
    filtro_pista="hue-rotate(-22deg) saturate(0.75)",
)
CLARO = Paleta(
    fondo="#eef1f5", panel="rgba(255, 255, 255, 0.95)", panel_solido="#ffffff",
    borde="rgba(15, 23, 42, 0.09)", borde_fuerte="rgba(15, 23, 42, 0.17)",
    texto="#0f172a", suave="#556074", tenue="#97a0b0", acento="#1f7f7a", acento_suave="rgba(31, 127, 122, 0.09)",
    campo="rgba(15, 23, 42, 0.035)",
    sombra="0 1px 0 rgba(255,255,255,0.9) inset, 0 18px 40px rgba(15,23,42,0.10), 0 2px 8px rgba(15,23,42,0.06)",
    velo="rgba(238, 241, 245, 0.94)", velo_medio="rgba(238, 241, 245, 0.6)",
    fondo_mapa="radial-gradient(ellipse 60% 65% at 62% 52%, #ffffff 0%, #eef1f5 55%, #dfe4eb 100%)",
    rampa=RAMPA,
    sentido_rampa="amarillo = mejor", aura=(31, 127, 122), linea_provincia=(255, 255, 255, 255),
    torre=(51, 65, 85), torre_mejor=ORO,
    punto=(255, 255, 255), punto_podio=(214, 140, 30), descartado=DESCARTADO, suelo=(226, 232, 240, 200), suelo_espana=(228, 233, 240, 255),
    linea_suelo=(15, 23, 42, 40),
    alfa_sombra_mapa=48,
    recuadro=(255, 255, 255, 150), linea_recuadro=(15, 23, 42, 40), rotulo=(85, 96, 116, 140),
    contorno_mejor=(15, 23, 42, 230), vecina=(226, 231, 238, 255), halo=(255, 255, 255, 240),
    rayas=RAYAS,
    zocalo=(212, 217, 225, 255), etiqueta_fondo=(255, 255, 255, 242), etiqueta_texto=(15, 23, 42),
    filtro_pista="hue-rotate(-24deg) saturate(1.1) brightness(0.58)",
)

CLAVE_ESTILO = "estilo"
UMBRAL_MUY, UMBRAL_RESERVAS = 67.0, 44.0    # los del semáforo del contrato (muy recomendable desde 67, reservas desde 44)
# Tramo de notas de cada clase (muy recomendable, con reservas, poco recomendable), para las muestras
TRAMOS_CLASE = ((UMBRAL_MUY, 100.0), (UMBRAL_RESERVAS, UMBRAL_MUY - 0.1), (0.0, UMBRAL_RESERVAS - 0.1))


def _nota_a_rampa(nota):
    """Pasa la nota de 0-100 a la escala interna de la rampa (0-10) por tramos, para que los cambios de
    color de la rampa (en 5 y en 7) coincidan con los cortes del semáforo: 0..44 -> 0..5, 44..67 -> 5..7
    y 67..100 -> 7..10."""
    nota = min(max(nota, 0.0), 100.0)
    if nota < UMBRAL_RESERVAS:
        return nota / UMBRAL_RESERVAS * 5
    if nota < UMBRAL_MUY:
        return 5 + (nota - UMBRAL_RESERVAS) / (UMBRAL_MUY - UMBRAL_RESERVAS) * 2
    return 7 + (nota - UMBRAL_MUY) / (100.0 - UMBRAL_MUY) * 3


def _rampa_a_nota(valor):
    """Inversa de _nota_a_rampa: la nota 0-100 donde la rampa interna (0-10) vale ese valor."""
    if valor <= 5:
        return valor / 5 * UMBRAL_RESERVAS
    if valor <= 7:
        return UMBRAL_RESERVAS + (valor - 5) / 2 * (UMBRAL_MUY - UMBRAL_RESERVAS)
    return UMBRAL_MUY + (valor - 7) / 3 * (100.0 - UMBRAL_MUY)


def _rgb(hexadecimal):
    return tuple(int(hexadecimal[i:i + 2], 16) for i in (1, 3, 5))


def _hex(rgb):
    return "#" + "".join(f"{v:02x}" for v in rgb)


LUMINOSIDAD_TINTA = 0.55        # sobre colores más claros que esto, el texto va en tinta oscura


def tinta_sobre(rgb):
    """Color del texto escrito encima de un color: tinta oscura sobre los claros y blanco sobre los
    oscuros (luminosidad aproximada, con los pesos de la WCAG)."""
    luminosidad = (0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]) / 255
    return (15, 23, 42) if luminosidad > LUMINOSIDAD_TINTA else (255, 255, 255)


class Estilo(Enum):
    OSCURO = ("Oscuro", ":material/dark_mode:", OSCURO)
    CLARO = ("Claro", ":material/light_mode:", CLARO)

    def __init__(self, etiqueta, icono, paleta):
        self.etiqueta, self.icono, self.paleta = etiqueta, icono, paleta

    @classmethod
    def actual(cls):
        """El modo elegido con el botón de arriba (oscuro si aún no se ha tocado)."""
        guardado = st.session_state.get(CLAVE_ESTILO)
        # Por nombre: si Streamlit recargó este módulo, el valor guardado es de la clase vieja y el selector
        # fallaría con «The default value ... is not part of the options»
        return cls[guardado.name] if isinstance(guardado, Enum) and guardado.name in cls.__members__ else cls.OSCURO

    def rgb_nota(self, nota):
        """Color de la rampa para una nota de 0 a 100 (interpolado entre sus tramos)."""
        tramos = [(n, _rgb(h)) for n, h in self.paleta.rampa]
        nota = _nota_a_rampa(float(nota))
        for (n0, c0), (n1, c1) in zip(tramos, tramos[1:]):
            if nota <= n1:
                t = (nota - n0) / (n1 - n0)
                return tuple(round(a + (b - a) * t) for a, b in zip(c0, c1))
        return tramos[-1][1]

    def color_relleno(self, nota, apto=True, oro=False):
        """Color de un sitio en el mapa: el color de su clase, más fuerte cuanto mejor es su nota dentro de
        ella; con oro=True, el amarillo más fuerte (el n.º 1 siempre es el que más resalta); los descartados,
        gris liso (encima llevan rayas)."""
        if oro:
            return [*self.paleta.torre_mejor, 255]
        if not apto:
            return [*self.paleta.descartado, 255]
        return [*self.rgb_nota(nota), 255]

    def color_nota(self, nota, alfa=255):
        return [*self.rgb_nota(nota), alfa]

    def hex_nota(self, nota, primero=False):
        """Color de una nota en barras y muestras (el mismo que en el mapa); el n.º 1, el amarillo más fuerte."""
        return _hex(tuple(self.paleta.torre_mejor) if primero else self.rgb_nota(nota))

    def degradado_tramo(self, desde, hasta, angulo=90):
        """Degradado CSS de la rampa entre dos notas (la muestra de cada clase en las leyendas)."""
        return f"linear-gradient({angulo}deg, {self.hex_nota(desde)}, {self.hex_nota(hasta)})"

    def regla_clases(self):
        """Fondo CSS de la regla de la nota: la rampa de 0 a 100, con un hueco fino en el 44 y en el 67."""
        def tramo(desde, hasta, inicio, fin):
            return f"{self.hex_nota(desde)} {inicio}, {self.hex_nota(hasta)} {fin}"
        return ("linear-gradient(90deg, "
                f"{tramo(0, 43.9, '0%', 'calc(44% - 1px)')}, transparent calc(44% - 1px) calc(44% + 1px), "
                f"{tramo(44, 66.9, 'calc(44% + 1px)', 'calc(67% - 1px)')}, transparent calc(67% - 1px) calc(67% + 1px), "
                f"{tramo(67, 100, 'calc(67% + 1px)', '100%')})")

    def rayado_css(self):
        """Muestra de «protegido» para la leyenda: las mismas rayas que en el mapa."""
        base, rayas = self.paleta.descartado, self.paleta.rayas
        return (f"repeating-linear-gradient(-45deg, rgba{tuple(rayas[:3]) + (round(rayas[3] / 255, 2),)} 0 1.5px, "
                f"rgb{tuple(base)} 1.5px 4px)")

    def degradado_css(self, angulo=90):
        tramos = ", ".join(f"{h} {_rampa_a_nota(n):.0f}%" for n, h in self.paleta.rampa)
        return f"linear-gradient({angulo}deg, {tramos})"


FUENTES = ("https://fonts.googleapis.com/css2?family=Instrument+Serif:ital@0;1"
           "&family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@500&display=swap")
MARGEN, ALTO_BARRA, ANCHO_IZQ = 18, 52, 340


def _variables(estilo):
    p = estilo.paleta
    colores_nota = (("#62d18b", "#f2cd62", "#ff7777") if estilo is Estilo.OSCURO
                    else ("#187a3d", "#8a6500", "#c62828"))
    return f"""
:root {{ --fondo:{p.fondo}; --panel:{p.panel}; --panel-solido:{p.panel_solido}; --borde:{p.borde};
  --borde-fuerte:{p.borde_fuerte}; --texto:{p.texto}; --suave:{p.suave}; --tenue:{p.tenue}; --acento:{p.acento};
  --nota-verde:{colores_nota[0]}; --nota-amarilla:{colores_nota[1]}; --nota-roja:{colores_nota[2]};
  --acento-suave:{p.acento_suave}; --campo:{p.campo}; --sombra:{p.sombra}; --filtro-pista:{p.filtro_pista};
  --velo:{p.velo}; --velo-medio:{p.velo_medio}; --fondo-mapa:{p.fondo_mapa}; --oro:rgb{tuple(p.torre_mejor)}; --c-muy:{estilo.hex_nota(85)}; --c-reservas:{estilo.hex_nota(60)}; --c-poco:{estilo.hex_nota(25)}; --c-descartado:rgb{tuple(p.descartado)}; --regla:{estilo.regla_clases()}; --rampa:{estilo.degradado_css()}; --rampa-diagonal:linear-gradient(135deg, {estilo.hex_nota(43.9)}, {estilo.hex_nota(66.9)}, {estilo.hex_nota(100)});
  --serif:'Instrument Serif', Georgia, serif; --m:{MARGEN}px; --barra:{ALTO_BARRA}px; --izq:{ANCHO_IZQ}px;
  --arriba: calc(var(--m) * 2 + var(--barra)); }}"""


_BASE = """
html { -webkit-font-smoothing: antialiased; -moz-osx-font-smoothing: grayscale; }
html, body, .stApp { background: var(--fondo) !important; font-family: 'Inter', system-ui, sans-serif; }
.stApp, .stApp p, .stApp label, .stApp span, [data-testid="stWidgetLabel"] p, [data-testid="stMarkdownContainer"] { color: var(--texto); }
[data-testid="stHeader"], [data-testid="stToolbar"], [data-testid="stDecoration"], footer, [data-testid="stSidebar"],
[data-testid="stSidebarCollapsedControl"], [data-testid="stElementToolbar"] { display: none !important; }
.stMainBlockContainer, .block-container { padding: 0 !important; max-width: 100% !important; }
h1, h2, h3 { font-family: 'Inter', sans-serif !important; color: var(--texto) !important; letter-spacing: -0.02em !important;
  text-wrap: balance; font-weight: 650 !important; padding: 0 !important; }
.material-symbols-rounded { font-family: 'Material Symbols Rounded'; font-weight: normal; font-style: normal; line-height: 1;
  letter-spacing: normal; text-transform: none; display: inline-block; white-space: nowrap; font-feature-settings: 'liga';
  -webkit-font-feature-settings: 'liga'; vertical-align: middle; }

/* Lienzo: el mapa ocupa toda la pantalla, detrás de todo */
.st-key-lienzo { position: fixed !important; inset: 0; z-index: 0; background: var(--fondo-mapa); }
.st-key-lienzo [data-testid="stDeckGlJsonChart"], .st-key-lienzo [data-testid="stDeckGlJsonChart"] > div:not([data-testid="stElementToolbar"]),
.st-key-lienzo .stElementContainer { height: 100vh !important; width: 100vw !important; }
/* Velo: oscurece (o aclara) donde va texto sin panel. Dos franjas (arriba, la barra; a la izquierda, la
   columna) en vez de una capa a pantalla completa: el navegador mezcla la mitad de píxeles cada vez que
   el mapa se redibuja (al pasar el ratón, al moverlo). */
.st-key-lienzo::before, .st-key-lienzo::after { content: ""; position: fixed; pointer-events: none; z-index: 4; }
.st-key-lienzo::before { top: 0; left: 0; right: 0; height: 150px;
  background: linear-gradient(180deg, var(--velo) 0, var(--velo-medio) 70px, transparent); }
.st-key-lienzo::after { top: 0; bottom: 0; left: 0; width: 560px;
  background: linear-gradient(90deg, var(--velo) 0, var(--velo-medio) 330px, transparent); }
.st-key-lienzo [class*="ctrl-top-right"] { top: calc(var(--arriba) + 4px) !important; right: 8px !important; }
.st-key-lienzo [class*="ctrl-bottom-right"] { opacity: 0.6; }

/* Paneles (solo donde hace falta leer mucho). Sin «backdrop-filter»: el desenfoque daba tirones. */
.st-key-detalle, .st-key-vista_ranking, .st-key-ir_canarias {
  position: fixed !important; z-index: 20; background: var(--panel); border: 1px solid var(--borde);
  box-shadow: var(--sombra); border-radius: 22px; contain: layout paint; }
.st-key-barra, .st-key-top { position: fixed !important; z-index: 20; }
@keyframes entrar { from { opacity: 0; transform: translateY(8px); } to { opacity: 1; transform: none; } }
@keyframes aparecer { from { opacity: 0; transform: translateX(16px); } to { opacity: 1; transform: none; } }
.st-key-barra, .st-key-top, .st-key-ir_canarias, .st-key-vista_ranking {
  animation: entrar 280ms cubic-bezier(0.2, 0.7, 0.2, 1) both; }
.st-key-detalle { animation: aparecer 300ms cubic-bezier(0.2, 0.7, 0.2, 1) both; }
.st-key-top { animation-delay: 60ms; } .st-key-ir_canarias { animation-delay: 120ms; }
@media (prefers-reduced-motion: reduce) { [class*="st-key-"] { animation: none !important; } }
[data-stale="true"] { opacity: 1 !important; transition: none !important; }   /* sin «parpadeo» al recalcular */

/* Barra superior: sin caja; cada control es una píldora */
.st-key-barra { top: var(--m); left: calc(var(--m) + 4px); right: var(--m); height: var(--barra); width: auto !important;
  flex-wrap: nowrap !important; }
.st-key-barra [data-testid="stButtonGroup"] { background: var(--panel); border: 1px solid var(--borde); border-radius: 999px;
  padding: 3px; box-shadow: var(--sombra); width: fit-content !important; }
.st-key-barra [data-testid="stButtonGroup"] > div { gap: 2px !important; }
.st-key-barra button[data-variant="segmented_control"] { border: none !important; background: transparent !important;
  border-radius: 999px !important; min-height: 34px !important; padding: 0 14px !important; color: var(--suave) !important; }
.st-key-barra button[data-variant="segmented_control"][aria-checked="true"] { background: var(--acento-suave) !important;
  color: var(--acento) !important; }
.st-key-barra [data-testid="stPopover"] button { background: var(--panel) !important; border: 1px solid var(--borde) !important;
  border-radius: 999px !important; min-height: 42px !important; padding: 0 16px !important; box-shadow: var(--sombra);
  color: var(--texto) !important; font-size: 0.82rem !important; }
.st-key-barra [data-testid="stPopover"] button:hover { border-color: var(--acento) !important; color: var(--acento) !important; }

/* Columna izquierda en España: titular + lista + leyenda, sobre el velo */
.st-key-top { left: calc(var(--m) + 6px); top: calc(var(--arriba) + 18px); bottom: calc(var(--m) + 4px); width: var(--izq);
  gap: 0 !important; overflow: hidden; }
.st-key-top > div { flex-shrink: 0; }
.st-key-top > div:last-child { margin-top: auto; padding-bottom: 18px; }   /* Streamlit resta 1rem bajo el markdown */
.st-key-detalle { top: var(--arriba); right: var(--m); width: 380px; max-height: calc(100vh - var(--arriba) - var(--m));
  overflow-y: auto; padding: 20px 22px 20px; }
.st-key-vista_ranking { top: var(--arriba); left: var(--m); right: var(--m); bottom: var(--m);
  width: auto !important; overflow-y: auto; padding: 26px 32px; }
.st-key-ir_canarias { bottom: var(--m); right: var(--m); width: auto !important; padding: 4px; border-radius: 999px; }
.st-key-ir_canarias button { border: none !important; background: transparent !important; border-radius: 999px !important; }
.st-key-detalle::-webkit-scrollbar, .st-key-vista_ranking::-webkit-scrollbar { width: 8px; }
.st-key-detalle::-webkit-scrollbar-thumb, .st-key-vista_ranking::-webkit-scrollbar-thumb { background: var(--borde-fuerte);
  border-radius: 8px; border: 2px solid transparent; background-clip: padding-box; }
.st-key-detalle_arriba { justify-content: space-between; }
[data-testid="stPopoverBody"] { background: var(--panel-solido) !important; border: 1px solid var(--borde) !important;
  border-radius: 22px !important; box-shadow: var(--sombra) !important; width: 620px !important; max-width: calc(100vw - 32px);
  max-height: calc(100vh - var(--arriba) - 16px) !important;   /* Streamlit lo limita al 70 % de la pantalla: se cortaba */
  overflow-y: auto; padding: 16px 20px 14px !important; }
[data-testid="stPopoverBody"] button[data-variant="pills"] { padding: 2px 11px !important; min-height: 30px; font-size: 0.8rem; }
[data-testid="stPopoverBody"] button[data-variant="pills"] p { font-size: 0.8rem !important; }
[data-testid="stPopoverBody"] [data-testid="stMarkdownContainer"] { margin-bottom: 0 !important; }
[data-testid="stPopoverBody"] [data-testid="stVerticalBlock"] { gap: 0.4rem !important; }
"""

_PIEZAS = """
.marca { display: flex; align-items: center; gap: 12px; }
.marca .logo { width: 34px; height: 34px; border-radius: 11px; display: grid; place-items: center;
  background: var(--rampa-diagonal); color: #fff; box-shadow: 0 6px 18px rgba(0,0,0,0.25); }
.marca b { font-family: var(--serif); font-weight: 400; font-size: 1.7rem; letter-spacing: -0.01em; line-height: 1; }
.marca small { display: block; font-size: 0.64rem; color: var(--suave); margin-top: 3px; letter-spacing: 0.12em;
  text-transform: uppercase; font-weight: 600; }
.insignia { display: inline-flex; align-items: center; gap: 7px; font-size: 0.74rem; color: var(--suave); height: 42px;
  background: var(--panel); border: 1px solid var(--borde); box-shadow: var(--sombra); border-radius: 999px; padding: 0 14px;
  white-space: nowrap; }
.insignia i { width: 6px; height: 6px; border-radius: 50%; background: #d9a441; display: inline-block;
  box-shadow: 0 0 0 3px rgba(217, 164, 65, 0.18); }
.cejilla { font-size: 0.66rem; font-weight: 600; letter-spacing: 0.12em; text-transform: uppercase; color: var(--suave); }
.titulo { font-family: var(--serif); font-size: 2.45rem; font-weight: 400; letter-spacing: -0.01em; line-height: 1.02;
  margin: 8px 0 4px; text-wrap: balance; }
.lugar { color: var(--suave); font-size: 0.86rem; }
.lugar b { color: var(--texto); font-weight: 600; }

.titular { font-family: var(--serif); font-size: 2.7rem; line-height: 1; letter-spacing: -0.015em; margin: 10px 0 12px;
  text-wrap: balance; }
.titular em { font-style: italic; color: var(--acento); }
.resumen { color: var(--suave); font-size: 0.82rem; line-height: 1.5; text-wrap: pretty; margin-bottom: 16px; }
.reparto { padding: 14px 0 12px; margin-bottom: 16px; border-top: 1px solid var(--borde); border-bottom: 1px solid var(--borde); }
.reparto .cabeza { display: flex; justify-content: space-between; align-items: baseline; margin-bottom: 10px; }
.reparto .barra { display: flex; gap: 2px; height: 8px; margin-bottom: 8px; }   /* 2 px de hueco entre tramos */
.reparto .barra i { border-radius: 2px; }
.reparto .barra i:first-child { border-radius: 4px 2px 2px 4px; } .reparto .barra i:last-child { border-radius: 2px 4px 4px 2px; }
.reparto .clase { display: grid; grid-template-columns: 12px auto 1fr auto; align-items: center; gap: 9px; padding: 2px 0;
  font-size: 0.78rem; }
.reparto .clase i { width: 12px; height: 12px; border-radius: 4px; }
.reparto .clase small { color: var(--tenue); font-size: 0.7rem; font-variant-numeric: tabular-nums; }
.reparto .clase b { font-weight: 600; font-variant-numeric: tabular-nums; }
.reparto .pie { margin-top: 6px; }
.resumen b { color: var(--texto); font-weight: 600; }

.seccion { display: flex; align-items: center; gap: 8px; margin: 22px 0 10px; font-size: 0.66rem; font-weight: 600;
  letter-spacing: 0.12em; text-transform: uppercase; color: var(--suave); }
.seccion .paso { width: 20px; height: 20px; border-radius: 6px; display: grid; place-items: center; font-size: 0.7rem;
  background: var(--acento-suave); color: var(--acento); font-weight: 700; letter-spacing: 0; }
.seccion::after { content: ""; flex: 1; height: 1px; background: var(--borde); }
.plegable > summary { list-style: none; cursor: pointer; user-select: none; }
.plegable > summary::-webkit-details-marker { display: none; }
.plegable > summary .material-symbols-rounded { order: 2; transition: transform 180ms ease; }
.plegable > summary:hover { color: var(--texto); }
.plegable:not([open]) > summary .material-symbols-rounded { transform: rotate(-90deg); }
.valor-control { display: flex; justify-content: space-between; align-items: baseline; margin: 6px 0 -6px; font-size: 0.84rem; }
.valor-control span { color: var(--suave); }
.valor-control b { font-variant-numeric: tabular-nums; font-weight: 600; }
.chip { display: inline-flex; align-items: center; gap: 7px; padding: 4px 11px 4px 9px; border-radius: 999px;
  font-size: 0.74rem; font-weight: 600; background: var(--campo); border: 1px solid var(--borde); color: var(--texto); }
.chip i { width: 8px; height: 8px; border-radius: 50%; display: inline-block; box-shadow: 0 0 0 1px var(--borde-fuerte); }

.nota { display: flex; align-items: flex-end; gap: 16px; margin: 16px 0 6px; }
.nota .cifra { font-family: var(--serif); font-size: 4.6rem; font-weight: 400; letter-spacing: -0.02em; line-height: 0.82;
  font-variant-numeric: tabular-nums; white-space: nowrap; }
.nota .cifra small { font-family: 'Inter', sans-serif; font-size: 0.9rem; color: var(--tenue); font-weight: 500; letter-spacing: 0; }
.nota .datos { display: flex; flex-direction: column; align-items: flex-start; gap: 7px; font-size: 0.78rem; color: var(--suave);
  padding-bottom: 2px; }
.regla { position: relative; height: 6px; border-radius: 6px; background: var(--regla); margin: 14px 0 4px; }
.regla i { position: absolute; top: 50%; width: 14px; height: 14px; border-radius: 50%; transform: translate(-50%, -50%);
  border: 3px solid var(--panel-solido); box-shadow: 0 0 0 1px var(--borde-fuerte), 0 2px 6px rgba(0,0,0,0.3); }

.coordenadas { display: flex; align-items: center; gap: 8px; height: 40px; padding: 0 12px; border-radius: 12px;
  background: var(--campo); border: 1px solid var(--borde); color: var(--suave); }
.coordenadas code { font-family: 'JetBrains Mono', monospace; font-size: 0.82rem; color: var(--texto); background: none; padding: 0;
  user-select: all; cursor: text; white-space: nowrap; }
.dim { display: grid; grid-template-columns: 28px 1fr 34px; align-items: center; gap: 12px; padding: 6px 0; }
.dim .ico { width: 28px; height: 28px; border-radius: 9px; display: grid; place-items: center; background: var(--campo);
  color: var(--suave); font-size: 16px; }
.dim .nombre { font-size: 0.8rem; display: flex; justify-content: space-between; }
.dim .nombre span { color: var(--tenue); font-size: 0.7rem; }
.dim .pista { height: 4px; border-radius: 4px; background: var(--borde); margin-top: 6px; overflow: hidden; }
.dim .pista div { height: 100%; border-radius: 4px; background: var(--acento); }
.dim b { font-variant-numeric: tabular-nums; font-size: 0.86rem; text-align: right; font-weight: 600; }
.metricas { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
.metrica { border: 1px solid var(--borde); border-radius: 14px; padding: 11px 13px; background: var(--campo); }
.metrica .v { font-family: var(--serif); font-size: 1.75rem; line-height: 1.05; font-variant-numeric: tabular-nums; margin-top: 4px; }
.metrica .v small { font-family: 'Inter', sans-serif; font-size: 0.74rem; color: var(--suave); font-weight: 500; }
.aviso { font-size: 0.74rem; color: var(--suave); line-height: 1.45; text-wrap: pretty; }
.nota-aviso { display: flex; gap: 8px; align-items: flex-start; padding: 8px 10px; border-radius: 10px; margin-top: 8px;
  background: rgba(217, 164, 65, 0.09); font-size: 0.75rem; color: var(--suave); line-height: 1.4; }
.nota-aviso .material-symbols-rounded { font-size: 16px; color: #d9a441; }

.fila { display: grid; grid-template-columns: 30px 1fr 56px 40px; align-items: center; gap: 12px; padding: 10px 10px;
  border-radius: 12px; font-size: 0.9rem; transition-property: background-color; transition-duration: 150ms; }
.fila .n { font-family: var(--serif); font-size: 1.45rem; line-height: 1; color: var(--tenue); font-variant-numeric: tabular-nums; }
.fila .nombre { font-weight: 600; }
.fila .sub { display: block; color: var(--tenue); font-size: 0.72rem; margin-top: 2px; font-weight: 400; }
.estado-nota { display: inline-flex; align-items: center; gap: 4px; padding: 1px 6px; border-radius: 999px;
  border: 1px solid color-mix(in srgb, var(--color-estado) 55%, transparent);
  background: color-mix(in srgb, var(--color-estado) 12%, transparent); color: var(--color-estado) !important;
  font-size: 0.65rem; font-weight: 650; vertical-align: middle; }
.estado-nota i { width: 7px; height: 7px; border-radius: 50%; display: inline-block; flex: none; }
.fila .pista { height: 3px; border-radius: 3px; background: var(--borde); overflow: hidden; }
.fila .pista div { height: 100%; border-radius: 3px; background: var(--acento); }
.fila b { display: inline-flex; align-items: center; justify-content: flex-end; gap: 6px; font-variant-numeric: tabular-nums; font-weight: 600; }
.fila.nota-verde .pista div { background: var(--nota-verde) !important; }
.fila.nota-amarilla .pista div { background: var(--nota-amarilla) !important; }
.fila.nota-roja .pista div { background: var(--nota-roja) !important; }
.fila.nota-verde .sub, .fila.nota-verde > b { color: var(--nota-verde); }
.fila.nota-amarilla .sub, .fila.nota-amarilla > b { color: var(--nota-amarilla); }
.fila.nota-roja .sub, .fila.nota-roja > b { color: var(--nota-roja); }
.fila.nota-protegido .sub, .fila.nota-protegido > b { color: var(--tenue); }
.fila b i { width: 8px; height: 8px; border-radius: 2px; display: inline-block; }
.lista { border-top: 1px solid var(--borde); }
.lista-cabeza { display: flex; justify-content: space-between; align-items: baseline; margin-bottom: 6px; }
.pendientes { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }
.pendiente { font-size: 0.72rem; color: var(--suave); border: 1px dashed var(--borde-fuerte); border-radius: 999px; padding: 3px 9px; }
.pendiente b { color: var(--tenue); font-weight: 600; }
.pendiente i { font-style: normal; color: var(--acento); font-weight: 600; margin-left: 2px; }

.leyenda-rampa .cabeza { display: flex; justify-content: space-between; align-items: baseline; margin-bottom: 8px; }
.leyenda-rampa .barra-rampa { height: 8px; border-radius: 8px; background: var(--rampa); }
.leyenda-rampa .marcas { position: relative; height: 16px; font-size: 0.68rem; color: var(--suave);
  font-variant-numeric: tabular-nums; }
.leyenda-rampa .marcas span { position: absolute; top: 4px; transform: translateX(-50%); }
.leyenda-rampa .marcas span:first-child { transform: none; } .leyenda-rampa .marcas span:last-child { transform: translateX(-100%); }
.leyenda-rampa .clases { display: grid; grid-template-columns: 50fr 20fr 30fr; margin-top: 4px; font-size: 0.64rem; color: var(--tenue); }
.leyenda-rampa .clases span { border-top: 1px solid var(--borde-fuerte); padding-top: 4px; margin-right: 3px; white-space: nowrap; }
.leyenda-rampa .clases span:nth-child(2) { text-align: center; } .leyenda-rampa .clases span:last-child { text-align: right; margin-right: 0; }
.leyenda-extra { display: flex; flex-wrap: wrap; gap: 6px 14px; margin-top: 10px; font-size: 0.72rem; color: var(--suave); }
.leyenda-extra span { display: inline-flex; align-items: center; gap: 6px; }
.leyenda-extra i { width: 10px; height: 10px; border-radius: 3px; display: inline-block; }
.leyenda-clases .cabeza { display: flex; justify-content: space-between; align-items: baseline; margin-bottom: 6px; }
.leyenda-clases .clase { display: grid; grid-template-columns: 14px 1fr auto; align-items: center; gap: 9px; padding: 3px 0;
  font-size: 0.76rem; color: var(--suave); }
.leyenda-clases .clase i { width: 14px; height: 14px; border-radius: 4px; box-shadow: inset 0 0 0 1px var(--borde-fuerte); }
.leyenda-clases .clase b { font-variant-numeric: tabular-nums; color: var(--texto); font-weight: 600; }
.leyenda-clases .clase:first-of-type span { color: var(--texto); font-weight: 600; }
.leyenda-extra .puesto { width: 18px; height: 18px; border-radius: 50%; display: inline-grid; place-items: center;
  font-size: 0.62rem; font-weight: 700; color: var(--texto); background: var(--panel-solido); border: 2px solid; }
.leyenda-extra .pueblo { width: 7px; height: 7px; border-radius: 50%; background: var(--texto); margin: 0 2px; }
.menu-cabeza { padding-bottom: 10px; margin-bottom: 0; border-bottom: 1px solid var(--borde); }
.menu-cabeza .titulo-menu { font-family: var(--serif); font-size: 1.6rem; line-height: 1.05; letter-spacing: -0.01em; margin: 4px 0 3px; }
.menu-cabeza .titulo-menu em { color: var(--acento); }
.menu-cabeza p { margin: 0; font-size: 0.78rem; color: var(--suave); text-wrap: pretty; }
.control { display: flex; justify-content: space-between; align-items: baseline; margin-top: 6px; }
.control b { font-family: var(--serif); font-weight: 400; font-size: 1.65rem; line-height: 1; font-variant-numeric: tabular-nums; }
.control b small { font-family: 'Inter', sans-serif; font-size: 0.76rem; color: var(--suave); font-weight: 500; margin-left: 5px; }
.control-pista { font-size: 0.72rem; color: var(--tenue); line-height: 1.45; text-wrap: pretty; }
.control-pista b { color: var(--suave); font-weight: 600; }
.resultado { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; margin-top: 2px; }
.resultado > div { border: 1px solid var(--borde); border-radius: 14px; padding: 8px 12px; background: var(--campo); }
.resultado .cejilla { display: flex; align-items: center; gap: 5px; letter-spacing: 0.08em; }
.resultado b { display: block; font-family: var(--serif); font-weight: 400; font-size: 1.4rem; line-height: 1.1; margin-top: 3px;
  font-variant-numeric: tabular-nums; white-space: nowrap; }
.resultado b small { font-family: 'Inter', sans-serif; font-size: 0.68rem; color: var(--suave); font-weight: 500; margin-left: 4px; }
.pista-uso { color: var(--suave); display: flex; align-items: center; gap: 6px; font-size: 0.72rem; margin-top: 12px; }
"""

_CONTROLES = """
[data-testid="stSliderThumbValue"], [data-testid="stSliderTickBar"] { display: none !important; }
[data-testid="stSlider"] [data-rac][style*="position: absolute"] { background: var(--acento) !important;
  box-shadow: 0 0 0 4px var(--acento-suave) !important; }
[data-testid="stSlider"] [data-orientation="horizontal"][style*="relative"] > div:not([data-rac]):not([style]) { filter: var(--filtro-pista); }
[data-testid="stSelectbox"] [role="group"] { background: var(--campo) !important; border: 1px solid var(--borde) !important; border-radius: 10px !important; }
[data-testid="stSelectbox"] [role="group"] *, [data-testid="stSelectbox"] input { color: var(--texto) !important; }
[data-testid="stSelectbox"] [role="group"] button { background: transparent !important; }
[role="listbox"], [data-baseweb="popover"] > div { background: var(--panel-solido) !important; border: 1px solid var(--borde) !important; }
[role="option"], [role="option"] * { color: var(--texto) !important; }
[role="option"][data-hovered="true"], [role="option"][data-focused="true"], [role="option"][aria-selected="true"] { background: var(--acento-suave) !important; }
[data-testid="stBaseButton-secondary"], button[data-variant="pills"], button[data-variant="segmented_control"],
[data-testid="stLinkButton"] a, [data-testid="stDownloadButton"] button {
  background: var(--campo) !important; border: 1px solid var(--borde) !important; color: var(--texto) !important;
  border-radius: 10px !important; transition-property: background-color, border-color, color, transform; transition-duration: 150ms; }
button[data-variant="pills"] { border-radius: 999px !important; padding: 2px 12px !important; min-height: 32px; }
button[data-variant="pills"] *, button[data-variant="segmented_control"] * { color: inherit !important; }
button[data-variant="pills"][aria-checked="true"], button[data-variant="segmented_control"][aria-checked="true"] {
  background: var(--acento-suave) !important; border-color: var(--acento) !important; color: var(--acento) !important; }
[data-testid="stBaseButton-secondary"]:hover, button[data-variant="pills"]:hover, [data-testid="stLinkButton"] a:hover,
button[data-variant="segmented_control"]:hover, [data-testid="stDownloadButton"] button:hover { border-color: var(--acento) !important; color: var(--acento) !important; }
[data-testid="stBaseButton-secondary"]:active, button[data-variant="pills"]:active { transform: scale(0.97); }
[data-testid="stBaseButton-tertiary"] { color: var(--suave) !important; padding: 0 !important; min-height: 0 !important; }
[data-testid="stBaseButton-tertiary"]:hover { color: var(--acento) !important; }
[data-testid="stExpander"] details { background: var(--campo) !important; border: 1px solid var(--borde) !important; border-radius: 12px !important; }
[data-testid="stExpander"] summary, [data-testid="stExpander"] summary * { color: var(--texto) !important; font-size: 0.82rem; }
[data-testid="stCode"] pre { background: var(--campo) !important; border: 1px solid var(--borde) !important; border-radius: 12px !important;
  padding: 10px 12px !important; }
[data-testid="stCode"] code, [data-testid="stCode"] code * { font-family: 'JetBrains Mono', monospace !important; font-size: 0.82rem !important;
  color: var(--texto) !important; background: none !important; }
[data-testid="stCode"] button { background: transparent !important; }
.st-key-barra [data-testid="stButtonGroup"] { flex-wrap: nowrap; }

/* Filas que se pueden pulsar: el botón de Streamlit va invisible encima del HTML */
[class*="st-key-fila_"] { position: relative; gap: 0 !important; }
[class*="st-key-fila_"] [data-testid="stMarkdownContainer"] { margin-bottom: 0 !important; }   /* Streamlit le resta 1rem: las filas se pisaban */
[class*="st-key-fila_"] > div:has(.stButton) { position: absolute !important; inset: 0; z-index: 2; margin: 0 !important; }
[class*="st-key-fila_"] .stButton, [class*="st-key-fila_"] .stButton button { width: 100%; height: 100%; opacity: 0; }
[class*="st-key-fila_"]:hover .fila { background: var(--acento-suave); }
[class*="st-key-fila_"]:hover .fila .n { color: var(--acento); }
.st-key-top [class*="st-key-fila_"] { border-bottom: 1px solid var(--borde); }
.st-key-detalle .fila .n, .st-key-detalle [class*="st-key-fila_"]:hover .fila .n { width: 22px; height: 22px; border-radius: 50%;
  display: grid; place-items: center; font-family: 'Inter', sans-serif; font-size: 0.72rem; font-weight: 700;
  background: var(--texto); color: var(--panel-solido); }
.st-key-detalle .fila .n.uno, .st-key-detalle [class*="st-key-fila_"]:hover .fila .n.uno { background: var(--panel-solido); color: var(--oro);
  box-shadow: inset 0 0 0 2px var(--oro); }
.st-key-detalle [class*="st-key-fila_"] { border-bottom: 1px solid var(--borde); }
.st-key-detalle [data-testid="stLayoutWrapper"]:has(> [class*="st-key-fila_"])
  + [data-testid="stLayoutWrapper"]:has(> [class*="st-key-fila_"]) { margin-top: -1rem; }   /* sin el hueco de Streamlit entre filas */
/* Top 10 compacto: una línea por fila (nombre y, en gris, su mejor municipio) para que quepan las 10 */
.st-key-top > *, .st-key-top [class*="st-key-fila_"] { flex-shrink: 0; }
.st-key-top .fila { padding: 6px 10px; grid-template-columns: 24px minmax(0, 1fr) 84px 44px; }
.st-key-top .fila .pista { height: 6px; }   /* barra = posición en una escala común: lo que mejor se compara */
.st-key-top .fila .n { font-size: 1.15rem; }
.st-key-top .fila .nombre { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.st-key-top .fila .sub { display: inline; margin-left: 6px; }
/* Podio: las 3 mejores filas (provincias y municipios) con medalla, fondo y barra de oro, plata y bronce */
.fila.podio { --medalla: var(--oro); border-radius: 4px 12px 12px 4px; padding-top: 11px; padding-bottom: 11px;
  background: linear-gradient(90deg, color-mix(in srgb, var(--medalla) 16%, transparent), transparent 75%);
  box-shadow: inset 3px 0 0 var(--medalla); }
.fila.podio2 { --medalla: #a7b0be; }
.fila.podio3 { --medalla: #b7733e; }
.fila.podio .n { width: 28px; height: 28px; border-radius: 50%; display: grid; place-items: center; font-family: var(--sans, inherit);
  font-size: 0.82rem; font-weight: 800; color: #1b1b1b; background: linear-gradient(145deg, color-mix(in srgb, var(--medalla) 55%, #fff), var(--medalla));
  box-shadow: 0 3px 10px -3px var(--medalla); }
.fila.podio .nombre { font-weight: 700; font-size: 1.02em; }
.fila.podio .pista { height: 6px; }
.fila.podio b { font-size: 1.08em; color: var(--medalla); }
[class*="st-key-fila_"]:hover .fila.podio .n { color: #1b1b1b; }

"""


def lienzo_de_provincia():
    """Con una provincia elegida no hay columna a la izquierda: sin la franja del velo de ese lado (solo
    queda la de arriba, la de la barra), que apagaba el oeste de la provincia."""
    st.html("<style>.st-key-lienzo::after { display: none; }</style>")


_INTERFAZ = """
/* ================= Interfaz (capa final: manda sobre lo anterior) ================= */
@keyframes subir { from { opacity: 0; transform: translateY(10px); } to { opacity: 1; transform: none; } }
@keyframes crecer { from { transform: scaleX(0); } to { transform: scaleX(1); } }
@keyframes marca-regla { from { left: 0; opacity: 0; } }
@keyframes emerger { from { opacity: 0; transform: translateY(-6px) scale(0.985); } to { opacity: 1; transform: none; } }
@keyframes onda { from { transform: scale(1); opacity: 0.55; } to { transform: scale(3.2); opacity: 0; } }
.st-key-lienzo::before, .st-key-lienzo::after { display: none !important; }   /* las tarjetas ya tienen fondo */
/* Tarjetas opacas: sin velo, a través de un fondo translúcido se leían los nombres del mapa */
.st-key-top, .st-key-detalle, .st-key-isla_marca, .st-key-isla_ajustes, .st-key-volver, .st-key-leyenda_p,
.st-key-vista_ranking { background-color: var(--panel-solido) !important; }

/* Barra: dos islas */
.st-key-isla_marca, .st-key-isla_ajustes { background: var(--panel); border: 1px solid var(--borde); border-radius: 18px;
  box-shadow: var(--sombra); height: var(--barra); padding: 0 6px 0 10px !important; gap: 10px !important; flex-wrap: nowrap !important; }
.st-key-isla_ajustes { padding: 0 6px !important; gap: 6px !important; }
.st-key-isla_marca .marca { padding-right: 14px; border-right: 1px solid var(--borde); height: 34px; }
.marca .logo { transition: transform 300ms cubic-bezier(0.2, 0.7, 0.2, 1); }
.st-key-isla_marca:hover .marca .logo { transform: rotate(-8deg) scale(1.06); }
.st-key-barra [data-testid="stButtonGroup"] { background: transparent; border: none; box-shadow: none; padding: 0; }
.st-key-barra button[data-variant="segmented_control"] { min-height: 38px !important; border-radius: 12px !important;
  transition-property: background-color, color; transition-duration: 180ms; }
.st-key-barra button[data-variant="segmented_control"]:hover { color: var(--texto) !important; background: var(--campo) !important; }
.st-key-barra [data-testid="stPopover"] button { background: var(--campo) !important; border: 1px solid transparent !important;
  box-shadow: none; border-radius: 12px !important; min-height: 40px !important;
  transition-property: background-color, border-color, color; transition-duration: 180ms; }
.st-key-barra [data-testid="stPopover"] button:hover { background: var(--acento-suave) !important; border-color: transparent !important; }
.st-key-barra .insignia { background: transparent; border: none; box-shadow: none; height: 40px; padding: 0 8px; }
[data-testid="stPopoverBody"] { animation: emerger 220ms cubic-bezier(0.2, 0.7, 0.2, 1) both; transform-origin: top right; }

/* Columna de España: una tarjeta */
.st-key-top { background: var(--panel); border: 1px solid var(--borde); border-radius: 22px; box-shadow: var(--sombra);
  top: var(--arriba); left: var(--m); bottom: var(--m); width: 372px !important; padding: 18px 16px 10px !important; }
.st-key-top > div:last-child { padding-bottom: 6px; }
.eyebrow { display: flex; align-items: center; gap: 9px; font-size: 0.64rem; font-weight: 600; letter-spacing: 0.13em;
  text-transform: uppercase; color: var(--suave); animation: subir 420ms cubic-bezier(0.2, 0.7, 0.2, 1) both; }
.eyebrow > span:last-child { margin-left: auto; color: var(--tenue); letter-spacing: 0.08em; }
.vivo { position: relative; width: 7px; height: 7px; border-radius: 50%; background: var(--acento); flex: none; }
.vivo::after { content: ""; position: absolute; inset: 0; border-radius: 50%; background: var(--acento);
  animation: onda 2.4s cubic-bezier(0.2, 0.7, 0.2, 1) infinite; }
.st-key-top .titular { font-size: 2.45rem; margin: 10px 0 14px; animation: subir 480ms 40ms cubic-bezier(0.2, 0.7, 0.2, 1) both; }

/* Tarjeta del mejor sitio de España: un sello dorado, el municipio en grande y su nota */
.ganador { position: relative; padding: 12px 15px 13px; border-radius: 18px; border: 1px solid transparent;
  background: linear-gradient(150deg, color-mix(in srgb, var(--oro) 13%, var(--panel-solido)), var(--panel-solido) 62%) padding-box,
              linear-gradient(140deg, color-mix(in srgb, var(--oro) 75%, transparent), color-mix(in srgb, var(--oro) 8%, transparent) 55%, var(--borde)) border-box;
  box-shadow: 0 14px 32px -18px color-mix(in srgb, var(--oro) 70%, transparent);
  transition-property: transform, box-shadow; transition-duration: 220ms; transition-timing-function: cubic-bezier(0.2, 0.7, 0.2, 1);
  animation: subir 480ms 90ms cubic-bezier(0.2, 0.7, 0.2, 1) both; }
.ganador-arriba { display: flex; align-items: center; justify-content: space-between; margin-bottom: 8px; }
.sello { display: inline-flex; align-items: center; gap: 6px; padding: 4px 10px 4px 7px; border-radius: 999px;
  font-size: 0.62rem; font-weight: 700; letter-spacing: 0.12em; text-transform: uppercase; color: var(--oro);
  background: color-mix(in srgb, var(--oro) 15%, transparent); }
.ganador-ir { color: var(--tenue); transition-property: transform, color; transition-duration: 200ms; }
.ganador-medio { display: flex; align-items: flex-end; justify-content: space-between; gap: 12px; }
.ganador-medio b { display: block; font-family: var(--serif); font-weight: 400; font-size: 1.6rem; line-height: 1.02;
  letter-spacing: -0.01em; text-wrap: balance; }
.ganador-medio > div:first-child > small { display: block; color: var(--suave); font-size: 0.74rem; margin-top: 5px; }
.ganador-nota { font-family: var(--serif); font-size: 2.5rem; line-height: 0.85; color: var(--oro); font-variant-numeric: tabular-nums;
  white-space: nowrap; }
.ganador-nota small { display: inline; font-family: 'Inter', sans-serif; font-size: 0.7rem; color: var(--tenue); margin-left: 3px; }
.st-key-top .st-key-fila_ganador { border-bottom: none !important; margin-bottom: 16px; }
.st-key-fila_ganador:hover .ganador { transform: translateY(-2px);
  box-shadow: 0 20px 38px -16px color-mix(in srgb, var(--oro) 75%, transparent); }
.st-key-fila_ganador:hover .ganador-ir { transform: translate(2px, -2px); color: var(--oro); }

/* Cómo leer el mapa y lista */
.st-key-top .reparto { animation: subir 480ms 140ms cubic-bezier(0.2, 0.7, 0.2, 1) both; padding: 12px 0 10px; margin-bottom: 12px; }
.reparto .barra i { transform-origin: left; animation: crecer 800ms 260ms cubic-bezier(0.2, 0.7, 0.2, 1) both; }
.lista-cabeza { animation: subir 420ms 180ms cubic-bezier(0.2, 0.7, 0.2, 1) both; }
/* Streamlit pone -16 px debajo de cada texto: aquí metía la cabecera de la lista encima de la primera fila */
.st-key-top [data-testid="stMarkdownContainer"]:has(.lista-cabeza) { margin-bottom: -6px; }
.fila { animation: subir 420ms cubic-bezier(0.2, 0.7, 0.2, 1) both; animation-delay: calc(160ms + var(--i, 0) * 35ms);
  transition-property: transform, background-color; transition-duration: 180ms; }
.fila .pista div, .fila-ranking .pista div, .dim .pista div { transform-origin: left;
  animation: crecer 760ms cubic-bezier(0.2, 0.7, 0.2, 1) both; animation-delay: calc(240ms + var(--i, 0) * 35ms); }
[class*="st-key-fila_"]:hover .fila { transform: translateX(3px); }
.st-key-top .fila { padding: 4px 8px; grid-template-columns: 26px minmax(0, 1fr) 76px 40px; gap: 11px; }
.st-key-top [class*="st-key-fila_"] { border-bottom-color: color-mix(in srgb, var(--borde) 60%, transparent); }
.st-key-top .fila .n, .st-key-top [class*="st-key-fila_"]:hover .fila .n { width: 24px; height: 24px; border-radius: 50%;
  display: grid; place-items: center; font-family: 'Inter', sans-serif; font-size: 0.7rem; font-weight: 700; color: var(--suave);
  background: var(--campo); box-shadow: inset 0 0 0 1px var(--borde); }
.st-key-top .fila .n.p1 { background: linear-gradient(145deg, #fff1a6, #e2b100); color: #3b2c00; box-shadow: 0 3px 10px -3px #e2b100; }
.st-key-top .fila .n.p2 { background: linear-gradient(145deg, #f4f6fa, #a7b0be); color: #1e2633; box-shadow: none; }
.st-key-top .fila .n.p3 { background: linear-gradient(145deg, #f5c9a0, #b7733e); color: #3a1f08; box-shadow: none; }
.pista-uso { animation: subir 420ms 600ms cubic-bezier(0.2, 0.7, 0.2, 1) both; }

/* Tarjeta de la provincia: brillo del color de su clase y entrada escalonada */
.st-key-detalle { border-radius: 22px; padding: 22px 22px 18px; background-repeat: no-repeat; }
.st-key-detalle:has(.t-muy) { background-image: radial-gradient(120% 45% at 100% 0%, color-mix(in srgb, var(--c-muy) 22%, transparent), transparent 70%); }
.st-key-detalle:has(.t-reservas) { background-image: radial-gradient(120% 45% at 100% 0%, color-mix(in srgb, var(--c-reservas) 30%, transparent), transparent 70%); }
.st-key-detalle:has(.t-poco) { background-image: radial-gradient(120% 45% at 100% 0%, color-mix(in srgb, var(--c-poco) 45%, transparent), transparent 70%); }
.st-key-detalle:has(.t-descartado) { background-image: radial-gradient(120% 45% at 100% 0%, color-mix(in srgb, var(--c-descartado) 45%, transparent), transparent 70%); }
.st-key-detalle > div { animation: subir 440ms cubic-bezier(0.2, 0.7, 0.2, 1) both; }
.st-key-detalle > div:nth-child(2) { animation-delay: 50ms; } .st-key-detalle > div:nth-child(3) { animation-delay: 100ms; }
.st-key-detalle > div:nth-child(4) { animation-delay: 150ms; } .st-key-detalle > div:nth-child(5) { animation-delay: 200ms; }
.st-key-detalle > div:nth-child(6) { animation-delay: 250ms; } .st-key-detalle > div:nth-child(7) { animation-delay: 300ms; }
.st-key-detalle > div:nth-child(n+8) { animation-delay: 340ms; }
.st-key-detalle .nota .cifra { animation: subir 520ms 120ms cubic-bezier(0.2, 0.7, 0.2, 1) both; }
.regla i { animation: marca-regla 900ms 200ms cubic-bezier(0.2, 0.7, 0.2, 1) both; }
.dim { animation: subir 420ms cubic-bezier(0.2, 0.7, 0.2, 1) both; animation-delay: calc(200ms + var(--i, 0) * 40ms); }
.st-key-detalle .fila .n.p1, .st-key-detalle [class*="st-key-fila_"]:hover .fila .n.p1 { background: var(--panel-solido);
  color: var(--oro); box-shadow: inset 0 0 0 2px var(--oro); }
.st-key-detalle .fila .n.p2, .st-key-detalle .fila .n.p3 { background: var(--texto); color: var(--panel-solido); }

/* Botón de volver y leyenda de la provincia: como islas */

/* Ranking */
.fila-ranking { animation: subir 380ms cubic-bezier(0.2, 0.7, 0.2, 1) both; animation-delay: calc(var(--i, 0) * 16ms); }
.st-key-vista_ranking { border-radius: 22px; }

@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after { animation: none !important; transition: none !important; }
}
"""


_PANEL_Y_BARRA = """
/* ================= Panel de España y barra de arriba (va la última) ================= */
/* El medidor del tamaño de la ventana (pantalla.py) no se ve ni ocupa sitio */
.st-key-tamano_pantalla { position: fixed !important; width: 0 !important; height: 0 !important; overflow: hidden; }
/* Panel: un poco de luz arriba a la izquierda y las secciones separadas por aire, no por rayas */
.st-key-top { padding: 20px 18px 12px !important; border-radius: 24px;
  background-image: radial-gradient(120% 50% at 0% 0%, color-mix(in srgb, var(--acento) 8%, transparent), transparent 65%) !important; }
.st-key-top .titular { font-size: 2.15rem; line-height: 1.02; margin: 10px 0 14px; }
.st-key-top .titular em { padding-right: 4px; color: transparent;
  background: linear-gradient(100deg, var(--acento), var(--oro)); -webkit-background-clip: text; background-clip: text; }
.vivo, .vivo::after { background: var(--acento); }

/* Cómo leer el mapa: la barra del reparto y debajo tres cifras grandes */
.st-key-top .reparto { border: none; padding: 0; margin: 0 0 16px; }
.reparto .cabeza { margin-bottom: 0; }
.reparto .barra { height: 8px; gap: 3px; margin: 9px 0 10px; }
.reparto .barra i, .reparto .barra i:first-child, .reparto .barra i:last-child { border-radius: 999px; }
.claves { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; }
.clave { display: grid; grid-template-columns: 10px 1fr; align-items: center; column-gap: 7px; row-gap: 2px; }
.clave i { width: 10px; height: 10px; border-radius: 3px; }
.clave b { font-family: var(--serif); font-weight: 400; font-size: 1.6rem; line-height: 1; font-variant-numeric: tabular-nums; }
.clave span { grid-column: 1 / -1; font-size: 0.72rem; font-weight: 500; line-height: 1.2; }
.clave small { grid-column: 1 / -1; font-size: 0.66rem; color: var(--tenue); }

/* Mejores provincias: la lista se desplaza dentro de la tarjeta (en pantallas bajas se cortaba) */
.st-key-top .lista-cabeza { margin-bottom: 6px; }
.st-key-top > [data-testid="stLayoutWrapper"]:has(> .st-key-lista_top) { flex: 1 1 0 !important; min-height: 0 !important;
  display: flex; flex-direction: column; }
.st-key-lista_top { flex: 1 1 auto; min-height: 0; overflow-y: auto; gap: 2px !important; padding: 0 2px 26px 0;
  -webkit-mask-image: linear-gradient(180deg, #000 calc(100% - 30px), transparent);
  mask-image: linear-gradient(180deg, #000 calc(100% - 30px), transparent); scrollbar-width: thin;
  scrollbar-color: var(--borde-fuerte) transparent; }
.st-key-top [class*="st-key-fila_"] { border-bottom: none !important; }
.st-key-top .fila { padding: 5px 10px; border-radius: 12px; grid-template-columns: 24px minmax(0, 1fr) 70px 34px; gap: 10px; }
.st-key-top .fila .pista { height: 5px; background: var(--campo); }
.st-key-top .pista-uso { margin-top: 8px; padding-top: 10px; border-top: 1px solid var(--borde); color: var(--tenue); }

/* Isla de ajustes. El proyecto: una etiqueta «Tu proyecto» y cada dato con su icono */
.st-key-barra [data-testid="stPopover"] button { padding: 0 12px 0 5px !important; }
.st-key-barra [data-testid="stPopover"] button p { display: flex; align-items: center; white-space: nowrap;
  font-size: 0.8rem !important; color: var(--suave) !important; }
.st-key-barra [data-testid="stPopover"] button code { font-family: 'Inter', sans-serif; font-size: 0.6rem; font-weight: 700;
  letter-spacing: 0.12em; text-transform: uppercase; color: var(--acento) !important; background: var(--acento-suave) !important;
  border: none; border-radius: 9px; padding: 7px 10px; margin-right: 12px; }
.st-key-barra [data-testid="stPopover"] button strong { color: var(--texto) !important; font-weight: 600; margin-right: 14px; }
.st-key-barra [data-testid="stPopover"] button p span[role="img"] { font-size: 18px !important; margin-right: 6px;
  color: var(--tenue) !important; vertical-align: middle !important; transition: color 180ms; }
.st-key-barra [data-testid="stPopover"] button:hover p span[role="img"] { color: var(--acento) !important; }
/* La nota provisional: un aviso ámbar suave */
.st-key-barra .insignia { height: 32px !important; padding: 0 11px 0 9px !important; border-radius: 10px !important; gap: 6px;
  background: rgba(217, 164, 65, 0.12) !important; color: color-mix(in srgb, #d9a441 80%, var(--texto)) !important;
  font-weight: 600; font-size: 0.72rem; }
.st-key-barra .insignia .material-symbols-rounded { font-size: 16px; }
/* El modo: un interruptor (luna añil, sol dorado) */
.st-key-barra .st-key-estilo [data-testid="stButtonGroup"] { background: var(--campo) !important; border-radius: 999px !important;
  padding: 3px !important; }
.st-key-barra .st-key-estilo [data-testid="stButtonGroup"] > div { gap: 0 !important; }
.st-key-barra .st-key-estilo button[data-variant="segmented_control"] { width: 34px; min-width: 34px; min-height: 34px !important;
  padding: 0 !important; border-radius: 999px !important; color: var(--tenue) !important; background: transparent !important;
  transition-property: background-color, color, box-shadow; transition-duration: 220ms; }
.st-key-barra .st-key-estilo button[data-variant="segmented_control"] [data-testid="stIconMaterial"] {
  transition: transform 300ms cubic-bezier(0.2, 0.7, 0.2, 1); }
.st-key-barra .st-key-estilo button[data-variant="segmented_control"]:hover [data-testid="stIconMaterial"] { transform: rotate(-18deg); }
.st-key-barra .st-key-estilo button[data-variant="segmented_control"][aria-checked="true"] { color: #fff6d8 !important;
  background: linear-gradient(145deg, #55679f, #27314f) !important;
  box-shadow: 0 6px 14px -6px rgba(39, 49, 79, 0.95), inset 0 1px 0 rgba(255, 255, 255, 0.2); }
.st-key-barra .st-key-estilo button[data-variant="segmented_control"]:last-child[aria-checked="true"] { color: #4a3300 !important;
  background: linear-gradient(145deg, #ffe08a, #f2b134) !important;
  box-shadow: 0 6px 14px -6px rgba(242, 177, 52, 0.9), inset 0 1px 0 rgba(255, 255, 255, 0.5); }
"""


_MENU = """
/* ================= Menú «Tu proyecto»: cuatro preguntas ================= */
/* Siempre bajo su botón, a la derecha. (La animación de antes acababa en «transform: none» y pisaba el
   «transform» con el que Streamlit lo coloca: el menú salía pegado a la esquina de arriba a la izquierda.
   Ahora se anima con «translate» y «scale», que se suman al «transform» en vez de sustituirlo.) */
@keyframes emerger-menu { from { opacity: 0; translate: 0 -8px; scale: 0.985; } to { opacity: 1; translate: 0 0; scale: 1; } }
[data-testid="stPopoverBody"] { left: auto !important; right: var(--m) !important; top: calc(var(--arriba) - 10px) !important;
  transform: none !important; transform-origin: top right; width: 760px !important;
  animation: emerger-menu 220ms cubic-bezier(0.2, 0.7, 0.2, 1) both !important; padding: 16px 22px 14px !important; }
[data-testid="stPopoverBody"] [data-testid="stHorizontalBlock"] { gap: 22px !important; }
/* Los botones de cada pregunta bajan de línea si no caben (Streamlit los pone en una fila que se desplaza
   de lado y se cortaban) */
[data-testid="stPopoverBody"] [data-testid="stButtonGroup"] div:has(> button) { flex-wrap: wrap !important; overflow: visible !important; }
[data-testid="stPopoverBody"] button[data-variant="pills"] { min-width: 44px; justify-content: center; }
/* Años: seis botones iguales en fila */
[data-testid="stPopoverBody"] .st-key-anios div:has(> button) { display: grid !important; grid-template-columns: repeat(6, 1fr); gap: 6px !important; }
/* Refrigeración y prioridad: tarjetas del mismo ancho, con el icono grande arriba y el nombre debajo */
[data-testid="stPopoverBody"] :is(.st-key-refrigeracion, .st-key-prioridad, .st-key-anios),   /* su contenedor medía lo justo */
[data-testid="stPopoverBody"] :is(.st-key-refrigeracion, .st-key-prioridad, .st-key-anios) [data-testid="stButtonGroup"],
[data-testid="stPopoverBody"] :is(.st-key-refrigeracion, .st-key-prioridad, .st-key-anios) div:has(> button) { width: 100% !important;
  max-width: none !important; }   /* Streamlit le pone «max-width: fit-content»: las tarjetas no llenaban el ancho */
[data-testid="stPopoverBody"] :is(.st-key-refrigeracion, .st-key-prioridad) div:has(> button) { display: grid !important; gap: 8px !important; }
[data-testid="stPopoverBody"] .st-key-refrigeracion div:has(> button) { grid-template-columns: repeat(4, 1fr); }
[data-testid="stPopoverBody"] .st-key-prioridad div:has(> button) { grid-template-columns: repeat(5, 1fr); }
[data-testid="stPopoverBody"] :is(.st-key-refrigeracion, .st-key-prioridad) button[data-variant="pills"] { height: 58px;
  border-radius: 14px !important; padding: 8px 6px !important; transition-property: background-color, border-color, color, box-shadow, transform; }
/* (Streamlit pone el icono aparte del texto, los dos dentro de span[data-has-shortcut]: se apilan) */
[data-testid="stPopoverBody"] :is(.st-key-refrigeracion, .st-key-prioridad) button span[data-has-shortcut] { display: flex !important;
  flex-direction: column; align-items: center; gap: 4px; }
[data-testid="stPopoverBody"] :is(.st-key-refrigeracion, .st-key-prioridad) button [data-testid="stIconMaterial"] { font-size: 21px !important; }
[data-testid="stPopoverBody"] :is(.st-key-refrigeracion, .st-key-prioridad) button p { white-space: nowrap; text-align: center;
  line-height: 1.1; font-size: 0.76rem !important; font-weight: 600; }
[data-testid="stPopoverBody"] :is(.st-key-refrigeracion, .st-key-prioridad) button[aria-checked="true"] {
  box-shadow: inset 0 0 0 1.5px var(--acento), 0 8px 18px -12px var(--acento); }
[data-testid="stPopoverBody"] :is(.st-key-refrigeracion, .st-key-prioridad) button:hover { transform: translateY(-1px); }
/* Debajo del deslizador de la inversión: sus extremos y qué tamaño es cada zona */
.escala { display: flex; justify-content: space-between; font-size: 0.66rem; color: var(--tenue); margin-top: -6px; }
/* Al pie: el mejor sitio con lo elegido, en vivo */
.mejor-vivo { display: flex; align-items: center; gap: 10px; margin-top: 6px; padding: 8px 12px; border-radius: 12px;
  font-size: 0.8rem; color: var(--suave); background: color-mix(in srgb, var(--oro) 12%, transparent);
  border: 1px solid color-mix(in srgb, var(--oro) 35%, transparent); }
.mejor-vivo b { color: var(--texto); font-weight: 600; }
.mejor-vivo .trofeo { width: 26px; height: 26px; border-radius: 8px; display: grid; place-items: center; flex: none; color: #3b2c00;
  background: linear-gradient(145deg, #fff1a6, var(--oro)); }
.datos-cpd { display: flex; align-items: center; gap: 16px; margin-top: 8px; font-size: 0.78rem; color: var(--suave); flex-wrap: wrap; }
.datos-cpd span:not(.cejilla) { display: inline-flex; align-items: center; gap: 5px; }
.datos-cpd b { color: var(--texto); font-weight: 600; font-variant-numeric: tabular-nums; }
.datos-cpd .material-symbols-rounded { color: var(--tenue); }
.datos-cpd small { margin-left: auto; font-size: 0.66rem; color: var(--tenue); }
.mejor-vivo .nota { margin-left: auto; font-family: var(--serif); font-weight: 400; font-size: 1.5rem; line-height: 1; color: var(--oro); }
.st-key-menu_arriba { justify-content: space-between; align-items: flex-start !important; }
.st-key-menu_arriba [data-testid="stBaseButton-tertiary"] { margin-top: 4px; font-size: 0.78rem; }
.menu-cabeza { border-bottom: none; padding-bottom: 0; }
.menu-cabeza .titulo-menu { font-size: 1.45rem; margin: 2px 0 1px; }
.menu-cabeza p { margin-top: 0; }
[data-testid="stPopoverBody"] [data-testid="stVerticalBlock"] { gap: 0.35rem !important; }
.paso-menu { display: flex; align-items: center; gap: 10px; margin: 6px 0 2px; }
.paso-menu .num { width: 22px; height: 22px; border-radius: 50%; display: grid; place-items: center; flex: none;
  font-size: 0.7rem; font-weight: 700; color: var(--acento); background: var(--acento-suave); }
.paso-menu .pregunta { font-size: 0.86rem; font-weight: 600; color: var(--texto); }
.paso-menu b { margin-left: auto; font-family: var(--serif); font-weight: 400; font-size: 1.6rem; line-height: 1;
  font-variant-numeric: tabular-nums; white-space: nowrap; }
.paso-menu b small { font-family: 'Inter', sans-serif; font-size: 0.74rem; color: var(--suave); font-weight: 500; margin-left: 4px; }
.info-refrigeracion { display: flex; flex-direction: column; gap: 6px; padding: 8px 12px; border-radius: 12px;
  background: var(--campo); border: 1px solid var(--borde); }
.info-refrigeracion p { margin: 0; font-size: 0.78rem; color: var(--suave); line-height: 1.45; text-wrap: pretty; }
.info-refrigeracion p b { color: var(--texto); font-weight: 600; }
.medidores { display: flex; align-items: center; gap: 18px; flex-wrap: wrap; }
.medidor { display: inline-flex; align-items: center; gap: 6px; font-size: 0.74rem; font-weight: 600; color: var(--texto); }
.medidor .puntos { display: inline-flex; gap: 3px; margin-left: 2px; }
.medidor .puntos i { width: 8px; height: 8px; border-radius: 50%; background: var(--borde-fuerte); }
.medidor.luz .puntos i.si { background: #e0a526; } .medidor.luz .material-symbols-rounded { color: #e0a526; }
.medidor.agua .puntos i.si { background: #4fb3d9; } .medidor.agua .material-symbols-rounded { color: #4fb3d9; }
.medidores small { margin-left: auto; font-size: 0.68rem; color: var(--tenue); }
.lo-que-pesa { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; font-size: 0.72rem; color: var(--tenue); }
.lo-que-pesa > span:first-child { margin-right: 2px; }
.lo-que-pesa .ficha { display: inline-flex; align-items: center; gap: 5px; padding: 3px 9px; border-radius: 999px;
  background: var(--campo); border: 1px solid var(--borde); color: var(--texto); font-size: 0.74rem; }
.lo-que-pesa .ficha b { color: var(--acento); font-weight: 600; margin-left: 2px; }
.menu-pie { display: flex; justify-content: space-between; align-items: baseline; margin-top: 6px; padding-top: 10px;
  border-top: 1px solid var(--borde); }
"""


_ASISTENTE = """
/* ================= Menú «Tu proyecto» como asistente (va el último) ================= */
[data-testid="stPopoverBody"] { width: 540px !important; padding: 20px 24px 18px !important; }
[data-testid="stPopoverBody"] [data-testid="stVerticalBlock"] { gap: 0.8rem !important; }   /* aire entre las cosas */
[class*="st-key-paso_menu_"] { animation: subir 320ms cubic-bezier(0.2, 0.7, 0.2, 1) both; }
.st-key-menu_arriba { justify-content: space-between; align-items: center !important; }
.asistente-cabeza { display: flex; align-items: center; gap: 14px; }
.asistente-cabeza .progreso { flex: 1; display: flex; gap: 6px; }
.asistente-cabeza .progreso i { flex: 1; height: 4px; border-radius: 4px; background: var(--borde-fuerte);
  transition: background-color 300ms; }
.asistente-cabeza .progreso i.hecho { background: var(--acento); }
.asistente-cabeza .progreso i.actual { background: linear-gradient(90deg, var(--acento), color-mix(in srgb, var(--acento) 40%, transparent)); }
.asistente-cabeza .cejilla { white-space: nowrap; }
.asistente-pregunta { font-family: var(--serif); font-size: 2rem; line-height: 1.05; letter-spacing: -0.01em; margin-top: 16px;
  text-wrap: balance; }
.asistente-ayuda { margin: 6px 0 4px; font-size: 0.84rem; color: var(--suave); line-height: 1.5; text-wrap: pretty; }
.cifra-grande { display: flex; align-items: baseline; gap: 12px; margin: 4px 0 2px; }
.cifra-grande b { font-family: var(--serif); font-weight: 400; font-size: 3.2rem; line-height: 1; font-variant-numeric: tabular-nums; }
.cifra-grande b small { font-family: 'Inter', sans-serif; font-size: 1rem; color: var(--suave); font-weight: 500; margin-left: 6px; }
.cifra-grande .pie { font-size: 0.8rem; color: var(--tenue); }
/* Opciones: años en 3 × 2; refrigeración en 2 × 2; prioridad en 3 + 2. Tarjetas grandes, con aire */
[data-testid="stPopoverBody"] .st-key-anios div:has(> button) { grid-template-columns: repeat(3, 1fr) !important; gap: 10px !important; }
[data-testid="stPopoverBody"] .st-key-anios button[data-variant="pills"] { height: 46px; border-radius: 12px !important; font-size: 0.95rem; }
[data-testid="stPopoverBody"] .st-key-refrigeracion div:has(> button) { grid-template-columns: repeat(2, 1fr) !important; gap: 10px !important; }
[data-testid="stPopoverBody"] .st-key-prioridad div:has(> button) { grid-template-columns: repeat(3, 1fr) !important; gap: 10px !important; }
[data-testid="stPopoverBody"] :is(.st-key-refrigeracion, .st-key-prioridad) button[data-variant="pills"] { height: 76px; }
[data-testid="stPopoverBody"] :is(.st-key-refrigeracion, .st-key-prioridad) button [data-testid="stIconMaterial"] { font-size: 24px !important; }
[data-testid="stPopoverBody"] :is(.st-key-refrigeracion, .st-key-prioridad) button p { font-size: 0.82rem !important; }
.info-refrigeracion { gap: 10px; padding: 12px 14px; }
.info-refrigeracion .lo-que-pesa { margin-top: 2px; }
/* Resultado */
.mejor-vivo { margin-top: 10px; padding: 14px 16px; gap: 14px; }
.mejor-vivo .trofeo { width: 40px; height: 40px; border-radius: 12px; }
.mejor-vivo > div { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.mejor-vivo > div b { font-family: var(--serif); font-weight: 400; font-size: 1.6rem; line-height: 1.05; color: var(--texto); }
.mejor-vivo > div small { font-size: 0.76rem; color: var(--suave); }
.mejor-vivo .nota { font-size: 2.4rem; }
.st-key-tu_eleccion { flex-wrap: wrap !important; gap: 8px !important; }
.st-key-tu_eleccion button { min-height: 34px !important; padding: 0 12px !important; border-radius: 999px !important; font-size: 0.8rem; }
.datos-cpd { margin-top: 4px; }
/* Atrás / Siguiente */
.st-key-menu_navegacion { justify-content: space-between; margin-top: 6px; padding-top: 14px; border-top: 1px solid var(--borde); }
.st-key-menu_navegacion [data-testid="stBaseButton-primary"] { background: var(--acento) !important; color: var(--panel-solido) !important;
  border: none !important; border-radius: 12px !important; min-height: 42px; padding: 0 20px !important; font-weight: 600;
  box-shadow: 0 8px 20px -10px var(--acento); transition-property: transform, box-shadow; transition-duration: 160ms; }
.st-key-menu_navegacion [data-testid="stBaseButton-primary"] * { color: var(--panel-solido) !important; }
.st-key-menu_navegacion [data-testid="stBaseButton-primary"]:hover { transform: translateY(-1px); box-shadow: 0 12px 24px -10px var(--acento); }
.st-key-menu_navegacion [data-testid="stBaseButton-secondary"] { min-height: 42px; border-radius: 12px !important; padding: 0 16px !important; }
.st-key-menu_navegacion [data-testid="stBaseButton-secondary"]:disabled { opacity: 0.35; }
"""


_MODO_REAL = """
/* ================= Modo Real (modelos) ================= */
.st-key-fuente_datos button[data-variant="segmented_control"]:last-child[aria-checked="true"] {
  background: rgba(217, 164, 65, 0.14) !important; color: color-mix(in srgb, #d9a441 85%, var(--texto)) !important; }
.st-key-barra .insignia.real { color: color-mix(in srgb, #d9a441 85%, var(--texto)) !important; }
.vivo.esperando, .vivo.esperando::after { background: #d9a441; }
.st-key-top .resumen { margin: -4px 0 12px; }
.modelos { display: flex; flex-direction: column; gap: 6px; padding-bottom: 24px; }
/* La lista de modelos se desplaza dentro de la tarjeta si no cabe (el botón queda arriba, siempre a la vista) */
.st-key-top > [data-testid="stElementContainer"]:has(.modelos) { flex: 1 1 0 !important; min-height: 0; overflow-y: auto;
  margin-top: 14px; scrollbar-width: thin; scrollbar-color: var(--borde-fuerte) transparent;
  -webkit-mask-image: linear-gradient(180deg, #000 calc(100% - 26px), transparent);
  mask-image: linear-gradient(180deg, #000 calc(100% - 26px), transparent); }
.modelo { display: grid; grid-template-columns: 10px minmax(0, 1fr) auto; align-items: start; gap: 10px; padding: 8px 11px;
  border-radius: 12px; background: var(--campo); border: 1px solid var(--borde); }
.modelo > i { width: 9px; height: 9px; border-radius: 50%; margin-top: 5px; background: #d9a441;
  box-shadow: 0 0 0 3px rgba(217, 164, 65, 0.18); }
.modelo.conectado > i { background: var(--acento); box-shadow: 0 0 0 3px var(--acento-suave); }
.modelo b { display: block; font-size: 0.84rem; font-weight: 600; }
.modelo small { display: block; font-size: 0.74rem; color: var(--suave); margin-top: 2px; line-height: 1.4; text-wrap: pretty; }
.modelo em { display: inline-block; margin-top: 5px; font-style: normal; font-size: 0.64rem; font-weight: 700; letter-spacing: 0.08em;
  text-transform: uppercase; color: color-mix(in srgb, #d9a441 85%, var(--texto)); }
.modelo .issue { font-family: 'JetBrains Mono', monospace; font-size: 0.74rem; color: var(--acento); padding: 2px 7px;
  border-radius: 6px; background: var(--acento-suave); }
.st-key-top [data-testid="stBaseButton-primary"] { background: var(--acento) !important; color: var(--panel-solido) !important;
  border: none !important; border-radius: 12px !important; min-height: 42px; font-weight: 600; }
.st-key-top [data-testid="stBaseButton-primary"] * { color: var(--panel-solido) !important; }
.mejor-vivo.pendiente { background: rgba(217, 164, 65, 0.08); border-color: rgba(217, 164, 65, 0.3); }
.mejor-vivo.pendiente .trofeo { background: rgba(217, 164, 65, 0.2); color: #d9a441; }
.mejor-vivo.pendiente small { white-space: normal; }
"""


_PERFIL = """
/* ================= Perfil: ajustes de datos y apariencia (va el último) ================= */
/* El círculo, arriba a la derecha (en modo Real, con un punto ámbar) */
.st-key-barra [class*="st-key-perfil"] { position: relative; }
.st-key-barra [class*="st-key-perfil"] [data-testid="stPopover"] button { width: 40px !important; min-width: 40px; height: 40px;
  min-height: 40px !important; padding: 0 !important; border-radius: 50% !important; justify-content: center;
  background: linear-gradient(145deg, color-mix(in srgb, var(--acento) 35%, var(--panel-solido)), var(--campo)) !important;
  box-shadow: inset 0 0 0 1px var(--borde-fuerte) !important; color: var(--texto) !important; }
.st-key-barra [class*="st-key-perfil"] [data-testid="stPopover"] button:hover { box-shadow: inset 0 0 0 1.5px var(--acento) !important; }
.st-key-barra [class*="st-key-perfil"] [data-testid="stPopover"] button p { justify-content: center; }
.st-key-barra [class*="st-key-perfil"] [data-testid="stPopover"] button p span[role="img"] { margin: 0 !important; font-size: 21px !important;
  color: var(--texto) !important; }
/* Sin flecha: no basta con ocultarla, su hueco (16 px) y el margen de −5 px empujaban la silueta 6,5 px a la izquierda */
.st-key-barra [class*="st-key-perfil"] [data-testid="stPopover"] button > div { margin: 0 !important; width: auto !important; }
.st-key-barra [class*="st-key-perfil"] [data-testid="stPopover"] button > div > div:not(:first-child) { display: none !important; }
.st-key-barra .st-key-perfil_real::after { content: ""; position: absolute; top: 1px; right: 1px; width: 10px; height: 10px;
  border-radius: 50%; background: #d9a441; box-shadow: 0 0 0 2px var(--panel-solido); pointer-events: none; }
/* El menú de ajustes: estrecho y con aire */
[data-testid="stPopoverBody"]:has(.st-key-ajustes) { width: 320px !important; padding: 18px 18px 16px !important; }
.st-key-ajustes { gap: 0.55rem !important; }
.ajustes-cabeza { display: flex; align-items: center; gap: 12px; padding-bottom: 14px; margin-bottom: 4px;
  border-bottom: 1px solid var(--borde); }
.ajustes-cabeza .avatar { width: 38px; height: 38px; border-radius: 50%; display: grid; place-items: center; flex: none;
  background: linear-gradient(145deg, color-mix(in srgb, var(--acento) 35%, var(--panel-solido)), var(--campo));
  box-shadow: inset 0 0 0 1px var(--borde-fuerte); }
.ajustes-cabeza b { display: block; font-family: var(--serif); font-weight: 400; font-size: 1.4rem; line-height: 1.05; }
.ajustes-cabeza small { display: block; font-size: 0.74rem; color: var(--suave); }
.ajustes-nota { margin: -2px 0 8px; font-size: 0.74rem; color: var(--suave); line-height: 1.45; text-wrap: pretty; }
/* Los dos selectores, a todo el ancho y con las dos opciones iguales */
.st-key-ajustes .stElementContainer:has([data-testid="stButtonGroup"]),
.st-key-ajustes [data-testid="stButtonGroup"] { width: 100% !important; }
.st-key-ajustes [data-testid="stButtonGroup"] div:has(> button) { display: grid !important; grid-template-columns: 1fr 1fr;
  width: 100% !important; max-width: none !important; gap: 6px !important; }
.st-key-ajustes button[data-variant="segmented_control"] { min-height: 40px; border-radius: 10px !important; justify-content: center; }
.st-key-fuente_datos button[data-variant="segmented_control"]:last-child[aria-checked="true"] {
  background: rgba(217, 164, 65, 0.14) !important; border-color: rgba(217, 164, 65, 0.6) !important;
  color: color-mix(in srgb, #d9a441 85%, var(--texto)) !important; }
"""


_PULIDO = """
/* ================= Pulido: todo centrado y nada que sobresalga (va lo último) ================= */
/* En las filas horizontales con texto, sin el −16 px que Streamlit pone debajo de cada texto: el bloque contaba
   como más bajo de lo que es, se centraba mal y se salía (el subtítulo de la marca asomaba por abajo) */
:is(.st-key-isla_marca, .st-key-isla_ajustes, .st-key-menu_arriba, .st-key-detalle_arriba, .st-key-tu_eleccion)
  [data-testid="stMarkdownContainer"] { margin-bottom: 0 !important; }
:is(.st-key-isla_marca, .st-key-isla_ajustes, .st-key-menu_arriba, .st-key-detalle_arriba)
  [data-testid="stMarkdownContainer"] > p { margin: 0 !important; }   /* el párrafo que envuelve el texto también tenía margen */
/* Las dos islas de la barra, iguales (medían 40 y 42 px) y con todo lo de dentro de 34 px, con el mismo aire
   arriba, abajo y a los lados: el círculo de perfil (40 px en 42) parecía salirse */
.st-key-isla_marca, .st-key-isla_ajustes { height: 46px !important; padding: 0 6px !important; align-items: center !important;
  flex-shrink: 0 !important; }
/* (su envoltorio medía 36 px y, como es flex, las encogía a esa altura) */
.st-key-barra [data-testid="stLayoutWrapper"]:has(> :is(.st-key-isla_marca, .st-key-isla_ajustes)) { height: 46px !important; }
.st-key-isla_marca { padding-left: 10px !important; }
.st-key-isla_marca, .st-key-isla_ajustes { border-radius: 23px !important; }   /* píldora: 17 (radio del círculo) + 6 de aire */
.st-key-barra button[data-variant="segmented_control"], .st-key-barra [data-testid="stPopover"] button {
  border-radius: 17px !important; }   /* concéntricos con la isla: así nada parece pegado al borde */
.st-key-barra button[data-variant="segmented_control"] { min-height: 34px !important; height: 34px; }
.st-key-barra [data-testid="stPopover"] button { min-height: 34px !important; height: 34px; }
.st-key-barra [class*="st-key-perfil"] [data-testid="stPopover"] button { width: 34px !important; min-width: 34px; height: 34px;
  min-height: 34px !important; }
.st-key-barra [class*="st-key-perfil"] [data-testid="stPopover"] button p span[role="img"] { font-size: 19px !important; }
.st-key-barra .st-key-perfil_real::after { top: 0; right: 0; width: 9px; height: 9px; }
/* Marca: el título y el subtítulo caben en la isla */
.st-key-isla_marca .marca { height: auto; min-height: 36px; }
.marca b { display: block; font-size: 1.5rem; line-height: 1; }
.marca small { margin-top: 2px; line-height: 1.1; }
/* Cabecera del menú del proyecto: «Restablecer» a la altura de «Tu proyecto» */
.st-key-menu_arriba [data-testid="stBaseButton-tertiary"] { margin-top: 0 !important; min-height: 24px !important; }
.st-key-menu_arriba .stElementContainer { margin: 0 !important; align-self: center; }
/* Cabecera de la tarjeta de la provincia: la ✕ a la altura del texto */
.st-key-detalle_arriba { align-items: center !important; }
.st-key-detalle_arriba .stElementContainer, .st-key-detalle_arriba [data-testid="stMarkdownContainer"] { margin: 0 !important; }
/* Botones de «Lo que has elegido» (resultado del asistente): el icono, del tamaño del texto y centrado */
.st-key-tu_eleccion button p { display: inline-flex; align-items: center; gap: 6px; }
.st-key-tu_eleccion button p span[role="img"] { font-size: 16px !important; line-height: 1; }
/* En general, los iconos dentro del texto de un botón, centrados en su línea */
button p span[role="img"] { vertical-align: middle; line-height: 1; }
"""


_LOGO = b64encode(
    (Path(__file__).with_name("assets") / "infrascope-logo.png").read_bytes()
).decode("ascii")

_RESPONSIVE = """
/* ================= Pantallas pequeñas y accesibilidad ================= */
/* El mapa sigue siendo el fondo; los paneles pasan a ocupar el ancho disponible. */
.st-key-barra { flex-wrap: nowrap !important; }
.st-key-controles_provincia {
  position: fixed !important; z-index: 20; top: var(--arriba); left: var(--m);
  right: calc(var(--m) + var(--ancho-ficha) + 10px); width: auto !important;
  display: grid !important; grid-template-columns: max-content minmax(0, 1fr);
  align-items: start; gap: 8px !important;
}
:root { --ancho-ficha: 380px; }
.st-key-detalle { width: var(--ancho-ficha) !important; }
.st-key-volver, .st-key-leyenda_p {
  min-width: 0; border: 1px solid var(--borde); border-radius: 16px; box-shadow: var(--sombra);
}
.st-key-volver { padding: 4px; }
.st-key-volver button { min-height: 40px !important; border: none !important;
  background: transparent !important; border-radius: 12px !important; }
.st-key-volver button:hover { background: var(--acento-suave) !important; color: var(--acento) !important; }
.st-key-leyenda_p { padding: 7px 10px !important; }
.leyenda-municipios ul {
  display: flex; flex-wrap: wrap; align-items: center; gap: 4px 12px;
  padding: 0; margin: 4px 0 0; list-style: none;
}
.leyenda-entrada {
  display: grid; grid-auto-flow: column; grid-template-columns: auto minmax(0, 1fr);
  align-items: center; gap: 6px; max-width: 100%; color: var(--suave); font-size: 0.76rem;
}
.leyenda-entrada span { white-space: normal; overflow-wrap: anywhere; }
.leyenda-entrada i { width: 11px; height: 11px; border-radius: 3px; box-shadow: inset 0 0 0 1px var(--borde-fuerte); }
.leyenda-entrada b { color: var(--texto); font-weight: 600; font-variant-numeric: tabular-nums; white-space: nowrap; }
.leyenda-entrada em { font-style: normal; width: 18px; height: 18px; border-radius: 50%; display: grid; place-items: center;
  font-size: 0.64rem; font-weight: 700; background: var(--panel-solido); color: var(--oro); box-shadow: inset 0 0 0 2px var(--oro); }
.leyenda-entrada .pueblo { width: 7px; height: 7px; border-radius: 50%; background: var(--texto); box-shadow: none; }
.st-key-barra, .st-key-detalle, .st-key-detalle > div, .st-key-detalle .nota .cifra {
  animation: none;
}
.st-key-inicio_espana button {
  height: 34px !important; min-height: 34px !important;
  padding: 0 7px 0 43px !important;
  background-image: var(--logo-infrascope) !important;
  background-repeat: no-repeat !important;
  background-position: 4px center !important;
  background-size: 32px 32px !important;
}
.st-key-inicio_espana button p {
  font: 1.5rem/1 "Instrument Serif", serif;
  text-align: left;
}
.st-key-inicio_espana button p::after {
  display: block; content: "Centros de datos · España";
  font: 600 0.6rem/1.1 Inter, sans-serif;
}
@media (max-width: 1050px) {
  :root { --m: 12px; --ancho-ficha: 360px; }
  .st-key-inicio_espana button p::after { display: none; }
  .st-key-barra [data-testid="stPopover"] button strong { margin-right: 5px; }
  .st-key-top { width: 320px !important; }
}
@media (max-width: 900px) {
  :root { --m: 8px; --barra: 48px; }
  .st-key-barra { left: var(--m) !important; right: var(--m) !important; gap: 6px !important; }
  .st-key-isla_marca { gap: 6px !important; padding: 0 6px !important; }
  .st-key-barra button[data-variant="segmented_control"] { padding: 0 8px !important; min-height: 32px !important; font-size: 0.72rem !important; }
  .st-key-isla_ajustes { gap: 4px !important; padding: 0 4px !important; }
  .st-key-barra [data-testid="stPopover"] button { padding: 0 10px !important; min-height: 34px !important; font-size: 0.72rem !important; }

  /* Portada y ficha se convierten en paneles inferiores para dejar visible el mapa. */
  .st-key-top { top: auto !important; bottom: var(--m) !important; left: var(--m) !important; right: var(--m) !important;
    width: auto !important; max-height: 48vh; max-height: 48svh; padding: 14px 14px 8px !important; border-radius: 18px; }
  .st-key-top .titular { font-size: clamp(1.7rem, 8vw, 2.2rem) !important; margin: 8px 0 10px; }
  .st-key-top .ganador { padding: 10px 12px; }
  .st-key-top .reparto { padding: 9px 0 7px; margin-bottom: 8px; }
  .st-key-top .pista-uso { padding-top: 6px; }
  .st-key-detalle { top: auto !important; bottom: var(--m) !important; left: var(--m) !important; right: var(--m) !important;
    width: auto !important; max-height: 48vh; max-height: 48svh; padding: 16px !important; border-radius: 18px; }
  .st-key-controles_provincia { right: var(--m); }
  .st-key-ir_canarias { bottom: calc(48vh + 14px) !important; right: var(--m) !important; }
  .st-key-vista_ranking { top: var(--arriba); left: var(--m); right: var(--m); bottom: var(--m); padding: 18px 14px !important;
    overflow: auto; border-radius: 18px; }
  .st-key-vista_ranking .fila-ranking { min-width: 780px; }
  .st-key-vista_ranking .titular { font-size: 2rem; }
  [data-testid="stPopoverBody"] { max-width: calc(100vw - 16px) !important; }
}
@media (max-width: 800px) {
  .st-key-isla_ajustes [data-testid="stPopover"] button p:has(code)
    span[aria-label="event icon"],
  .st-key-isla_ajustes [data-testid="stPopover"] button p:has(code)
    span[aria-label="event icon"] + strong { display: none !important; }
}
@media (max-width: 620px) {
  .st-key-inicio_espana button {
    width: 36px; padding: 0 !important; background-position: center !important;
  }
  .st-key-inicio_espana button p { clip-path: inset(50%); position: absolute; }
  .st-key-isla_ajustes [data-testid="stPopover"] button p:has(code)
    span[aria-label="payments icon"],
  .st-key-isla_ajustes [data-testid="stPopover"] button p:has(code)
    span[aria-label="payments icon"] + strong { display: none !important; }
}
@media (max-width: 390px) {
  .st-key-isla_marca .marca { display: none; }
  .st-key-isla_marca [data-testid="stImage"] { padding-right: 4px; }
  .st-key-barra button[data-variant="segmented_control"] { padding: 0 6px !important; }
  .st-key-top .eyebrow { font-size: 0.58rem; gap: 6px; }
  .st-key-top .fila { grid-template-columns: 22px minmax(0, 1fr) 52px 30px; gap: 6px; }
}
@media (max-width: 320px) {
  .st-key-isla_ajustes [data-testid="stPopover"] button:has(code) {
    width: 34px !important; min-width: 34px !important; padding: 0 !important;
  }
  .st-key-isla_ajustes [data-testid="stPopover"] button:has(code) > div {
    position: absolute; clip-path: inset(50%);
  }
  .st-key-isla_ajustes [data-testid="stPopover"] button:has(code)::after {
    content: "work_outline" / ""; font-family: "Material Symbols Rounded"; font-size: 19px;
  }
  .st-key-nav_vistas button[data-variant="segmented_control"] { padding-inline: 4px !important; gap: 4px; }
  .st-key-controles_provincia { grid-template-columns: minmax(0, 1fr); gap: 4px !important; }
  .st-key-controles_provincia .st-key-volver { justify-self: start; }
}
@media (prefers-reduced-motion: reduce) {
  .st-key-barra button, .st-key-controles_provincia button { transition: none !important; }
}
@media (max-height: 500px) {
  .st-key-top, .st-key-detalle { max-height: 40svh !important; overflow-y: auto !important; }
  [data-testid="stPopoverBody"] {
    max-height: calc(100dvh - var(--arriba) - 8px) !important;
    overflow-y: auto !important;
  }
  .st-key-ir_canarias { bottom: calc(40svh + 14px) !important; }
}
/* Selector de apariencia: las dos opciones conservan su nombre y el modo activo destaca con relleno sólido. */
.st-key-ajustes .st-key-estilo button[data-variant="segmented_control"] {
  min-height: 46px !important; border: 1px solid var(--borde-fuerte) !important; border-radius: 12px !important;
  background: var(--campo) !important; color: var(--texto) !important; font-weight: 600 !important;
  transition: background-color 160ms ease, border-color 160ms ease, color 160ms ease, box-shadow 160ms ease;
}
.st-key-ajustes .st-key-estilo button[data-variant="segmented_control"]:hover {
  border-color: var(--acento) !important; background: var(--acento-suave) !important;
}
.st-key-ajustes .st-key-estilo button[data-variant="segmented_control"][aria-checked="true"] {
  border-color: var(--acento) !important; background: var(--acento) !important; color: var(--panel-solido) !important;
  box-shadow: 0 3px 10px color-mix(in srgb, var(--acento) 28%, transparent) !important;
}
.st-key-ajustes .st-key-estilo button[data-variant="segmented_control"] * { color: inherit !important; }
.st-key-ajustes [data-testid="stCaptionContainer"] { margin-top: -5px; }
.st-key-ajustes [data-testid="stCaptionContainer"] p { color: var(--suave) !important; font-size: 0.75rem !important; }
/* El foco de teclado queda visible incluso en los botones transparentes de las filas. */
[class*="st-key-fila_"] button:focus-visible, .stApp button:focus-visible, .stApp a:focus-visible {
  outline: 2px solid var(--acento) !important; outline-offset: 3px !important; }
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after { scroll-behavior: auto !important; animation-duration: 0.01ms !important;
    animation-iteration-count: 1 !important; transition-duration: 0.01ms !important; }
}
"""


def inyectar_css(estilo):
    # Las fuentes van con @import dentro del <style>: st.html quita las etiquetas <link>
    logo = f":root{{--logo-infrascope:url(data:image/png;base64,{_LOGO})}}"
    st.html(f"<style>@import url('{FUENTES}');{logo}{_variables(estilo)}{_BASE}{_PIEZAS}{_CONTROLES}{_INTERFAZ}{_PANEL_Y_BARRA}{_MENU}{_ASISTENTE}{_MODO_REAL}{_PERFIL}{_PULIDO}{_RESPONSIVE}</style>")
