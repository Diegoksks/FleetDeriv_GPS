"""Dashboard de FleetDeriv GPS."""

from io import BytesIO
from urllib.parse import urlencode

import pandas as pd
import streamlit as st
from streamlit_folium import st_folium

from telemetria import (
    CONTROL_DEFECTO, DESTINO_DEFECTO, ORIGEN_DEFECTO, agregar_alertas,
    calcular_telemetria, crear_ruta_demo, leer_csv, limpiar_datos, simular_telemetria,
)
from vistas import construir_mapa, grafico_aceleracion, grafico_velocidad

DEMO = "Simulación local"
CSV = "Archivo CSV"
ALERTAS_CONDUCCION = {
    "exceso_control": "Exceso en zona de control",
    "exceso_tramo": "Exceso en el tramo",
    "aceleracion_brusca": "Aceleración brusca",
    "frenada_brusca": "Frenada brusca",
}
EVENTOS = {
    **ALERTAS_CONDUCCION,
    "posible_error_gps": "Posible error GPS",
    "cruce_estimado": "Cruce estimado",
    "dentro_geocerca": "Dentro de geocerca",
}
COLUMNAS_REGISTROS = {
    "vehiculo": "Vehículo", "tiempo": "Tiempo (s)",
    "latitud": "Latitud", "longitud": "Longitud", "distancia_tramo_km": "Distancia de tramo (km)",
    "velocidad_kmh": "Velocidad válida (km/h)", "velocidad_observada_kmh": "Velocidad observada (km/h)",
    "limite_velocidad": "Límite de tramo (km/h)", "aceleracion_ms2": "Aceleración (m/s²)",
    "distancia_control_m": "Distancia al control (m)", "estado": "Eventos",
}


def campos_coordenadas(nombre, punto, clave):
    st.markdown(f"**{nombre}**")
    primera, segunda = st.columns(2)
    lat = primera.number_input("Latitud", -90.0, 90.0, float(punto[0]), 0.001, "%.6f", key=f"{clave}_lat")
    lon = segunda.number_input("Longitud", -180.0, 180.0, float(punto[1]), 0.001, "%.6f", key=f"{clave}_lon")
    return lat, lon


def reiniciar_selector():
    st.session_state.revision_mapa += 1


def enlace_google_maps(origen, control, destino):
    parametros = {nombre: f"{lat:.6f},{lon:.6f}" for nombre, (lat, lon) in (
        ("origin", origen), ("destination", destino), ("waypoints", control),
    )}
    return "https://www.google.com/maps/dir/?" + urlencode({"api": 1, "travelmode": "driving", **parametros})


def etiquetar_registros(df):
    df = df.assign(
        alerta_conduccion=df[list(ALERTAS_CONDUCCION)].any(axis=1),
        evento=df[list(EVENTOS)].any(axis=1),
        minuto=(df["tiempo"] - df["tiempo"].iloc[0]) / 60,
    )
    df["estado"] = [
        " · ".join(etiqueta for etiqueta, activo in zip(EVENTOS.values(), banderas) if activo) or "Normal"
        for banderas in df[list(EVENTOS)].itertuples(index=False, name=None)
    ]
    return df


def mostrar_resumen(df):
    distancia = df["distancia_tramo_km"].sum(min_count=1)
    maxima = df["velocidad_kmh"].max()
    duracion = df["minuto"].iloc[-1]
    etiquetas = ("Distancia válida", "Velocidad máxima válida", "Duración registrada", "Registros con alerta")
    valores = (
        "—" if pd.isna(distancia) else f"{distancia:.2f} km",
        "—" if pd.isna(maxima) else f"{maxima:.1f} km/h",
        f"{duracion:.1f} min",
        str(int(df["alerta_conduccion"].sum())),
    )
    for columna, etiqueta, valor in zip(st.columns(4), etiquetas, valores):
        with columna.container(border=True):
            st.metric(etiqueta, valor)


def mostrar_registros(df):
    solo_eventos = st.toggle("Mostrar solo alertas, geocercas y errores GPS", key="filtrar_eventos")
    seleccion = df.loc[df["evento"]] if solo_eventos else df
    tabla = seleccion[list(COLUMNAS_REGISTROS)].copy()
    st.dataframe(tabla.rename(columns=COLUMNAS_REGISTROS), hide_index=True, width="stretch", column_config={
        "Latitud": st.column_config.NumberColumn(format="%.6f"),
        "Longitud": st.column_config.NumberColumn(format="%.6f"),
        "Velocidad válida (km/h)": st.column_config.NumberColumn(format="%.1f"),
        "Velocidad observada (km/h)": st.column_config.NumberColumn(format="%.1f"),
        "Aceleración (m/s²)": st.column_config.NumberColumn(format="%.2f"),
    })
    exportar = tabla.rename(columns={"estado": "eventos"}).join(seleccion[list(EVENTOS)])
    # Trata como texto los identificadores que una planilla podría interpretar como fórmulas.
    ids = exportar["vehiculo"]
    exportar["vehiculo"] = ids.mask(ids.str.startswith(("=", "+", "-", "@")), "'" + ids)
    st.download_button(
        "Descargar registros en CSV", exportar.to_csv(index=False).encode("utf-8-sig"),
        file_name="fleetderiv_telemetria.csv", mime="text/csv", on_click="ignore",
    )


def main():
    st.set_page_config(page_title="FleetDeriv GPS", page_icon="📍", layout="wide")
    if "punto_control" not in st.session_state:
        st.session_state.punto_control = CONTROL_DEFECTO
    if "revision_mapa" not in st.session_state:
        st.session_state.revision_mapa = 0

    with st.sidebar:
        st.header("Configuración")
        modo = st.selectbox("Fuente de datos", [DEMO, CSV], key="fuente")
        documento = None
        if modo == CSV:
            documento = st.file_uploader("Cargar registros GPS", type="csv")
            st.caption("Sin archivo, se usa el recorrido de ejemplo incluido.")

        st.subheader("Geocerca")
        mapa_activo = st.toggle("Elegir punto en el mapa", key="modo_mapa", on_change=reiniciar_selector)
        if not mapa_activo:
            st.session_state.punto_control = campos_coordenadas("Punto de control", st.session_state.punto_control, "control")
        control = st.session_state.punto_control
        radio = st.slider("Radio (m)", 100, 5000, 1200, 100, key="radio")
        limite_control = st.number_input("Límite en la geocerca (km/h)", 10, 140, 60, key="limite_control")

        if modo != CSV:
            with st.expander("Ajustes de la simulación"):
                origen = campos_coordenadas("Origen", ORIGEN_DEFECTO, "origen")
                destino = campos_coordenadas("Destino", DESTINO_DEFECTO, "destino")
                cantidad = st.slider("Muestras GPS", 12, 100, 28, key="cantidad")
                limite_base = st.number_input("Límite general (km/h)", 30, 140, 100, key="limite_base")
                vehiculo_simulado = st.text_input("Identificador del vehículo", "Camion_01", max_chars=60).strip() or "Camion_01"

    st.title("FleetDeriv GPS")
    st.caption("Análisis de telemetría vehicular mediante diferencias finitas")
    ruta = None
    try:
        if modo == CSV:
            datos = leer_csv(BytesIO(documento.getvalue()) if documento is not None else None)
            fuente = "Registros del CSV cargado." if documento is not None else "Registros de ejemplo incluidos en el proyecto."
        else:
            ruta = crear_ruta_demo(origen, control, destino)
            fuente = "Telemetría y ruta simuladas."
            datos = simular_telemetria(ruta, cantidad, limite_base, vehiculo_simulado)

        limpios, descartados = limpiar_datos(datos)
    except (ValueError, OSError) as error:
        st.error(str(error))
        st.stop()

    if descartados:
        st.warning(f"Se descartaron {descartados} filas con coordenadas o tiempos inválidos, o con tiempos duplicados por vehículo.")
    vehiculos = limpios["vehiculo"].unique().tolist()
    if not vehiculos:
        st.error("No hay registros GPS válidos para analizar.")
        st.stop()

    vehiculo = st.sidebar.selectbox("Vehículo analizado", vehiculos) if modo == CSV else vehiculos[0]
    registros = limpios.loc[limpios["vehiculo"].eq(vehiculo)].reset_index(drop=True)
    if len(registros) < 2:
        st.warning("El vehículo seleccionado necesita al menos dos registros con tiempos distintos.")
        st.stop()

    df = calcular_telemetria(registros)
    df = agregar_alertas(df, control, radio, limite_control)
    df = etiquetar_registros(df)

    st.caption(fuente)
    mostrar_resumen(df)
    cruces = int(df["cruce_estimado"].sum())
    errores = int(df["posible_error_gps"].sum())
    st.caption(f"Registros {len(df)} · Cruces estimados {cruces} · Posibles errores GPS {errores}")

    mapa_tab, velocidad_tab, aceleracion_tab, registros_tab = st.tabs(["Mapa", "Velocidad", "Aceleración", "Registros"])
    with mapa_tab:
        if mapa_activo:
            st.info("Haz clic en el mapa para mover el punto de control.")
        mapa = construir_mapa(df, ruta, control, radio)
        resultado = st_folium(
            mapa, height=490, use_container_width=True,
            returned_objects=["last_clicked"] if mapa_activo else [],
            key=f"mapa_{st.session_state.revision_mapa}",
        )
        click = resultado.get("last_clicked") if mapa_activo else None
        if click:
            nuevo = (round(click["lat"], 6), round((click["lng"] + 180) % 360 - 180, 6))
            if nuevo != tuple(round(x, 6) for x in control):
                st.session_state.punto_control = nuevo
                st.rerun()
        st.caption("Azul · recorrido | Morado · geocerca | Naranjo · alerta de conducción | Gris · posible error GPS")
        if ruta is not None:
            st.link_button("Consultar trayecto en Google Maps", enlace_google_maps(origen, control, destino))

    with velocidad_tab:
        st.caption("La línea discontinua indica el límite del tramo. Los puntos naranjos indican excesos.")
        st.altair_chart(grafico_velocidad(df), width="stretch")
    with aceleracion_tab:
        st.caption("Las líneas discontinuas marcan los umbrales de aceleración y frenada brusca.")
        st.altair_chart(grafico_aceleracion(df), width="stretch")
    with registros_tab:
        mostrar_registros(df)

    with st.expander("Cómo se calculan los indicadores"):
        st.markdown(
            "Se usa la distancia de Haversine y el tiempo entre dos muestras del mismo vehículo "
            "para estimar la velocidad. La aceleración se calcula entre los puntos medios de "
            "dos intervalos consecutivos. Sobre 180 km/h, el tramo se marca como posible error GPS "
            "y se excluye de las métricas de conducción. Los cruces entre muestras se aproximan "
            "con el segmento que une ambas posiciones."
        )


if __name__ == "__main__":
    main()
