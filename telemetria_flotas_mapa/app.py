# =============================================================================
# SISTEMA DE TELEMETRIA PARA GESTION DE FLOTAS
# Proyecto ABPro - Calculo Diferencial - Ingenieria en Informatica
# =============================================================================

import json
import math
import os
from io import StringIO

import folium
import matplotlib.pyplot as plt
import pandas as pd
import requests
import streamlit as st
from streamlit_folium import st_folium

try:
    import polyline
except ImportError:
    polyline = None


# =============================================================================
# CONFIGURACION GENERAL
# =============================================================================

ARCHIVO_DEMO = "datos_gps.csv"
GOOGLE_ROUTES_URL = "https://routes.googleapis.com/directions/v2:computeRoutes"
API_KEY_DIRECTA = "AIzaSyBSP3tvn675f-OjTte9558Ii0rV-WiOkiE"

RADIO_TIERRA_KM = 6371.0
LIMITE_DEFECTO_KMH = 100.0
VELOCIDAD_MAXIMA_VALIDA_KMH = 180.0
ACELERACION_BRUSCA_MS2 = 1.5

ORIGEN_DEFECTO = [-38.768700, -72.606900]
DESTINO_DEFECTO = [-38.535900, -72.436100]
CONTROL_DEFECTO = [-38.679200, -72.538800]


# =============================================================================
# CALCULOS MATEMATICOS Y GEOGRAFICOS
# =============================================================================

def obtener_api_key():
    """
    Obtiene la API Key.
    Primero intenta usar la clave escrita directamente en API_KEY_DIRECTA.
    Si no existe, intenta leer la variable de entorno GOOGLE_MAPS_API_KEY.
    """
    if API_KEY_DIRECTA and API_KEY_DIRECTA != "PEGA_AQUI_TU_API_KEY":
        return API_KEY_DIRECTA.strip()

    return os.environ.get("GOOGLE_MAPS_API_KEY", "").strip()


def calcular_distancia_haversine(lat1, lon1, lat2, lon2):
    """
    Calcula la distancia entre dos coordenadas GPS usando la formula de Haversine.
    Retorna la distancia en kilometros.
    """
    lat1_rad = math.radians(lat1)
    lon1_rad = math.radians(lon1)
    lat2_rad = math.radians(lat2)
    lon2_rad = math.radians(lon2)

    delta_lat = lat2_rad - lat1_rad
    delta_lon = lon2_rad - lon1_rad

    a = (
        math.sin(delta_lat / 2) ** 2
        + math.cos(lat1_rad)
        * math.cos(lat2_rad)
        * math.sin(delta_lon / 2) ** 2
    )

    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    distancia_km = RADIO_TIERRA_KM * c

    return distancia_km


def distancia_acumulada(puntos):
    acumulada = [0.0]

    for i in range(1, len(puntos)):
        distancia = calcular_distancia_haversine(
            puntos[i - 1][0],
            puntos[i - 1][1],
            puntos[i][0],
            puntos[i][1],
        )
        acumulada.append(acumulada[-1] + distancia)

    return acumulada


def interpolar_punto(p1, p2, fraccion):
    lat = p1[0] + (p2[0] - p1[0]) * fraccion
    lon = p1[1] + (p2[1] - p1[1]) * fraccion

    return [lat, lon]


def muestrear_ruta(puntos, cantidad_puntos):
    """
    Genera puntos GPS distribuidos a lo largo de una ruta.
    """
    if len(puntos) <= cantidad_puntos:
        return puntos

    acumulada = distancia_acumulada(puntos)
    total = acumulada[-1]

    if total == 0:
        return puntos[:cantidad_puntos]

    objetivos = [total * i / (cantidad_puntos - 1) for i in range(cantidad_puntos)]
    muestreados = []
    j = 1

    for objetivo in objetivos:
        while j < len(acumulada) - 1 and acumulada[j] < objetivo:
            j += 1

        d1 = acumulada[j - 1]
        d2 = acumulada[j]

        if d2 == d1:
            fraccion = 0
        else:
            fraccion = (objetivo - d1) / (d2 - d1)

        muestreados.append(interpolar_punto(puntos[j - 1], puntos[j], fraccion))

    return muestreados


def decodificar_polyline_google(encoded_polyline):
    """
    Decodificador compatible con Google encoded polyline.
    """
    coordenadas = []
    indice = 0
    lat = 0
    lon = 0

    while indice < len(encoded_polyline):
        shift = 0
        resultado = 0

        while True:
            b = ord(encoded_polyline[indice]) - 63
            indice += 1
            resultado |= (b & 0x1F) << shift
            shift += 5

            if b < 0x20:
                break

        delta_lat = ~(resultado >> 1) if resultado & 1 else resultado >> 1
        lat += delta_lat

        shift = 0
        resultado = 0

        while True:
            b = ord(encoded_polyline[indice]) - 63
            indice += 1
            resultado |= (b & 0x1F) << shift
            shift += 5

            if b < 0x20:
                break

        delta_lon = ~(resultado >> 1) if resultado & 1 else resultado >> 1
        lon += delta_lon

        coordenadas.append([lat / 1e5, lon / 1e5])

    return coordenadas


def crear_segmento_simulado(inicio, fin, pasos, curvatura=0.0018):
    """
    Crea un segmento local con una curva suave.
    Sirve como respaldo cuando Google Routes API falla.
    """
    puntos = []

    for i in range(pasos):
        t = i / max(pasos - 1, 1)

        lat = inicio[0] + (fin[0] - inicio[0]) * t
        lon = inicio[1] + (fin[1] - inicio[1]) * t

        lat += math.sin(math.pi * t) * curvatura
        lon += math.sin(math.pi * t) * curvatura * 0.6

        puntos.append([lat, lon])

    return puntos


def crear_ruta_demo(origen, punto_control, destino):
    """
    Ruta simulada que pasa obligatoriamente por el punto fijo de control.
    """
    tramo_1 = crear_segmento_simulado(origen, punto_control, 35, curvatura=0.0016)
    tramo_2 = crear_segmento_simulado(punto_control, destino, 35, curvatura=-0.0014)

    return tramo_1[:-1] + tramo_2


def obtener_ruta_google(api_key, origen, destino, punto_control):
    """
    Solicita una ruta real por carretera usando Google Routes API.
    El punto de control se usa como waypoint/intermediate.
    """

    body = {
        "origin": {
            "location": {
                "latLng": {
                    "latitude": origen[0],
                    "longitude": origen[1],
                }
            }
        },
        "destination": {
            "location": {
                "latLng": {
                    "latitude": destino[0],
                    "longitude": destino[1],
                }
            }
        },
        "intermediates": [
            {
                "location": {
                    "latLng": {
                        "latitude": punto_control[0],
                        "longitude": punto_control[1],
                    }
                }
            }
        ],
        "travelMode": "DRIVE",
        "routingPreference": "TRAFFIC_UNAWARE",
        "computeAlternativeRoutes": False,
        "polylineQuality": "HIGH_QUALITY",
        "polylineEncoding": "ENCODED_POLYLINE",
        "languageCode": "es-CL",
        "units": "METRIC",
    }

    headers = {
        "Content-Type": "application/json",
        "X-Goog-Api-Key": api_key.strip(),
        "X-Goog-FieldMask": (
            "routes.distanceMeters,routes.duration,routes.polyline.encodedPolyline"
        ),
    }

    try:
        respuesta = requests.post(
            GOOGLE_ROUTES_URL,
            headers=headers,
            data=json.dumps(body),
            timeout=20,
        )

    except requests.exceptions.RequestException as error:
        raise RuntimeError(f"No se pudo conectar con Google Routes API: {error}")

    if not respuesta.ok:
        detalle = respuesta.text[:1200]
        raise RuntimeError(
            f"Google Routes API respondio HTTP {respuesta.status_code}: {detalle}"
        )

    data = respuesta.json()

    if not data.get("routes"):
        raise RuntimeError("Google Routes API no devolvio rutas para esas coordenadas.")

    ruta = data["routes"][0]
    encoded_polyline = ruta["polyline"]["encodedPolyline"]

    if polyline is not None:
        puntos = [[lat, lon] for lat, lon in polyline.decode(encoded_polyline)]
    else:
        puntos = decodificar_polyline_google(encoded_polyline)

    distancia_km = ruta.get("distanceMeters", 0) / 1000
    duracion = ruta.get("duration", "0s")

    return puntos, distancia_km, duracion


def describir_error_google(error):
    """
    Convierte errores tecnicos de red/API en mensajes claros para la app.
    """
    texto = str(error)
    texto_minuscula = texto.lower()

    if "socket" in texto_minuscula or "connection" in texto_minuscula:
        return (
            "No fue posible conectar con Google Routes API desde este entorno. "
            "Puede ser una restriccion de red, permisos del sistema o falta de internet."
        )

    if "401" in texto or "403" in texto:
        return (
            "Google rechazo la solicitud. Revisa que la API Key sea valida, "
            "que Routes API este habilitada y que la facturacion este activa."
        )

    if "400" in texto:
        return (
            "Google respondio error 400. Puede existir un problema con las coordenadas "
            "o con el punto fijo usado como waypoint."
        )

    if "429" in texto:
        return "Google Routes API alcanzo el limite temporal de uso de la API Key."

    if "no devolvio rutas" in texto_minuscula:
        return "Google Routes API no encontro una ruta por carretera para esas coordenadas."

    return "No se pudo obtener la ruta con Google Routes API."


def generar_datos_desde_ruta(puntos_ruta, cantidad_puntos, limite_base, vehiculo):
    """
    Convierte una ruta en datos GPS simulados.
    Los tiempos se calculan a partir de velocidades variables para generar alertas.
    """
    puntos = muestrear_ruta(puntos_ruta, cantidad_puntos)
    tiempos = [0.0]
    limites = []

    for i in range(len(puntos)):
        avance = i / max(len(puntos) - 1, 1)

        if avance < 0.25:
            limites.append(min(limite_base, 50.0))
        elif avance < 0.55:
            limites.append(min(max(limite_base, 70.0), 80.0))
        else:
            limites.append(limite_base)

    for i in range(1, len(puntos)):
        distancia_km = calcular_distancia_haversine(
            puntos[i - 1][0],
            puntos[i - 1][1],
            puntos[i][0],
            puntos[i][1],
        )

        limite = limites[i]

        # Velocidades simuladas para generar situaciones de riesgo.
        if i in (4, 5, 12, 13, 20):
            velocidad_simulada = limite + 22
        elif i in (8, 16):
            velocidad_simulada = min(VELOCIDAD_MAXIMA_VALIDA_KMH + 35, limite + 115)
        elif i in (9, 17, 18):
            velocidad_simulada = limite * 0.94
        else:
            velocidad_simulada = limite * 0.76

        delta_t_horas = distancia_km / max(velocidad_simulada, 5)
        tiempos.append(tiempos[-1] + delta_t_horas * 3600)

    df = pd.DataFrame(
        {
            "tiempo": [round(t, 1) for t in tiempos],
            "vehiculo": vehiculo,
            "latitud": [p[0] for p in puntos],
            "longitud": [p[1] for p in puntos],
            "limite_velocidad": limites,
        }
    )

    return df


def preparar_datos(df):
    """
    Limpia datos GPS y calcula:
    - distancia entre puntos
    - velocidad instantanea aproximada
    - aceleracion aproximada
    """
    columnas_obligatorias = {"tiempo", "latitud", "longitud"}
    faltantes = columnas_obligatorias - set(df.columns)

    if faltantes:
        raise ValueError(f"Faltan columnas obligatorias en el CSV: {faltantes}")

    df = df.copy()

    for columna in ["tiempo", "latitud", "longitud"]:
        df[columna] = pd.to_numeric(df[columna], errors="coerce")

    if "vehiculo" not in df.columns:
        df["vehiculo"] = "Camion_01"

    if "limite_velocidad" not in df.columns:
        df["limite_velocidad"] = LIMITE_DEFECTO_KMH
    else:
        df["limite_velocidad"] = pd.to_numeric(
            df["limite_velocidad"],
            errors="coerce",
        ).fillna(LIMITE_DEFECTO_KMH)

    df = df.dropna(subset=["tiempo", "latitud", "longitud"])
    df = df.sort_values("tiempo").reset_index(drop=True)

    distancias = [0.0]
    velocidades = [0.0]
    aceleraciones = [0.0]

    for i in range(1, len(df)):
        anterior = df.loc[i - 1]
        actual = df.loc[i]

        delta_t_seg = actual["tiempo"] - anterior["tiempo"]

        if delta_t_seg <= 0:
            distancias.append(0.0)
            velocidades.append(0.0)
            aceleraciones.append(0.0)
            continue

        distancia_km = calcular_distancia_haversine(
            anterior["latitud"],
            anterior["longitud"],
            actual["latitud"],
            actual["longitud"],
        )

        # ---------------------------------------------------------------------
        # CALCULO DIFERENCIAL:
        # v(t) = dx/dt
        # Como los datos GPS son discretos:
        # v ~= delta distancia / delta tiempo
        # ---------------------------------------------------------------------
        velocidad_kmh = distancia_km / (delta_t_seg / 3600)

        # ---------------------------------------------------------------------
        # ACELERACION:
        # a(t) = dv/dt
        # a ~= delta velocidad / delta tiempo
        # ---------------------------------------------------------------------
        velocidad_actual_ms = velocidad_kmh / 3.6
        velocidad_anterior_ms = velocidades[-1] / 3.6
        aceleracion_ms2 = (velocidad_actual_ms - velocidad_anterior_ms) / delta_t_seg

        distancias.append(distancia_km)
        velocidades.append(velocidad_kmh)
        aceleraciones.append(aceleracion_ms2)

    df["distancia_km"] = distancias
    df["velocidad_kmh"] = velocidades
    df["aceleracion_ms2"] = aceleraciones

    return df


def agregar_alertas(df, lat_control, lon_control, radio_metros, limite_control):
    """
    Agrega estados de alerta a cada punto GPS.
    """
    df = df.copy()

    distancias_control = []
    estados = []

    for i, fila in df.iterrows():
        distancia_control_m = (
            calcular_distancia_haversine(
                fila["latitud"],
                fila["longitud"],
                lat_control,
                lon_control,
            )
            * 1000
        )

        distancias_control.append(distancia_control_m)

        dentro_geocerca = distancia_control_m <= radio_metros
        exceso_tramo = fila["velocidad_kmh"] > fila["limite_velocidad"]
        exceso_control = dentro_geocerca and fila["velocidad_kmh"] > limite_control
        error_gps = fila["velocidad_kmh"] > VELOCIDAD_MAXIMA_VALIDA_KMH
        aceleracion_brusca = abs(fila["aceleracion_ms2"]) >= ACELERACION_BRUSCA_MS2

        if i == 0:
            estado = "Normal"
        elif error_gps:
            estado = "Posible error GPS"
        elif exceso_control:
            estado = "Alerta en punto de control"
        elif dentro_geocerca:
            estado = "Dentro de geocerca"
        elif exceso_tramo:
            estado = "Exceso de velocidad"
        elif aceleracion_brusca:
            estado = "Aceleración brusca"
        else:
            estado = "Normal"

        estados.append(estado)

    df["distancia_punto_fijo_m"] = distancias_control
    df["estado"] = estados

    return df


def calcular_eta(df):
    tiempo_total = df["tiempo"].max() - df["tiempo"].min()

    if pd.isna(tiempo_total) or tiempo_total <= 0:
        return 0.0

    return tiempo_total / 60


def contar_alertas(df):
    estados_alerta = {
        "Exceso de velocidad",
        "Alerta en punto de control",
        "Aceleración brusca",
        "Posible error GPS",
    }

    return int(df["estado"].isin(estados_alerta).sum())


# =============================================================================
# MAPAS Y GRAFICOS
# =============================================================================

def color_por_estado(estado):
    if estado == "Alerta en punto de control":
        return "purple"

    if estado in ("Exceso de velocidad", "Posible error GPS"):
        return "red"

    if estado == "Dentro de geocerca":
        return "orange"

    if estado == "Aceleración brusca":
        return "darkred"

    return "green"


def crear_mapa(
    df,
    puntos_ruta,
    origen,
    destino,
    punto_control,
    radio_metros,
    mapa_seleccion=False,
):
    centro = [df["latitud"].mean(), df["longitud"].mean()]

    mapa = folium.Map(location=centro, zoom_start=12, control_scale=True)

    folium.PolyLine(
        puntos_ruta,
        color="#2563eb",
        weight=6,
        opacity=0.85,
        tooltip="Ruta del vehículo",
    ).add_to(mapa)

    folium.Marker(
        origen,
        tooltip="Origen",
        popup="Origen",
        icon=folium.Icon(color="green", icon="play"),
    ).add_to(mapa)

    folium.Marker(
        destino,
        tooltip="Destino",
        popup="Destino",
        icon=folium.Icon(color="red", icon="stop"),
    ).add_to(mapa)

    folium.Marker(
        punto_control,
        tooltip="Punto fijo de control",
        popup="Punto fijo de control",
        icon=folium.Icon(color="purple", icon="flag"),
    ).add_to(mapa)

    folium.Circle(
        punto_control,
        radius=radio_metros,
        color="purple",
        fill=True,
        fill_color="purple",
        fill_opacity=0.14,
        tooltip=f"Geocerca: {radio_metros} m",
    ).add_to(mapa)

    for _, fila in df.iterrows():
        color = color_por_estado(fila["estado"])

        popup = f"""
        <b>Vehículo:</b> {fila['vehiculo']}<br>
        <b>Tiempo:</b> {fila['tiempo']:.1f} s<br>
        <b>Latitud:</b> {fila['latitud']:.6f}<br>
        <b>Longitud:</b> {fila['longitud']:.6f}<br>
        <b>Distancia tramo:</b> {fila['distancia_km']:.3f} km<br>
        <b>Velocidad:</b> {fila['velocidad_kmh']:.2f} km/h<br>
        <b>Aceleración:</b> {fila['aceleracion_ms2']:.2f} m/s²<br>
        <b>Distancia al punto fijo:</b> {fila['distancia_punto_fijo_m']:.1f} m<br>
        <b>Estado:</b> {fila['estado']}
        """

        folium.CircleMarker(
            [fila["latitud"], fila["longitud"]],
            radius=7,
            color=color,
            fill=True,
            fill_color=color,
            fill_opacity=0.9,
            popup=folium.Popup(popup, max_width=340),
            tooltip=f"{fila['estado']} | {fila['velocidad_kmh']:.1f} km/h",
        ).add_to(mapa)

    folium.Marker(
        [df.iloc[-1]["latitud"], df.iloc[-1]["longitud"]],
        tooltip="Última posición",
        popup="Última posición registrada",
        icon=folium.Icon(color="blue", icon="truck", prefix="fa"),
    ).add_to(mapa)

    if mapa_seleccion:
        folium.LatLngPopup().add_to(mapa)

    return mapa


def graficar_velocidad(df, limite_control):
    fig, ax = plt.subplots(figsize=(10, 4))

    ax.plot(
        df["tiempo"],
        df["velocidad_kmh"],
        marker="o",
        label="Velocidad instantánea aproximada",
    )

    ax.plot(
        df["tiempo"],
        df["limite_velocidad"],
        linestyle="--",
        label="Límite de velocidad del tramo",
    )

    ax.axhline(
        y=limite_control,
        color="red",
        linestyle=":",
        linewidth=2,
        label="Límite zona de control",
    )

    ax.set_title("Velocidad instantánea vs tiempo")
    ax.set_xlabel("Tiempo (s)")
    ax.set_ylabel("Velocidad (km/h)")
    ax.grid(True, alpha=0.35)
    ax.legend()

    return fig


def graficar_aceleracion(df):
    fig, ax = plt.subplots(figsize=(10, 4))

    ax.plot(
        df["tiempo"],
        df["aceleracion_ms2"],
        marker="o",
        color="#7c3aed",
        label="Aceleración aproximada",
    )

    ax.axhline(y=ACELERACION_BRUSCA_MS2, color="red", linestyle="--", linewidth=1)
    ax.axhline(y=-ACELERACION_BRUSCA_MS2, color="red", linestyle="--", linewidth=1)
    ax.axhline(y=0, color="black", linestyle=":", linewidth=1)

    ax.set_title("Aceleración vs tiempo")
    ax.set_xlabel("Tiempo (s)")
    ax.set_ylabel("Aceleración (m/s²)")
    ax.grid(True, alpha=0.35)
    ax.legend()

    return fig


def leer_csv_demo_o_subido(archivo_subido):
    if archivo_subido is not None:
        contenido = archivo_subido.getvalue().decode("utf-8")
        return pd.read_csv(StringIO(contenido))

    return pd.read_csv(ARCHIVO_DEMO)


def mostrar_explicacion_matematica():
    st.subheader("Explicación matemática")

    st.markdown(
        """
        La velocidad instantánea se define como la derivada de la posición respecto
        del tiempo: **v(t) = dx/dt**.

        Como el sistema trabaja con datos GPS discretos, se aproxima la derivada
        usando diferencias finitas:

        **v ≈ Δdistancia / Δtiempo**

        Además, la aceleración se calcula como la variación de la velocidad respecto
        del tiempo:

        **a ≈ Δvelocidad / Δtiempo**

        Esto permite detectar excesos de velocidad y cambios bruscos en la conducción.
        """
    )


# =============================================================================
# INTERFAZ STREAMLIT
# =============================================================================

st.set_page_config(
    page_title="Telemetría de Flotas",
    page_icon="🚚",
    layout="wide",
)

if "control_lat" not in st.session_state:
    st.session_state.control_lat = CONTROL_DEFECTO[0]

if "control_lon" not in st.session_state:
    st.session_state.control_lon = CONTROL_DEFECTO[1]

st.title("🚚 Sistema de Telemetría para Gestión de Flotas")
st.caption("ABPro de Cálculo Diferencial aplicado a Ingeniería en Informática")

with st.sidebar:
    st.header("Configuración")

    modo = st.radio(
        "Modo de ruta",
        ["Demo local simulado", "Google Routes API", "CSV existente"],
        help="Google usa una ruta real. Demo genera una ruta local que pasa por el punto fijo.",
    )

    st.divider()
    st.subheader("Origen y destino")

    col_a, col_b = st.columns(2)

    with col_a:
        origen_lat = st.number_input(
            "Origen latitud",
            value=ORIGEN_DEFECTO[0],
            format="%.6f",
        )
        origen_lon = st.number_input(
            "Origen longitud",
            value=ORIGEN_DEFECTO[1],
            format="%.6f",
        )

    with col_b:
        destino_lat = st.number_input(
            "Destino latitud",
            value=DESTINO_DEFECTO[0],
            format="%.6f",
        )
        destino_lon = st.number_input(
            "Destino longitud",
            value=DESTINO_DEFECTO[1],
            format="%.6f",
        )

    st.divider()
    st.subheader("Punto fijo de control")

    metodo_control = st.radio(
        "Forma de selección",
        ["Ingresar latitud/longitud", "Hacer clic en el mapa"],
    )

    lat_manual = st.number_input(
        "Latitud punto fijo",
        value=float(st.session_state.control_lat),
        format="%.6f",
    )

    lon_manual = st.number_input(
        "Longitud punto fijo",
        value=float(st.session_state.control_lon),
        format="%.6f",
    )

    if metodo_control == "Ingresar latitud/longitud":
        st.session_state.control_lat = lat_manual
        st.session_state.control_lon = lon_manual
    else:
        st.info("Haz clic en el mapa principal para guardar el punto fijo.")

    radio_metros = st.slider(
        "Radio de geocerca (m)",
        min_value=100,
        max_value=5000,
        value=1200,
        step=100,
    )

    limite_control = st.number_input(
        "Límite de velocidad zona control (km/h)",
        value=80.0,
        min_value=10.0,
        max_value=140.0,
    )

    st.divider()
    st.subheader("Simulación")

    cantidad_puntos = st.slider(
        "Cantidad de puntos GPS",
        min_value=12,
        max_value=50,
        value=28,
    )

    vehiculo = st.text_input(
        "Vehículo",
        value="Camion_01",
    )

    limite_base = st.number_input(
        "Límite general ruta (km/h)",
        value=100.0,
        min_value=30.0,
        max_value=140.0,
    )

    archivo_subido = None
    api_key = ""

    if modo == "Google Routes API":
        st.divider()
        st.subheader("Google Routes API")

        api_key = obtener_api_key()

        if api_key:
            st.success("API Key cargada desde el código o variable de entorno.")
        else:
            st.warning(
                "No hay API Key. Pega tu clave en la variable API_KEY_DIRECTA "
                "o configura GOOGLE_MAPS_API_KEY."
            )

    elif modo == "CSV existente":
        st.divider()
        archivo_subido = st.file_uploader("Subir CSV GPS", type=["csv"])


origen = [origen_lat, origen_lon]
destino = [destino_lat, destino_lon]
punto_control = [st.session_state.control_lat, st.session_state.control_lon]


# =============================================================================
# LOGICA PRINCIPAL
# =============================================================================

try:
    mensaje_ruta = ""
    advertencia_ruta = ""
    distancia_referencial_km = None
    duracion_google = None
    error_tecnico_google = ""

    if modo == "Google Routes API":
        if api_key:
            try:
                puntos_ruta, distancia_referencial_km, duracion_google = obtener_ruta_google(
                    api_key,
                    origen,
                    destino,
                    punto_control,
                )

                mensaje_ruta = (
                    "Ruta generada con Google Routes API usando el punto fijo "
                    "como waypoint/intermediate."
                )

            except Exception as error:
                error_tecnico_google = str(error)

                advertencia_ruta = (
                    f"{describir_error_google(error)} "
                    "Se usará una ruta demo como respaldo."
                )

                puntos_ruta = crear_ruta_demo(origen, punto_control, destino)

        else:
            advertencia_ruta = (
                "No se ingresó API Key. La app continúa en modo demo local."
            )

            puntos_ruta = crear_ruta_demo(origen, punto_control, destino)

        df_original = generar_datos_desde_ruta(
            puntos_ruta,
            cantidad_puntos,
            limite_base,
            vehiculo,
        )

    elif modo == "CSV existente":
        df_original = leer_csv_demo_o_subido(archivo_subido)
        puntos_ruta = df_original[["latitud", "longitud"]].values.tolist()
        origen = puntos_ruta[0]
        destino = puntos_ruta[-1]

        mensaje_ruta = (
            "Datos cargados desde CSV. El punto fijo se usa para geocerca y alertas."
        )

    else:
        puntos_ruta = crear_ruta_demo(origen, punto_control, destino)

        df_original = generar_datos_desde_ruta(
            puntos_ruta,
            cantidad_puntos,
            limite_base,
            vehiculo,
        )

        mensaje_ruta = "Ruta demo generada pasando por el punto fijo de control."

    df = preparar_datos(df_original)

    if len(df) < 2:
        st.error("Se necesitan al menos 2 registros GPS para calcular velocidad.")
        st.stop()

    df = agregar_alertas(
        df,
        punto_control[0],
        punto_control[1],
        radio_metros,
        limite_control,
    )

    if mensaje_ruta:
        st.success(mensaje_ruta)

    if advertencia_ruta:
        st.warning(advertencia_ruta)

    if error_tecnico_google:
        with st.expander("Ver detalle técnico del error de Google Routes API"):
            st.code(error_tecnico_google)

    velocidad_maxima = df["velocidad_kmh"].max()

    tiempo_horas = max(
        (df["tiempo"].max() - df["tiempo"].min()) / 3600,
        0.0001,
    )

    velocidad_promedio = df["distancia_km"].sum() / tiempo_horas
    cantidad_alertas = contar_alertas(df)
    distancia_total = df["distancia_km"].sum()
    eta_minutos = calcular_eta(df)
    aceleracion_maxima = df["aceleracion_ms2"].abs().max()

    col1, col2, col3 = st.columns(3)

    col1.metric("Vel. máxima (km/h)", f"{velocidad_maxima:.1f}")
    col2.metric("Vel. promedio (km/h)", f"{velocidad_promedio:.1f}")
    col3.metric("Alertas", cantidad_alertas)

    col4, col5, col6 = st.columns(3)

    col4.metric("Distancia total (km)", f"{distancia_total:.2f}")
    col5.metric("ETA estimado (min)", f"{eta_minutos:.1f}")
    col6.metric("Aceleración máxima (m/s²)", f"{aceleracion_maxima:.2f}")

    if distancia_referencial_km is not None:
        st.info(
            f"Google estimó {distancia_referencial_km:.2f} km y duración referencial "
            f"{duracion_google}. Punto fijo: "
            f"{punto_control[0]:.6f}, {punto_control[1]:.6f}"
        )

    else:
        st.info(
            f"Punto fijo de control: {punto_control[0]:.6f}, {punto_control[1]:.6f} | "
            f"Radio geocerca: {radio_metros} m | "
            f"Límite zona: {limite_control:.0f} km/h"
        )

    st.subheader("Mapa interactivo")

    st.caption(
        "Si seleccionaste la opción de clic, haz clic en el mapa para mover el punto fijo "
        "y regenerar la ruta pasando por esa coordenada."
    )

    mapa = crear_mapa(
        df,
        puntos_ruta,
        origen,
        destino,
        punto_control,
        radio_metros,
        mapa_seleccion=(metodo_control == "Hacer clic en el mapa"),
    )

    resultado_mapa = st_folium(
        mapa,
        width=None,
        height=560,
        returned_objects=["last_clicked"],
        key="mapa_principal",
    )

    if metodo_control == "Hacer clic en el mapa" and resultado_mapa.get("last_clicked"):
        click = resultado_mapa["last_clicked"]

        nueva_lat = round(float(click["lat"]), 6)
        nueva_lon = round(float(click["lng"]), 6)

        if (
            nueva_lat != round(float(st.session_state.control_lat), 6)
            or nueva_lon != round(float(st.session_state.control_lon), 6)
        ):
            st.session_state.control_lat = nueva_lat
            st.session_state.control_lon = nueva_lon
            st.rerun()

    mostrar_explicacion_matematica()

    tab1, tab2, tab3 = st.tabs(
        [
            "Tabla de resultados",
            "Velocidad vs tiempo",
            "Aceleración vs tiempo",
        ]
    )

    columnas_tabla = [
        "tiempo",
        "latitud",
        "longitud",
        "distancia_km",
        "velocidad_kmh",
        "aceleracion_ms2",
        "distancia_punto_fijo_m",
        "estado",
    ]

    with tab1:
        tabla = df[columnas_tabla].rename(
            columns={
                "distancia_km": "distancia",
                "velocidad_kmh": "velocidad",
                "aceleracion_ms2": "aceleración",
                "distancia_punto_fijo_m": "distancia al punto fijo",
            }
        )

        st.dataframe(tabla, width="stretch")

        csv = tabla.to_csv(index=False).encode("utf-8")

        st.download_button(
            "Descargar resultados en CSV",
            data=csv,
            file_name="resultados_telemetria.csv",
            mime="text/csv",
        )

    with tab2:
        st.pyplot(graficar_velocidad(df, limite_control))

    with tab3:
        st.pyplot(graficar_aceleracion(df))


except FileNotFoundError:
    st.error(
        "No se encontró datos_gps.csv. Déjalo junto a app.py o sube un CSV desde el panel."
    )

except Exception as error:
    st.error(f"Ocurrió un error en la aplicación: {error}")