"""Tamaño de la ventana del navegador, para encuadrar el mapa a cualquier pantalla.

Streamlit no sabe cuánto mide la ventana: un componente pequeño (sin nada que se vea) lo lee con JavaScript
y se lo manda a Python. Solo avisa cuando cambia (al abrir la página o al cambiar el tamaño de la ventana),
así que no provoca recargas de más. Mientras no llega, se usa una pantalla de portátil corriente.
"""
import streamlit as st

POR_DEFECTO = (1440, 760)               # ancho × alto (px) de una ventana de portátil típica, hasta saber la real
CLAVE = "tamano_pantalla"

_JS = """
export default function (componente) {
  const { setStateValue, data } = componente;
  const conocido = { ...(data || {}) };
  const enviar = () => {
    const ancho = Math.round(window.innerWidth), alto = Math.round(window.innerHeight);
    if (ancho === conocido.ancho && alto === conocido.alto) return;   // Python ya lo sabe: sin recargar
    conocido.ancho = ancho; conocido.alto = alto;
    setStateValue("pantalla", { ancho, alto });
  };
  let espera;
  const alCambiar = () => { clearTimeout(espera); espera = setTimeout(enviar, 300); };
  enviar();
  // Además del evento «resize», un observador de la página y otra medida al poco de cargar: hay navegadores
  // que abren con un tamaño y lo cambian enseguida sin avisar con «resize»
  const observador = new ResizeObserver(alCambiar);
  observador.observe(document.documentElement);
  const otraVez = setTimeout(enviar, 800);
  window.addEventListener("resize", alCambiar);
  return () => {
    window.removeEventListener("resize", alCambiar); observador.disconnect();
    clearTimeout(espera); clearTimeout(otraVez);
  };
}
"""

_medidor = st.components.v2.component("infrascope_tamano_pantalla", js=_JS)


def tamano():
    """(ancho, alto) en píxeles de la ventana del navegador (o POR_DEFECTO hasta que el navegador lo diga)."""
    ultimo = st.session_state.get(f"{CLAVE}__px", POR_DEFECTO)
    resultado = _medidor(key=CLAVE, data={"ancho": ultimo[0], "alto": ultimo[1]}, default={"pantalla": None},
                         on_pantalla_change=lambda: None)
    medido = getattr(resultado, "pantalla", None)
    if medido and medido.get("ancho") and medido.get("alto"):
        ultimo = (int(medido["ancho"]), int(medido["alto"]))
        st.session_state[f"{CLAVE}__px"] = ultimo
    return ultimo
