"""Mapa y gráficos del tablero."""

import altair as alt
import folium
import numpy as np

from telemetria import ACELERACION_BRUSCA_MS2

COLOR_RUTA = "#1769AA"
COLOR_CONTROL = "#6942B6"
COLOR_EXCESO = "#C34229"
COLOR_GPS = "#4D596D"
MAX_MUESTRAS_GRAFICO = 1800


def construir_mapa(df, ruta, control, radio):
    centro = df[["latitud", "longitud"]].iloc[0].tolist()
    mapa = folium.Map(location=centro, tiles="OpenStreetMap", zoom_start=12, control_scale=True)
    if ruta is None:
        # Se corta la línea en cada intervalo marcado como posible error GPS.
        grupos = df.groupby(df["posible_error_gps"].cumsum())
        lineas = [grupo[["latitud", "longitud"]].values.tolist() for _, grupo in grupos if len(grupo) >= 2]
    else:
        lineas = [ruta]

    for linea in lineas:
        indices = np.linspace(0, len(linea) - 1, min(1500, len(linea)), dtype=int)
        folium.PolyLine([linea[i] for i in indices], color=COLOR_RUTA, weight=5, opacity=0.8).add_to(mapa)

    for nombre, fila in (("Origen", df.iloc[0]), ("Última posición registrada", df.iloc[-1])):
        folium.CircleMarker(
            (fila["latitud"], fila["longitud"]), radius=9, color=COLOR_RUTA,
            weight=2, fill=False, tooltip=nombre,
        ).add_to(mapa)

    folium.Circle(control, radius=radio, color=COLOR_CONTROL, fill=True, fill_opacity=0.14).add_to(mapa)
    folium.Marker(control, tooltip="Punto de control", icon=folium.Icon(color="purple", icon="flag")).add_to(mapa)

    alertas = df.index[df["evento"]]
    indices_normales = np.linspace(0, len(df) - 1, min(240, len(df)), dtype=int)
    indices_alerta = np.linspace(0, len(alertas) - 1, min(120, len(alertas)), dtype=int)
    visibles = df.iloc[indices_normales].index.union(alertas[indices_alerta])
    for fila in df.loc[visibles].itertuples(index=False):
        if fila.posible_error_gps:
            color = COLOR_GPS
        elif fila.alerta_conduccion:
            color = COLOR_EXCESO
        elif fila.cruce_estimado or fila.dentro_geocerca:
            color = COLOR_CONTROL
        else:
            color = COLOR_RUTA
        tooltip = f"{fila.tiempo:.1f} s · {fila.estado}"
        if np.isfinite(fila.velocidad_kmh):
            tooltip += f" · {fila.velocidad_kmh:.1f} km/h"
        folium.CircleMarker(
            (fila.latitud, fila.longitud), radius=6 if fila.evento else 4,
            color=color, fill=True, fill_opacity=0.85, tooltip=tooltip,
        ).add_to(mapa)

    valida = df.loc[~df["posible_error_gps"], ["latitud", "longitud"]]
    if len(valida) >= 2:
        mapa.fit_bounds([valida.min().tolist(), valida.max().tolist()], padding=(24, 24), max_zoom=15)
    return mapa


def muestrear_para_grafico(df):
    indices = np.linspace(0, len(df) - 1, min(MAX_MUESTRAS_GRAFICO, len(df)), dtype=int)
    eventos = df.index[df["alerta_conduccion"]]
    indices_eventos = np.linspace(0, len(eventos) - 1, min(400, len(eventos)), dtype=int)
    return df.loc[df.iloc[indices].index.union(eventos[indices_eventos])]


def grafico_velocidad(df):
    columnas = ["minuto", "limite_velocidad", "velocidad_kmh", "estado", "alerta_conduccion", "exceso_tramo", "exceso_control"]
    puntos = muestrear_para_grafico(df[columnas].assign(grupo=df["posible_error_gps"].cumsum()))
    base = alt.Chart(puntos).encode(x=alt.X("minuto:Q", title="Tiempo transcurrido (min)"))
    limites = base.mark_line(color="#66778C", strokeDash=[5, 4], interpolate="step-after").encode(
        y=alt.Y("limite_velocidad:Q", title="Velocidad (km/h)"),
        tooltip=alt.Tooltip("limite_velocidad:Q", title="Límite del tramo (km/h)", format=".1f"),
    )
    velocidad = base.mark_line(color=COLOR_RUTA, point=True).encode(
        y="velocidad_kmh:Q", detail="grupo:N",
        tooltip=[alt.Tooltip("minuto:Q", title="Minuto", format=".2f"),
                 alt.Tooltip("velocidad_kmh:Q", title="Velocidad (km/h)", format=".1f"),
                 alt.Tooltip("estado:N", title="Estado")],
    )
    excesos = base.transform_filter(alt.datum.exceso_tramo | alt.datum.exceso_control).mark_circle(
        color=COLOR_EXCESO, size=75,
    ).encode(y="velocidad_kmh:Q", tooltip=alt.Tooltip("estado:N", title="Estado"))
    return (limites + velocidad + excesos).properties(height=310)


def grafico_aceleracion(df):
    columnas = ["minuto", "aceleracion_ms2", "alerta_conduccion"]
    puntos = muestrear_para_grafico(df[columnas].assign(grupo=df["aceleracion_ms2"].isna().cumsum()))
    aceleracion = alt.Chart(puntos).mark_line(color=COLOR_CONTROL, point=True).encode(
        x=alt.X("minuto:Q", title="Tiempo transcurrido (min)"),
        y=alt.Y("aceleracion_ms2:Q", title="Aceleración (m/s²)"), detail="grupo:N",
        tooltip=[alt.Tooltip("minuto:Q", title="Minuto", format=".2f"),
                 alt.Tooltip("aceleracion_ms2:Q", title="Aceleración (m/s²)", format=".2f")],
    )
    umbrales = alt.Chart(alt.Data(values=[
        {"umbral": -ACELERACION_BRUSCA_MS2}, {"umbral": ACELERACION_BRUSCA_MS2},
    ])).mark_rule(color=COLOR_EXCESO, strokeDash=[5, 4]).encode(y="umbral:Q")
    return (aceleracion + umbrales).properties(height=310)
