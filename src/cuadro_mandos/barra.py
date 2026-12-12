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
from src.cuadro_mandos.datos import Fuente, Proyecto, c
from src.cuadro_mandos.estilo import CLAVE_ESTILO, Estilo
from src.cuadro_mandos.idioma import CLAVE_IDIOMA, traducir as tr

PRIORIDAD = {
    c.Prioridad.EQUILIBRADA: ":material/balance: Equilibrada", c.Prioridad.ENERGIA_VERDE: ":material/eco: Renovable",
    c.Prioridad.CONECTIVIDAD: ":material/cell_tower: Conectividad",
    c.Prioridad.REFRIGERACION: ":material/water_drop: Agua y clima", c.Prioridad.BAJO_RIESGO: ":material/shield: Bajo riesgo",
}
PRIORIDAD_CORTA = {p: texto.split(": ", 1)[1] for p, texto in PRIORIDAD.items()}
PANTALLA = {estado.Pantalla.MAPA: ":material/public: Mapa", estado.Pantalla.RANKING: ":material/leaderboard: Ranking"}
INVERSION, ANIOS, REFRIGERACION, PRIORIDAD_CLAVE = "inversion", "anios", "refrigeracion", "prioridad"
COMPONENTES = "componentes"       # ¿el precio de los componentes entra en el cálculo económico? (False = como siempre)
DEFECTO = {INVERSION: 20, ANIOS: 10, REFRIGERACION: c.Refrigeracion.EVAPORATIVA, PRIORIDAD_CLAVE: c.Prioridad.EQUILIBRADA,
           COMPONENTES: False}
COMPONENTES_OPCIONES = {False: ":material/visibility_off: Sin incluir", True: ":material/add_shopping_cart: Incluyendo"}
COMPONENTES_TEXTO = {
    False: "El desglose se ve, pero su precio no entra en la inversión: el VAN, la TIR y la recuperación usan la "
           "inversión que has elegido.",
    True: "El precio de los componentes entra en la inversión inicial (el mayor entre lo que has elegido y su coste, "
          "sin sumarlos): el VAN, la TIR y la recuperación se calculan con ella.",
}


def _opcion(texto):
    icono, etiqueta = texto.split(": ", 1)
    return f"{icono}: {tr(etiqueta)}"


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
ANIOS_OPCIONES = tuple(range(5, modelos_reales.HORIZONTE_PLAZOS_ANIOS + 1))                      # plazos para recuperar la inversión: botones, más fácil que un deslizador


def _plazo_minimo(inversion_meur, refrigeracion, con_componentes=False):
    """Años exactos (p. ej. 31,1) en los que el simulador recupera la inversión elegida con la refrigeración
    elegida, con los precios de los componentes incluidos. 0 si no hay dato (simulador sin conectar o sin
    recuperación): entonces no se bloquea nada."""
    return modelos_reales.plazo_recuperacion_anios(inversion_meur, refrigeracion, con_componentes) or 0


def _plazos_posibles():
    """Los plazos que se pueden elegir: de 5 a 50 años. Los menores que _plazo_minimo() se pueden mover con el
    deslizador pero salen en rojo y no dejan seguir (no son realistas)."""
    return ANIOS_OPCIONES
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
PREGUNTAS = ("¿Cuánto vas a invertir?", "¿En cuántos años quieres recuperar la inversión?", "¿Cómo se enfría?",
             "¿Qué es lo más importante para ti?")
AYUDAS = ("Lo que cuesta montarlo. Cuanto más inviertes, más grande es el centro de datos.",
          "Es tu objetivo: te decimos si cada sitio lo cumple. El centro sigue funcionando después.",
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
    """La app usa siempre los modelos del proyecto (modo Real): la vista previa ya no se puede elegir (#91)."""
    return Fuente.REAL


def _actual(clave):
    return st.session_state.get(clave) or DEFECTO[clave]


def _resumen():
    """Texto del botón del proyecto (en Markdown): la etiqueta «Tu proyecto» (va como código para darle forma
    de etiqueta con CSS) y lo principal, la inversión y los años (la refrigeración y la prioridad se ven al
    abrirlo: en la barra había demasiada información)."""
    plazo = tr("recuperar en {anios} años", anios=_actual(ANIOS))
    return (f"`{tr('Tu proyecto')}` :material/payments: **{ui.numero(_actual(INVERSION), 0)} M€** "
            f":material/event: **{plazo}**")


def _ir_a(paso):
    """Callback de los botones del asistente."""
    st.session_state[PASO] = paso


def _cabeza_paso(numero):
    """Arriba de cada paso: la barra de progreso, «Paso N de 4», la pregunta en grande y una frase de ayuda."""
    barras = "".join(f"<i class='{'hecho' if i < numero else 'actual' if i == numero else ''}'></i>"
                     for i in range(TOTAL_PASOS))
    final = numero >= TOTAL_PASOS
    contador = tr("Listo") if final else tr("Paso {paso} de {total}", paso=numero + 1, total=TOTAL_PASOS)
    pregunta = tr("Tu resultado" if final else PREGUNTAS[numero])
    ayuda = tr("Esto es lo que sale con lo que has elegido. El mapa ya está al día: puedes cerrar esta ventana."
               if final else AYUDAS[numero])
    return (f"<div class='asistente-cabeza'><div class='progreso'>{barras}</div><span class='cejilla'>{contador}</span></div>"
            f"<div class='asistente-pregunta'>{pregunta}</div><p class='asistente-ayuda'>{ayuda}</p>")


def _cifra_grande(valor, unidad, pie=""):
    pie_html = f"<small class='pie'>{pie}</small>" if pie else ""
    return f"<div class='cifra-grande'><b>{valor}<small>{unidad}</small></b>{pie_html}</div>"


def _coma(numero, decimales=2):
    return ui.numero(numero, decimales)


def _nivel(valor, valores):
    """De 1 a PUNTOS_MEDIDOR: dónde cae un valor entre el mínimo y el máximo de todas las opciones."""
    bajo, alto = min(valores), max(valores)
    return 1 + math.floor((valor - bajo) / (alto - bajo) * (PUNTOS_MEDIDOR - 1) + 0.5)


def _medidor(icono, nombre, nivel):
    puntos = "".join(f"<i class='{'si' if i < nivel else ''}'></i>" for i in range(PUNTOS_MEDIDOR))
    return (f"<span class='medidor {nombre.lower()}' title='{nivel} de {PUNTOS_MEDIDOR}'>{ui.icono(icono, 15)}"
            f"{tr(nombre)}<span class='puntos'>{puntos}</span></span>")


def _info_refrigeracion(refrigeracion):
    """Qué es la refrigeración elegida, en una frase, y cuánta luz y agua gasta comparada con las demás."""
    todas = list(c.Refrigeracion)
    luz = _nivel(refrigeracion.pue, [r.pue for r in todas])
    agua = _nivel(refrigeracion.wue_l_kwh, [r.wue_l_kwh for r in todas])
    return (f"<div class='info-refrigeracion'><p><b>{escape(tr(refrigeracion.etiqueta))}.</b> "
            f"{tr(REFRIGERACION_TEXTO[refrigeracion])}</p><div class='medidores'>{_medidor('bolt', 'Luz', luz)}"
            f"{_medidor('water_drop', 'Agua', agua)}<small>PUE {_coma(refrigeracion.pue)} · "
            f"{_coma(refrigeracion.wue_l_kwh)} {tr('L de agua por kWh')}</small></div></div>")


def _pesos(prioridad):
    with st.expander(tr("Ajustar a mano el peso de cada criterio"), icon=":material/tune:"):
        pesos = {}
        for d, p in prioridad.pesos.items():
            clave = f"peso_{prioridad.name}_{d.name}"
            st.session_state.setdefault(clave, round(p * 100))
            actual = st.session_state[clave]
            pesos[d] = st.slider(f":material/{ui.ICONO_DIMENSION[d]}: {tr(d.etiqueta)} · {actual} %",
                                  0, 100, key=clave)
    return c.normalizar_pesos(pesos)


def _lo_que_mas_pesa(pesos):
    primeros = sorted(pesos.items(), key=lambda par: -par[1])[:CRITERIOS_EN_LA_PISTA]
    fichas = "".join(f"<span class='ficha'>{ui.icono(ui.ICONO_DIMENSION[d], 14)}{tr(d.etiqueta)}<b>{p * 100:.0f} %</b></span>"
                     for d, p in primeros)
    return f"<div class='lo-que-pesa'><span>{tr('Lo que más pesa')}</span>{fichas}</div>"


def _datos_cpd(proyecto):
    """Lo que sale del proyecto, en una línea: potencia, electricidad y agua al año (estimaciones orientativas)."""
    agua_m3 = proyecto.potencia_mw * c.UTILIZACION_MEDIA * c.HORAS_ANIO * proyecto.refrigeracion.wue_l_kwh
    piezas = [("bolt", ui.numero(proyecto.potencia_mw), "MW"),
              ("electric_meter", ui.numero(proyecto.energia_gwh_anual), "GWh/año"),
              ("water_drop", ui.numero(agua_m3 / 1000), "mil m³/año")]
    desglose = modelos_reales.desglose_componentes(proyecto)       # servidores y racks escalados a la potencia
    cantidades = desglose.tabla.set_index("componente")["cantidad"]
    piezas += [("dns", ui.numero(cantidades["Servidores (sin RAM ni almacenamiento)"], 0), "servidores"),
               ("view_agenda", ui.numero(cantidades["Racks (con PDU)"], 0), "racks")]
    if desglose.total_eur > 0:                                     # solo lo que tiene precio (la RAM sigue pendiente)
        piezas.append(("payments", ui.numero(desglose.total_eur / 1e6, 0), "M€ en equipos"))
    return (f"<div class='datos-cpd'><span class='cejilla'>{tr('Tu centro de datos')}</span>" + "".join(
        f"<span>{ui.icono(icono, 15)}<b>{valor}</b> {tr(unidad)}</span>" for icono, valor, unidad in piezas)
        + f"<small>{tr('estimación orientativa')}</small></div>")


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
    with st.popover(_resumen(), help=tr("Tu proyecto: inversión, plazo, refrigeración y prioridad")):
        st.html("<style>[class*='st-key-paso_menu_']:not(.st-key-paso_menu_%d),"
                "[data-testid='stLayoutWrapper']:has(> [class*='st-key-paso_menu_']:not(.st-key-paso_menu_%d))"
                " { display: none !important; }</style>" % (paso, paso))
        with st.container(horizontal=True, key="menu_arriba"):
            ui.html(f"<span class='cejilla'>{tr('Tu proyecto')}</span>")
            st.button(tr("Restablecer"), icon=":material/restart_alt:", type="tertiary", key="restablecer",
                      on_click=_restablecer, help=tr("Volver a los valores de partida y al primer paso"))
        with st.container(key="paso_menu_0"):
            potencia = ui.numero(_actual(INVERSION) / c.MEUR_POR_MW)
            ui.html(_cabeza_paso(0) + _cifra_grande(ui.numero(_actual(INVERSION), 0), "M€",
                                                     tr("unos {potencia} MW de potencia", potencia=potencia)))
            # value= con el valor actual: el contenido del menú no se monta en el navegador hasta abrirlo, y el
            # deslizador arrancaba en su mínimo (5 M€); al tocar otra cosa del menú lo mandaba y la inversión se perdía
            inversion = st.select_slider(tr("Inversión inicial"), PARADAS_INVERSION, value=_actual(INVERSION), key=INVERSION,
                                         format_func=lambda v: f"{ui.numero(v, 0)} M€", label_visibility="collapsed")
            ui.html(f"<div class='escala'><span>5 M€</span><span>{tr('pequeño · mediano · grande')}</span>"
                    f"<span>{ui.numero(1000, 0)} M€</span></div>")
        with st.container(key="paso_menu_1"):
            ui.html(_cabeza_paso(1) + _cifra_grande(_actual(ANIOS), tr("años")))
            # Precio de los componentes en el cálculo económico: el desglose se ve siempre, esto decide si su
            # coste entra en la inversión del VAN, la TIR, la recuperación y el plazo mínimo que se avisa
            ui.html(f"<span class='cejilla'>{tr('Precio de los componentes en el cálculo')}</span>")
            con_componentes = st.pills(
                tr("Precio de los componentes en el cálculo"), list(COMPONENTES_OPCIONES), key=COMPONENTES,
                label_visibility="collapsed", format_func=lambda v: _opcion(COMPONENTES_OPCIONES[v]),
                on_change=_sin_vacio, args=(COMPONENTES, DEFECTO[COMPONENTES]))
            con_componentes = DEFECTO[COMPONENTES] if con_componentes is None else con_componentes
            ui.html(f"<div class='info-refrigeracion'><p>{tr(COMPONENTES_TEXTO[con_componentes])}</p></div>")
            plazos = _plazos_posibles()
            actual = _actual(ANIOS)
            # value= con el valor actual (como la inversión); si ya no es un plazo posible, el más cercano
            anios = st.select_slider(tr("Plazo para recuperar la inversión"), plazos,
                                     value=min(plazos, key=lambda a: abs(a - actual)), key=ANIOS,
                                     format_func=lambda v: tr("{anios} años", anios=v), label_visibility="collapsed")
            minimo, maximo = (tr("{anios} años", anios=plazo) for plazo in (plazos[0], plazos[-1]))
            ui.html(f"<div class='escala'><span>{minimo}</span><span>{tr('más rápido · más tranquilo')}</span>"
                    f"<span>{maximo}</span></div>")
            plazo_minimo = _plazo_minimo(inversion, _actual(REFRIGERACION), bool(st.session_state.get(COMPONENTES)))
            plazo_invalido = anios < plazo_minimo
            if plazo_invalido:     # en rojo y sin poder seguir: con estos costes no se recupera tan pronto
                st.error(tr("Con una inversión de {inversion} M€ vas a necesitar al menos {minimo} años para "
                            "recuperarla: elige {entero} años o más.", inversion=ui.numero(inversion, 0),
                            minimo=ui.numero(plazo_minimo, 1), entero=math.ceil(plazo_minimo)),
                         icon=":material/error:")
        with st.container(key="paso_menu_2"):
            ui.html(_cabeza_paso(2))
            refrigeracion = st.pills(
                tr("Refrigeración"), list(c.Refrigeracion), key=REFRIGERACION, label_visibility="collapsed",
                format_func=lambda r: f":material/{REFRIGERACION_ICONO[r]}: {tr(r.etiqueta).split(' (')[0]}",
                on_change=_sin_vacio, args=(REFRIGERACION, DEFECTO[REFRIGERACION])) or DEFECTO[REFRIGERACION]
            ui.html(_info_refrigeracion(refrigeracion))
        with st.container(key="paso_menu_3"):
            ui.html(_cabeza_paso(3))
            prioridad = st.pills(tr("Prioridad"), list(c.Prioridad), format_func=lambda p: _opcion(PRIORIDAD[p]), key=PRIORIDAD_CLAVE,
                                 label_visibility="collapsed", on_change=_sin_vacio,
                                 args=(PRIORIDAD_CLAVE, DEFECTO[PRIORIDAD_CLAVE])) or DEFECTO[PRIORIDAD_CLAVE]
            pista = st.empty()
            pesos = _pesos(prioridad)
            with pista:
                ui.html(f"<div class='info-refrigeracion'><p><b>{escape(tr(PRIORIDAD_CORTA[prioridad]))}.</b> "
                        f"{tr(PRIORIDAD_TEXTO[prioridad])}</p>{_lo_que_mas_pesa(modelos_reales.pesos_de_la_nota(pesos))}</div>")
        proyecto = Proyecto(inversion, anios, refrigeracion, datos.pesos_como_tupla(pesos), fuente=_fuente(),
                            con_componentes=bool(con_componentes))
        with st.container(key="paso_menu_4"):
            try:
                mejor = _mejor_en_vivo(datos.provincias(proyecto).iloc[0])
            except modelos_reales.ModelosPendientes as faltan:        # modo Real sin los modelos
                mejor = _sin_resultado(faltan.pendientes)
            ui.html(_cabeza_paso(4) + mejor)
            ui.html(f"<span class='cejilla'>{tr('Lo que has elegido · pulsa para cambiarlo')}</span>")
            with st.container(horizontal=True, key="tu_eleccion"):
                plazo = tr("{anios} años", anios=anios)
                eleccion = (f":material/payments: {ui.numero(inversion, 0)} M€", f":material/event: {plazo}",
                            f":material/{REFRIGERACION_ICONO[refrigeracion]}: {tr(refrigeracion.etiqueta).split(' (')[0]}",
                            _opcion(PRIORIDAD[prioridad]))
                for i, texto in enumerate(eleccion):
                    st.button(texto, key=f"ir_paso_{i}", on_click=_ir_a, args=(i,))
            ui.html(_datos_cpd(proyecto))
        with st.container(horizontal=True, key="menu_navegacion"):
            if paso < TOTAL_PASOS:
                st.button(tr("Atrás"), icon=":material/arrow_back:", key="menu_atras", disabled=paso == 0,
                          on_click=_ir_a, args=(paso - 1,))
                st.button(tr("Ver resultado" if paso == TOTAL_PASOS - 1 else "Siguiente"), icon=":material/arrow_forward:",
                          icon_position="right", type="primary", key="menu_siguiente", on_click=_ir_a, args=(paso + 1,),
                          disabled=plazo_invalido and paso >= 1,
                          help=tr("Elige un plazo realista para seguir") if plazo_invalido and paso >= 1 else None)
            else:
                st.button(tr("Cambiar algo"), icon=":material/arrow_back:", key="menu_atras", on_click=_ir_a,
                          args=(TOTAL_PASOS - 1,))
    return proyecto


def _sin_resultado(pendientes):
    """En modo Real, mientras falten modelos: no hay mejor sitio (no se inventa)."""
    faltan = tr(" y ").join(escape(tr(m.nombre)) for m in pendientes)
    return (f"<div class='mejor-vivo pendiente'><span class='trofeo'>{ui.icono('hourglass_top', 20)}</span>"
            f"<div><span class='cejilla'>{tr('Modo real')}</span><b>{tr('Aún sin resultado')}</b>"
            f"<small>{tr('Falta conectar {modelos}.', modelos=faltan)}"
            "</small></div></div>")


def _mejor_en_vivo(mejor):
    """El mejor sitio con lo elegido (el ranking está en caché por proyecto: el mapa lo reutiliza)."""
    return (f"<div class='mejor-vivo'><span class='trofeo'>{ui.icono('trophy', 20)}</span>"
            f"<div><span class='cejilla'>{tr('El mejor sitio para tu centro de datos')}</span>"
            f"<b>{escape(mejor['municipio_recomendado'])}</b><small>{escape(mejor['provincia'])} · "
            f"{tr('con lo que has elegido')}</small></div><b class='nota'>{ui.numero(mejor['nota'])}</b></div>")


def _abrir_mapa():
    estado.volver_a_espana()
    st.session_state[estado.PANTALLA] = estado.Pantalla.MAPA
    st.session_state[f"{estado.PANTALLA}__anterior"] = estado.Pantalla.MAPA


def dibujar():
    """Devuelve la pantalla elegida y el proyecto del usuario."""
    with st.container(key="barra", horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"):
        with st.container(key="isla_marca", horizontal=True, vertical_alignment="center", width="content"):
            st.button("InfraScope", key="inicio_espana", help=tr("Volver al mapa de España"),
                      type="tertiary", on_click=_abrir_mapa)
            with st.container(key="nav_vistas", width="content"):
                pantalla = st.segmented_control(
                    tr("Pantalla"), list(estado.Pantalla), key=estado.PANTALLA,
                    format_func=lambda p: _opcion(PANTALLA[p]), label_visibility="collapsed",
                    on_change=_sin_vacio, args=(estado.PANTALLA, estado.Pantalla.MAPA))
        with st.container(key="isla_ajustes", horizontal=True, vertical_alignment="center", width="content"):
            proyecto = _menu_proyecto()
            _menu_perfil()
    return pantalla or estado.Pantalla.MAPA, proyecto


def _menu_perfil():
    """Un círculo de perfil arriba a la derecha que abre los ajustes: cuántos modelos del proyecto están
    conectados y la apariencia (oscuro o claro). Antes estaban en la barra y había demasiada información. El
    selector lleva default= con el valor actual: el contenido del menú no se monta en el navegador hasta
    abrirlo y volvería al de partida."""
    conectados = sum(modelos_reales.conectado(m) for m in modelos_reales.MODELOS)
    with st.container(key="perfil"):
        with st.popover(":material/tune:", help=tr("Ajustes: datos y apariencia")):
            with st.container(key="ajustes"):
                ui.html("<div class='ajustes-cabeza'><span class='avatar'>" + ui.icono("person", 20) + "</span>"
                        f"<div><b>{tr('Ajustes')}</b><small>{tr('Cómo quieres ver la app')}</small></div></div>"
                        f"<span class='cejilla'>{tr('Datos')}</span>")
                nota = tr("Con los modelos del proyecto: {n} de {total} modelos conectados.",
                          n=conectados, total=len(modelos_reales.MODELOS))
                ui.html(f"<p class='ajustes-nota'>{nota}</p><span class='cejilla'>{tr('Apariencia de la web')}</span>")
                guardado = st.session_state.get(CLAVE_ESTILO)
                if guardado is not None and type(guardado) is not Estilo:     # tras una recarga de módulos de Streamlit
                    st.session_state[CLAVE_ESTILO] = Estilo[guardado.name]    # (la clase vieja ya no vale)
                st.segmented_control(tr("Modo"), list(Estilo), key=CLAVE_ESTILO, default=Estilo.actual(),
                                     format_func=lambda e: f"{e.icono} {tr(e.etiqueta)}", label_visibility="collapsed",
                                     on_change=_sin_vacio, args=(CLAVE_ESTILO, Estilo.OSCURO))
                st.caption(tr("Claro: fondo luminoso · Oscuro: fondo oscuro"))
                st.radio(tr("Idioma"), ("es", "en"), index=0, key=CLAVE_IDIOMA,
                         horizontal=True, format_func={"es": "Español", "en": "English"}.get)
