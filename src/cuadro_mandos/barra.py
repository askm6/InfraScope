"""Barra superior: marca, pantallas (Mapa / Ranking), menú «Tu proyecto» con los parámetros del CPD y
botón de modo oscuro/claro. Los parámetros viven en un menú desplegable para que el mapa ocupe
toda la pantalla."""
import math
from html import escape

import streamlit as st

from src.cuadro_mandos import componentes as ui
from src.cuadro_mandos import datos
from src.cuadro_mandos import estado
from src.cuadro_mandos import modelos_reales
from src.cuadro_mandos.datos import CLAVE_FUENTE, Fuente, Proyecto, c
from src.cuadro_mandos.estilo import CLAVE_ESTILO, Estilo

PRIORIDAD = {
    c.Prioridad.EQUILIBRADA: ":material/balance: Equilibrada", c.Prioridad.ENERGIA_VERDE: ":material/eco: Renovable",
    c.Prioridad.CONECTIVIDAD: ":material/cell_tower: Conectividad",
    c.Prioridad.REFRIGERACION: ":material/water_drop: Agua y clima", c.Prioridad.BAJO_RIESGO: ":material/shield: Bajo riesgo",
}
PRIORIDAD_CORTA = {p: texto.split(": ", 1)[1] for p, texto in PRIORIDAD.items()}
PANTALLA = {estado.Pantalla.MAPA: ":material/public: Mapa", estado.Pantalla.RANKING: ":material/leaderboard: Ranking",
            estado.Pantalla.COMPARAR: ":material/compare_arrows: Comparar",
            estado.Pantalla.PREVISIONES: ":material/timeline: Previsiones",
            estado.Pantalla.MODELOS: ":material/fact_check: Modelos"}
INVERSION, ANIOS, REFRIGERACION, PRIORIDAD_CLAVE = "inversion", "anios", "refrigeracion", "prioridad"
DEFECTO = {INVERSION: 20, ANIOS: 10, REFRIGERACION: c.Refrigeracion.EVAPORATIVA, PRIORIDAD_CLAVE: c.Prioridad.EQUILIBRADA}


def _sin_vacio(clave, defecto):
    """Callback: si se vuelve a pulsar la opción elegida (y queda vacía), se mantiene la anterior."""
    anterior = f"{clave}__anterior"
    if st.session_state[clave] is None:
        st.session_state[clave] = st.session_state.get(anterior, defecto)
    st.session_state[anterior] = st.session_state[clave]


REFRIGERACION_ICONO = {c.Refrigeracion.AIRE: "air", c.Refrigeracion.EVAPORATIVA: "humidity_high",
                       c.Refrigeracion.ADIABATICA: "mist", c.Refrigeracion.INMERSION: "water"}
# Inversión: un solo deslizador con paradas sensatas (antes iba de 5 a 1.000 M€ en línea recta y 20 M€ quedaba
# pegado a la izquierda; además había atajos para lo mismo)
PARADAS_INVERSION = (5, 10, 15, 20, 30, 40, 50, 75, 100, 150, 200, 300, 500, 750, 1000)
ANIOS_OPCIONES = (5, 10, 15, 20, 25, 30)               # años de funcionamiento: botones, más fácil que un deslizador
# Cada refrigeración contada sin tecnicismos (el PUE y los litros salen debajo, en pequeño)
REFRIGERACION_TEXTO = {
    c.Refrigeracion.AIRE: "Ventiladores con aire de fuera: casi no usa agua, pero es la que más luz gasta.",
    c.Refrigeracion.EVAPORATIVA: "Enfría evaporando agua: gasta menos luz que el aire, pero es la que más agua usa.",
    c.Refrigeracion.ADIABATICA: "Solo moja el aire cuando hace calor: un buen equilibrio entre luz y agua.",
    c.Refrigeracion.INMERSION: "Los servidores van sumergidos en un líquido: la que menos luz y agua gasta.",
}
PUNTOS_MEDIDOR = 5
# Cada prioridad contada en una frase (a qué da más peso)
PRIORIDAD_TEXTO = {
    c.Prioridad.EQUILIBRADA: "Reparte el peso entre todo: energía, agua, clima, red, riesgos…",
    c.Prioridad.ENERGIA_VERDE: "Da más peso a la energía: que haya luz renovable, barata y cerca.",
    c.Prioridad.CONECTIVIDAD: "Da más peso a la red: buena conexión y cerca de ciudades y carreteras.",
    c.Prioridad.REFRIGERACION: "Da más peso a enfriar bien: clima fresco y agua disponible.",
    c.Prioridad.BAJO_RIESGO: "Da más peso a la seguridad del terreno: pocos riesgos naturales.",
}
# El asistente: una pregunta por paso (y al final, el resultado)
PASO = "paso_menu"
PREGUNTAS = ("¿Cuánto vas a invertir?", "¿Cuántos años va a funcionar?", "¿Cómo se enfría?",
             "¿Qué es lo más importante para ti?")
AYUDAS = ("Lo que cuesta montarlo. Cuanto más inviertes, más grande es el centro de datos.",
          "Sirve para calcular cuánta luz y agua gastará en ese tiempo.",
          "Los servidores se calientan mucho. Elige cómo se enfrían:",
          "Según lo que te importe, unos sitios salen mejor que otros.")
TOTAL_PASOS = len(PREGUNTAS)
CRITERIOS_EN_LA_PISTA = 3                              # bajo la prioridad: los criterios que más pesan


def _iniciar():
    """Valores por defecto en la sesión: así los controles no llevan valor inicial propio y Restablecer
    puede cambiarlos."""
    for clave, valor in DEFECTO.items():
        st.session_state.setdefault(clave, valor)
    st.session_state.setdefault(PASO, 0)
    if st.session_state[INVERSION] not in PARADAS_INVERSION:          # (de una sesión con el deslizador de antes)
        st.session_state[INVERSION] = min(PARADAS_INVERSION, key=lambda v: abs(v - st.session_state[INVERSION]))


def _fuente():
    return st.session_state.get(CLAVE_FUENTE) or Fuente.PREVIA


def _actual(clave):
    return st.session_state.get(clave) or DEFECTO[clave]


def _resumen():
    """Texto del botón del proyecto (en Markdown): la etiqueta «Tu proyecto» (va como código para darle forma
    de etiqueta con CSS) y lo principal, la inversión y los años (la refrigeración y la prioridad se ven al
    abrirlo: en la barra había demasiada información)."""
    return (f"`Tu proyecto` :material/payments: **{ui.numero(_actual(INVERSION), 0)} M€** "
            f":material/event: **{_actual(ANIOS)} años**")


def _ir_a(paso):
    """Callback de los botones del asistente."""
    st.session_state[PASO] = paso


def _cabeza_paso(numero):
    """Arriba de cada paso: la barra de progreso, «Paso N de 4», la pregunta en grande y una frase de ayuda."""
    barras = "".join(f"<i class='{'hecho' if i < numero else 'actual' if i == numero else ''}'></i>"
                     for i in range(TOTAL_PASOS))
    final = numero >= TOTAL_PASOS
    contador = "Listo" if final else f"Paso {numero + 1} de {TOTAL_PASOS}"
    pregunta = "Tu resultado" if final else PREGUNTAS[numero]
    ayuda = ("Esto es lo que sale con lo que has elegido. El mapa ya está al día: puedes cerrar esta ventana."
             if final else AYUDAS[numero])
    return (f"<div class='asistente-cabeza'><div class='progreso'>{barras}</div><span class='cejilla'>{contador}</span></div>"
            f"<div class='asistente-pregunta'>{pregunta}</div><p class='asistente-ayuda'>{ayuda}</p>")


def _cifra_grande(valor, unidad, pie=""):
    pie_html = f"<small class='pie'>{pie}</small>" if pie else ""
    return f"<div class='cifra-grande'><b>{valor}<small>{unidad}</small></b>{pie_html}</div>"


def _coma(numero, decimales=2):
    return f"{numero:.{decimales}f}".replace(".", ",")


def _nivel(valor, valores):
    """De 1 a PUNTOS_MEDIDOR: dónde cae un valor entre el mínimo y el máximo de todas las opciones."""
    bajo, alto = min(valores), max(valores)
    return 1 + math.floor((valor - bajo) / (alto - bajo) * (PUNTOS_MEDIDOR - 1) + 0.5)


def _medidor(icono, nombre, nivel):
    puntos = "".join(f"<i class='{'si' if i < nivel else ''}'></i>" for i in range(PUNTOS_MEDIDOR))
    return (f"<span class='medidor {nombre.lower()}' title='{nivel} de {PUNTOS_MEDIDOR}'>{ui.icono(icono, 15)}"
            f"{nombre}<span class='puntos'>{puntos}</span></span>")


def _info_refrigeracion(refrigeracion):
    """Qué es la refrigeración elegida, en una frase, y cuánta luz y agua gasta comparada con las demás."""
    todas = list(c.Refrigeracion)
    luz = _nivel(refrigeracion.pue, [r.pue for r in todas])
    agua = _nivel(refrigeracion.wue_l_kwh, [r.wue_l_kwh for r in todas])
    return (f"<div class='info-refrigeracion'><p><b>{escape(refrigeracion.etiqueta)}.</b> "
            f"{REFRIGERACION_TEXTO[refrigeracion]}</p><div class='medidores'>{_medidor('bolt', 'Luz', luz)}"
            f"{_medidor('water_drop', 'Agua', agua)}<small>PUE {_coma(refrigeracion.pue)} · "
            f"{_coma(refrigeracion.wue_l_kwh)} L de agua por kWh</small></div></div>")


def aviso_pesos_a_cero(prioridad):
    return (f"Todos los pesos están a 0 y así no hay nota: se usan los de «{PRIORIDAD_CORTA[prioridad]}» "
            "hasta que subas alguno.")


def _pesos(prioridad):
    """Los pesos (que suman 1) y, si los elegidos no valen (todos a 0), el aviso de qué se usa en su lugar:
    nunca se cambian a escondidas."""
    with st.expander("Ajustar a mano el peso de cada criterio", icon=":material/tune:"):
        pesos = {d: st.slider(f":material/{ui.ICONO_DIMENSION[d]}: {d.etiqueta}", 0, 100, round(p * 100),
                              key=f"peso_{prioridad.name}_{d.name}")
                 for d, p in prioridad.pesos.items()}
        if sum(pesos.values()) == 0:
            ui.html(ui.nota_aviso(aviso_pesos_a_cero(prioridad)))
            return c.normalizar_pesos(prioridad.pesos), aviso_pesos_a_cero(prioridad)
    return c.normalizar_pesos(pesos), ""


def _lo_que_mas_pesa(pesos):
    primeros = sorted(pesos.items(), key=lambda par: -par[1])[:CRITERIOS_EN_LA_PISTA]
    fichas = "".join(f"<span class='ficha'>{ui.icono(ui.ICONO_DIMENSION[d], 14)}{d.etiqueta}<b>{p * 100:.0f} %</b></span>"
                     for d, p in primeros)
    return f"<div class='lo-que-pesa'><span>Lo que más pesa</span>{fichas}</div>"


def _datos_cpd(proyecto):
    """Lo que sale del proyecto, en una línea: potencia, electricidad y agua al año (estimaciones orientativas)."""
    agua_m3 = proyecto.potencia_mw * c.UTILIZACION_MEDIA * c.HORAS_ANIO * proyecto.refrigeracion.wue_l_kwh
    piezas = [("bolt", ui.numero(proyecto.potencia_mw), "MW"),
              ("electric_meter", ui.numero(proyecto.energia_gwh_anual), "GWh/año"),
              ("water_drop", ui.numero(agua_m3 / 1000), "mil m³/año")]
    return ("<div class='datos-cpd'><span class='cejilla'>Tu centro de datos</span>" + "".join(
        f"<span>{ui.icono(icono, 15)}<b>{valor}</b> {unidad}</span>" for icono, valor, unidad in piezas)
        + "<small>estimación orientativa</small></div>")


def _restablecer():
    """Callback: vuelve a los valores de partida (y quita los pesos ajustados a mano)."""
    for clave, valor in DEFECTO.items():
        st.session_state[clave] = valor
        st.session_state[f"{clave}__anterior"] = valor
    for clave in [k for k in st.session_state if str(k).startswith("peso_")]:
        del st.session_state[clave]
    st.session_state[PASO] = 0


def _menu_proyecto():
    """El menú del proyecto como asistente: una pregunta cada vez y, al final, el resultado. Todas las preguntas
    se dibujan siempre y el CSS solo enseña la del paso actual: si un control deja de dibujarse, Streamlit
    borra su valor y se perdería lo elegido."""
    _iniciar()
    paso = st.session_state[PASO]
    with st.popover(_resumen()):
        st.html("<style>[class*='st-key-paso_menu_']:not(.st-key-paso_menu_%d),"
                "[data-testid='stLayoutWrapper']:has(> [class*='st-key-paso_menu_']:not(.st-key-paso_menu_%d))"
                " { display: none !important; }</style>" % (paso, paso))
        with st.container(horizontal=True, key="menu_arriba"):
            ui.html("<span class='cejilla'>Tu proyecto</span>")
            st.button("Restablecer", icon=":material/restart_alt:", type="tertiary", key="restablecer",
                      on_click=_restablecer, help="Volver a los valores de partida y al primer paso")
        with st.container(key="paso_menu_0"):
            ui.html(_cabeza_paso(0) + _cifra_grande(ui.numero(_actual(INVERSION), 0), "M€",
                                                     f"unos {ui.numero(_actual(INVERSION) / c.MEUR_POR_MW)} MW de potencia"))
            # value= con el valor actual: el contenido del menú no se monta en el navegador hasta abrirlo, y el
            # deslizador arrancaba en su mínimo (5 M€); al tocar otra cosa del menú lo mandaba y la inversión se perdía
            inversion = st.select_slider("Inversión inicial", PARADAS_INVERSION, value=_actual(INVERSION), key=INVERSION,
                                         format_func=lambda v: f"{ui.numero(v, 0)} M€", label_visibility="collapsed")
            ui.html("<div class='escala'><span>5 M€</span><span>pequeño · mediano · grande</span><span>1.000 M€</span></div>")
        with st.container(key="paso_menu_1"):
            ui.html(_cabeza_paso(1) + _cifra_grande(_actual(ANIOS), "años"))
            anios = st.pills("Años de funcionamiento", ANIOS_OPCIONES, key=ANIOS, format_func=str,
                             label_visibility="collapsed", on_change=_sin_vacio,
                             args=(ANIOS, DEFECTO[ANIOS])) or DEFECTO[ANIOS]
        with st.container(key="paso_menu_2"):
            ui.html(_cabeza_paso(2))
            refrigeracion = st.pills(
                "Refrigeración", list(c.Refrigeracion), key=REFRIGERACION, label_visibility="collapsed",
                format_func=lambda r: f":material/{REFRIGERACION_ICONO[r]}: {r.etiqueta.split(' ')[0]}",
                on_change=_sin_vacio, args=(REFRIGERACION, DEFECTO[REFRIGERACION])) or DEFECTO[REFRIGERACION]
            ui.html(_info_refrigeracion(refrigeracion))
        with st.container(key="paso_menu_3"):
            ui.html(_cabeza_paso(3))
            prioridad = st.pills("Prioridad", list(c.Prioridad), format_func=PRIORIDAD.get, key=PRIORIDAD_CLAVE,
                                 label_visibility="collapsed", on_change=_sin_vacio,
                                 args=(PRIORIDAD_CLAVE, DEFECTO[PRIORIDAD_CLAVE])) or DEFECTO[PRIORIDAD_CLAVE]
            pista = st.empty()
            pesos, aviso = _pesos(prioridad)
            with pista:
                ui.html(f"<div class='info-refrigeracion'><p><b>{escape(PRIORIDAD_CORTA[prioridad])}.</b> "
                        f"{PRIORIDAD_TEXTO[prioridad]}</p>{_lo_que_mas_pesa(pesos)}</div>")
        proyecto = Proyecto(inversion, anios, refrigeracion, datos.pesos_como_tupla(pesos), fuente=_fuente(),
                            prioridad=prioridad.name, aviso=aviso)
        with st.container(key="paso_menu_4"):
            try:
                mejor = _mejor_en_vivo(datos.provincias(proyecto).iloc[0])
            except modelos_reales.ModelosPendientes as faltan:        # modo Real sin los modelos
                mejor = _sin_resultado(faltan.pendientes)
            ui.html(_cabeza_paso(4) + mejor)
            ui.html("<span class='cejilla'>Lo que has elegido · pulsa para cambiarlo</span>")
            with st.container(horizontal=True, key="tu_eleccion"):
                eleccion = (f":material/payments: {ui.numero(inversion, 0)} M€", f":material/event: {anios} años",
                            f":material/{REFRIGERACION_ICONO[refrigeracion]}: {refrigeracion.etiqueta.split(' (')[0]}",
                            PRIORIDAD[prioridad])
                for i, texto in enumerate(eleccion):
                    st.button(texto, key=f"ir_paso_{i}", on_click=_ir_a, args=(i,))
            ui.html(_datos_cpd(proyecto))
        with st.container(horizontal=True, key="menu_navegacion"):
            if paso < TOTAL_PASOS:
                st.button("Atrás", icon=":material/arrow_back:", key="menu_atras", disabled=paso == 0,
                          on_click=_ir_a, args=(paso - 1,))
                st.button("Ver resultado" if paso == TOTAL_PASOS - 1 else "Siguiente", icon=":material/arrow_forward:",
                          icon_position="right", type="primary", key="menu_siguiente", on_click=_ir_a, args=(paso + 1,))
            else:
                st.button("Cambiar algo", icon=":material/arrow_back:", key="menu_atras", on_click=_ir_a,
                          args=(TOTAL_PASOS - 1,))
    return proyecto


def _sin_resultado(pendientes):
    """En modo Real, mientras falten modelos: no hay mejor sitio (no se inventa)."""
    faltan = " y ".join(f"{m.nombre} ({m.issue})" for m in pendientes)
    return (f"<div class='mejor-vivo pendiente'><span class='trofeo'>{ui.icono('hourglass_top', 20)}</span>"
            f"<div><span class='cejilla'>Modo real</span><b>Aún sin resultado</b><small>Falta conectar {faltan}."
            "</small></div></div>")


def _mejor_en_vivo(mejor):
    """El mejor sitio con lo elegido (el ranking está en caché por proyecto: el mapa lo reutiliza)."""
    return (f"<div class='mejor-vivo'><span class='trofeo'>{ui.icono('trophy', 20)}</span>"
            f"<div><span class='cejilla'>El mejor sitio para tu centro de datos</span>"
            f"<b>{escape(mejor['municipio_recomendado'])}</b><small>{escape(mejor['provincia'])} · "
            f"con lo que has elegido</small></div><b class='nota'>{ui.numero(mejor['nota'])}</b></div>")


def dibujar():
    """Devuelve la pantalla elegida y el proyecto del usuario."""
    with st.container(key="barra", horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"):
        with st.container(key="isla_marca", horizontal=True, vertical_alignment="center", width="content"):
            ui.html("<div class='marca'><div class='logo'>" + ui.icono("dns", 18) + "</div>"
                    "<div><b>InfraScope</b><small>Centros de datos · España</small></div></div>")
            pantalla = st.segmented_control(
                "Pantalla", list(estado.Pantalla), key=estado.PANTALLA, format_func=PANTALLA.get,
                label_visibility="collapsed", on_change=_sin_vacio, args=(estado.PANTALLA, estado.Pantalla.MAPA))
        with st.container(key="isla_ajustes", horizontal=True, vertical_alignment="center", width="content"):
            proyecto = _menu_proyecto()
            _menu_perfil()
    return pantalla or estado.Pantalla.MAPA, proyecto


def _menu_perfil():
    """Un círculo de perfil arriba a la derecha que abre los ajustes: de dónde salen los datos (vista previa o
    los modelos reales) y la apariencia (oscuro o claro). Antes estaban en la barra y había demasiada
    información; en modo Real, el círculo lleva un punto ámbar. Los dos selectores llevan default= con el
    valor actual: el contenido del menú no se monta en el navegador hasta abrirlo y volverían al de partida."""
    real = _fuente() is Fuente.REAL
    conectados = sum(modelos_reales.conectado(m) for m in modelos_reales.MODELOS)
    with st.container(key="perfil_real" if real else "perfil"):
        with st.popover(":material/person:", help="Ajustes: datos y apariencia"):
            with st.container(key="ajustes"):
                ui.html("<div class='ajustes-cabeza'><span class='avatar'>" + ui.icono("person", 20) + "</span>"
                        "<div><b>Ajustes</b><small>Cómo quieres ver la app</small></div></div>"
                        "<span class='cejilla'>Datos</span>")
                st.segmented_control("Datos", list(Fuente), key=CLAVE_FUENTE, default=_fuente(),
                                     format_func=lambda f: f":material/{f.icono}: {f.etiqueta}",
                                     label_visibility="collapsed", on_change=_sin_vacio, args=(CLAVE_FUENTE, Fuente.PREVIA))
                nota = (f"Con los modelos del proyecto: {conectados} de {len(modelos_reales.MODELOS)} modelos conectados."
                        if real else "Datos de ejemplo: la nota y los costes son provisionales.")
                ui.html(f"<p class='ajustes-nota'>{nota}</p><span class='cejilla'>Apariencia</span>")
                st.segmented_control("Modo", list(Estilo), key=CLAVE_ESTILO, default=Estilo.actual(),
                                     format_func=lambda e: f"{e.icono} {e.etiqueta}", label_visibility="collapsed",
                                     on_change=_sin_vacio, args=(CLAVE_ESTILO, Estilo.OSCURO))
