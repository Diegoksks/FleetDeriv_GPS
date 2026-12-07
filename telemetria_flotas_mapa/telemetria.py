"""Simulación y análisis de series GPS, independientes de Streamlit."""

import math
from bisect import bisect_right
from pathlib import Path

import numpy as np
import pandas as pd

RADIO_TIERRA_KM = 6371.0
LIMITE_DEFECTO_KMH = 100.0
VELOCIDAD_MAXIMA_VALIDA_KMH = 180.0
ACELERACION_BRUSCA_MS2 = 1.5
ORIGEN_DEFECTO = (-38.768700, -72.606900)
DESTINO_DEFECTO = (-38.535900, -72.436100)
CONTROL_DEFECTO = (-38.679200, -72.538800)
ARCHIVO_DEMO = Path(__file__).with_name("datos_gps.csv")
COLUMNAS_REQUERIDAS = ("tiempo", "latitud", "longitud")


def distancia_km(lat1, lon1, lat2, lon2):
    """Distancia de Haversine para números o series de coordenadas."""
    lat1, lon1, lat2, lon2 = (np.radians(x) for x in (lat1, lon1, lat2, lon2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 2 * RADIO_TIERRA_KM * np.arcsin(np.sqrt(np.clip(a, 0, 1)))


def leer_csv(archivo=None):
    fuente = ARCHIVO_DEMO if archivo is None else archivo
    try:
        return pd.read_csv(fuente, encoding="utf-8-sig", dtype={"vehiculo": "string"}, keep_default_na=False)
    except (UnicodeError, pd.errors.ParserError, pd.errors.EmptyDataError) as error:
        raise ValueError("Usa un CSV UTF-8 con encabezados y columnas separadas por comas.") from error


def limpiar_datos(datos):
    """Valida coordenadas y tiempos, y devuelve las filas limpias y su descarte."""
    faltantes = [columna for columna in COLUMNAS_REQUERIDAS if columna not in datos]
    if faltantes:
        raise ValueError(f"Faltan columnas en el CSV: {', '.join(faltantes)}.")

    df = datos.loc[:, list(COLUMNAS_REQUERIDAS)].copy()
    df = df.apply(pd.to_numeric, errors="coerce")
    df["vehiculo"] = (
        datos["vehiculo"].astype("string").str.strip().replace("", pd.NA).fillna("Camion_01")
        if "vehiculo" in datos else "Camion_01"
    )
    if "limite_velocidad" in datos:
        limites = pd.to_numeric(datos["limite_velocidad"], errors="coerce")
        df["limite_velocidad"] = limites.where(limites.gt(0) & np.isfinite(limites), LIMITE_DEFECTO_KMH)
    else:
        df["limite_velocidad"] = LIMITE_DEFECTO_KMH

    validas = (
        df["tiempo"].ge(0) & np.isfinite(df["tiempo"])
        & df["latitud"].between(-90, 90) & df["longitud"].between(-180, 180)
    )
    df = df.loc[validas].drop_duplicates(subset=["vehiculo", "tiempo"], keep="first")
    df = df.sort_values(["vehiculo", "tiempo"], ignore_index=True)
    return df, len(datos) - len(df)


def calcular_telemetria(df):
    """Calcula velocidades de tramo y aceleración entre intervalos válidos."""
    resultado = df.copy()
    por_vehiculo = resultado.groupby("vehiculo", sort=False)
    anterior = por_vehiculo[["latitud", "longitud"]].shift()
    dt = por_vehiculo["tiempo"].diff()
    distancia = distancia_km(anterior["latitud"], anterior["longitud"], df["latitud"], df["longitud"])
    velocidad = distancia * 3600 / dt
    invalido = velocidad.gt(VELOCIDAD_MAXIMA_VALIDA_KMH)

    resultado["posible_error_gps"] = invalido
    resultado["velocidad_observada_kmh"] = velocidad
    resultado["distancia_tramo_km"] = distancia.where(~invalido)
    resultado["velocidad_kmh"] = velocidad.where(~invalido)
    resultado["intervalo_valido_s"] = dt.where(~invalido)
    velocidad_anterior = por_vehiculo["velocidad_kmh"].shift()
    dt_anterior = por_vehiculo["intervalo_valido_s"].shift()
    dt_puntos_medios = (resultado["intervalo_valido_s"] + dt_anterior) / 2
    resultado["aceleracion_ms2"] = (resultado["velocidad_kmh"] - velocidad_anterior) / (3.6 * dt_puntos_medios)
    return resultado


def distancia_a_segmento_m(lat, lon, lat_anterior, lon_anterior, control):
    """Distancia aproximada a un tramo usando una proyección local."""
    lat_c, lon_c = control
    delta_lon = (lon - lon_anterior + 180) % 360 - 180
    # Desenvuelve ambas longitudes alrededor del punto medio del tramo.
    lon_central = (lon_anterior + delta_lon / 2 - lon_c + 180) % 360 - 180
    metros_grado = math.pi * RADIO_TIERRA_KM * 1000 / 180
    escala_lon = metros_grado * math.cos(math.radians(lat_c))
    x = (lon_central - delta_lon / 2) * escala_lon
    y = (lat_anterior - lat_c) * metros_grado
    dx = delta_lon * escala_lon
    dy = (lat - lat_anterior) * metros_grado
    largo_cuadrado = dx**2 + dy**2
    fraccion = (-(x * dx + y * dy) / largo_cuadrado.where(largo_cuadrado.gt(0))).clip(0, 1).fillna(0)
    return np.hypot(x + fraccion * dx, y + fraccion * dy)


def agregar_alertas(df, control, radio_metros, limite_control):
    resultado = df.copy()
    distancia_control = distancia_km(*control, df["latitud"], df["longitud"]) * 1000
    dentro = distancia_control.le(radio_metros)
    por_vehiculo = df.groupby("vehiculo", sort=False)
    anterior = por_vehiculo[["latitud", "longitud"]].shift()
    distancia_tramo = distancia_a_segmento_m(
        df["latitud"], df["longitud"], anterior["latitud"], anterior["longitud"], control,
    )
    dentro_anterior = dentro.groupby(df["vehiculo"], sort=False).shift(fill_value=False)
    cruce = ~dentro & ~dentro_anterior & df["velocidad_kmh"].notna() & distancia_tramo.le(radio_metros)
    resultado["distancia_control_m"] = distancia_control
    resultado["dentro_geocerca"] = dentro
    resultado["cruce_estimado"] = cruce
    resultado["exceso_tramo"] = df["velocidad_kmh"].gt(df["limite_velocidad"])
    resultado["exceso_control"] = (dentro | dentro_anterior | cruce) & df["velocidad_kmh"].gt(limite_control)
    resultado["aceleracion_brusca"] = df["aceleracion_ms2"].ge(ACELERACION_BRUSCA_MS2)
    resultado["frenada_brusca"] = df["aceleracion_ms2"].le(-ACELERACION_BRUSCA_MS2)
    return resultado


def crear_ruta_demo(origen, control, destino):
    ruta = []
    for inicio, fin, curvatura in ((origen, control, 0.0016), (control, destino, -0.0014)):
        delta_lon = (fin[1] - inicio[1] + 180) % 360 - 180
        for i in range(34):
            t = i / 34
            curva = math.sin(math.pi * t) * curvatura if inicio != fin else 0
            lat = min(90, max(-90, inicio[0] + (fin[0] - inicio[0]) * t + curva))
            lon = inicio[1] + delta_lon * t + curva * 0.6
            ruta.append((lat, (lon + 180) % 360 - 180))
    return [*ruta, destino]


def muestrear_ruta(ruta, cantidad):
    """Interpola cualquier cantidad de puntos por distancia acumulada."""
    coordenadas = np.asarray(ruta, dtype=float)
    lat, lon = coordenadas.T
    distancias = distancia_km(lat[:-1], lon[:-1], lat[1:], lon[1:])
    acumulada = np.r_[0, np.cumsum(distancias)]
    if acumulada[-1] == 0:
        raise ValueError("Indica coordenadas distintas para generar un recorrido.")

    muestras = [ruta[0]]
    for objetivo in np.linspace(0, acumulada[-1], cantidad)[1:-1]:
        i = bisect_right(acumulada, objetivo) - 1
        fraccion = (objetivo - acumulada[i]) / (acumulada[i + 1] - acumulada[i])
        delta_lon = (lon[i + 1] - lon[i] + 180) % 360 - 180
        muestras.append((lat[i] + fraccion * (lat[i + 1] - lat[i]), (lon[i] + delta_lon * fraccion + 180) % 360 - 180))
    return [*muestras, ruta[-1]]


def simular_telemetria(ruta, cantidad, limite_base, vehiculo):
    puntos = np.asarray(muestrear_ruta(ruta, cantidad))
    lat, lon = puntos.T
    avance = np.linspace(0, 1, cantidad)
    limites = np.select([avance < 0.25, avance < 0.55], [min(limite_base, 50), min(limite_base, 80)], default=limite_base)
    velocidades = limites * 0.76
    for i in (4, 5, 12, 13, 20):
        if i < cantidad:
            velocidades[i] = limites[i] + 22
    for i in (8, 16):
        if i < cantidad:
            velocidades[i] = VELOCIDAD_MAXIMA_VALIDA_KMH + 25
    distancias = distancia_km(lat[:-1], lon[:-1], lat[1:], lon[1:])
    intervalos = np.maximum(distancias * 3600 / velocidades[1:], 0.01)
    return pd.DataFrame({
        "tiempo": np.r_[0, np.cumsum(intervalos)], "vehiculo": vehiculo,
        "latitud": lat, "longitud": lon, "limite_velocidad": limites,
    })
