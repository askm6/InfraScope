"""Aspecto común de los gráficos de Plotly del cuadro de mandos (Comparar, Previsiones y Modelos): fondo
transparente, letras y rejilla con los colores del modo oscuro o claro y números con formato español."""

# Colores para distinguir cosas (municipios, series): de la paleta Okabe-Ito, que distinguen bien las personas
# daltónicas y no se confunden con los colores de la nota (morado, turquesa y amarillo)
SERIES = ("#E69F00", "#56B4E9", "#CC79A7", "#009E73")
FUENTE = "Inter, system-ui, sans-serif"


def tema(figura, estilo, alto=360):
    """Aplica el aspecto de la app a una figura y la devuelve."""
    p = estilo.paleta
    figura.update_layout(
        height=alto, margin=dict(l=8, r=8, t=28, b=8), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family=FUENTE, color=p.texto, size=12), separators=",.",
        # El color de la leyenda va aparte: el tema de Streamlit le pone el suyo (blanco) aunque el modo sea claro
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0, bgcolor="rgba(0,0,0,0)",
                    font=dict(family=FUENTE, color=p.texto)),
        hoverlabel=dict(bgcolor=p.panel_solido, bordercolor=p.borde_fuerte, font=dict(family=FUENTE, color=p.texto)),
    )
    # Las letras de los ejes, también con su color explícito (por lo mismo que la leyenda)
    ejes = dict(gridcolor=p.borde, zerolinecolor=p.borde_fuerte, linecolor=p.borde_fuerte, color=p.suave,
                tickfont=dict(family=FUENTE, color=p.suave), title_font=dict(family=FUENTE, color=p.suave))
    figura.update_xaxes(**ejes)
    figura.update_yaxes(**ejes)
    figura.update_polars(bgcolor="rgba(0,0,0,0)",
                         radialaxis=dict(gridcolor=p.borde, linecolor=p.borde, color=p.suave,
                                         tickfont=dict(family=FUENTE, color=p.suave)),
                         angularaxis=dict(gridcolor=p.borde, linecolor=p.borde_fuerte, color=p.texto,
                                          tickfont=dict(family=FUENTE, color=p.texto)))
    return figura


def con_transparencia(color_hex, alfa):
    """«#RRGGBB» -> «rgba(r, g, b, alfa)» (para rellenar intervalos y áreas)."""
    r, g, b = (int(color_hex[i:i + 2], 16) for i in (1, 3, 5))
    return f"rgba({r}, {g}, {b}, {alfa})"
