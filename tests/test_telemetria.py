import unittest
from io import BytesIO

import pandas as pd

from telemetria_flotas_mapa.telemetria import (
    CONTROL_DEFECTO, DESTINO_DEFECTO, ORIGEN_DEFECTO, agregar_alertas, calcular_telemetria,
    crear_ruta_demo, distancia_km, leer_csv, limpiar_datos, muestrear_ruta, simular_telemetria,
)


class TelemetriaTest(unittest.TestCase):
    def test_tramos_independientes_por_vehiculo(self):
        datos = pd.DataFrame({
            "vehiculo": ["A", "B", "B", "A"], "tiempo": [0, 0, 60, 60],
            "latitud": [0, 0, 0, 0], "longitud": [0, 1, 1.01, 0.01],
        })
        limpios, descartados = limpiar_datos(datos)
        df = calcular_telemetria(limpios)
        self.assertEqual(descartados, 0)
        self.assertEqual(df["velocidad_kmh"].isna().tolist(), [True, False, True, False])
        for velocidad in df["velocidad_kmh"].dropna():
            self.assertAlmostEqual(velocidad, 66.717, places=2)

    def test_limpiar_csv_antes_de_calcular_y_dibujar(self):
        csv = BytesIO(
            b"tiempo,latitud,longitud,vehiculo,limite_velocidad\n"
            b"60,0,0.01,001,-20\n0,0,0,001,40\n60,0,0.02,001,50\n"
            b"120,91,0,001,50\ninf,0,0,001,50\n-1,0,0,001,50\n"
        )
        df, descartados = limpiar_datos(leer_csv(csv))
        self.assertEqual(descartados, 4)
        self.assertEqual(df["tiempo"].tolist(), [0, 60])
        self.assertEqual(df["vehiculo"].tolist(), ["001", "001"])
        self.assertEqual(df["limite_velocidad"].tolist(), [40, 100])
        with self.assertRaisesRegex(ValueError, "longitud"):
            limpiar_datos(pd.DataFrame(columns=["tiempo", "latitud"]))

    def test_error_gps_excluido_de_velocidad_distancia_y_aceleracion(self):
        datos = pd.DataFrame({
            "tiempo": [0, 60, 120, 180, 240],
            "latitud": [0] * 5, "longitud": [0, 0.01, 0.5, 0.51, 0.52],
        })
        df = calcular_telemetria(limpiar_datos(datos)[0])
        self.assertEqual(df["posible_error_gps"].tolist(), [False, False, True, False, False])
        self.assertGreater(df.loc[2, "velocidad_observada_kmh"], 180)
        self.assertAlmostEqual(df["distancia_tramo_km"].sum(), distancia_km(0, 0, 0, 0.03))
        self.assertLess(df["velocidad_kmh"].max(), 70)
        self.assertTrue(pd.isna(df.loc[3, "aceleracion_ms2"]))
        self.assertAlmostEqual(df.loc[4, "aceleracion_ms2"], 0)

    def test_aceleracion_con_intervalos_desiguales(self):
        datos = pd.DataFrame({"tiempo": [0, 10, 40], "latitud": [0, 0, 0], "longitud": [0, 0.001, 0.006]})
        df = calcular_telemetria(limpiar_datos(datos)[0])
        diferencia = df.loc[2, "velocidad_kmh"] - df.loc[1, "velocidad_kmh"]
        self.assertTrue(pd.isna(df.loc[1, "aceleracion_ms2"]))
        self.assertAlmostEqual(df.loc[2, "aceleracion_ms2"], diferencia / 3.6 / 20)

    def test_cruce_estimado_y_alertas_simultaneas(self):
        datos = pd.DataFrame({
            "tiempo": [0, 25, 45, 65], "latitud": [0, 0, 0, 0], "longitud": [-0.002, 0.002, 0.0, -0.002],
            "limite_velocidad": [35, 35, 35, 35],
        })
        df = calcular_telemetria(limpiar_datos(datos)[0])
        resultado = agregar_alertas(df, (0, 0), 100, 35)
        self.assertEqual(resultado["cruce_estimado"].tolist(), [False, True, False, False])
        self.assertEqual(resultado["dentro_geocerca"].tolist(), [False, False, True, False])
        self.assertEqual(resultado["exceso_tramo"].tolist(), [False, True, True, True])
        self.assertEqual(resultado["exceso_control"].tolist(), [False, True, True, True])

    def test_muestreo_interpola_y_respeta_el_total_pedido(self):
        ruta = [(0, 0), (0, 0), (0, 1)]
        puntos = muestrear_ruta(ruta, 7)
        self.assertEqual(len(puntos), 7)
        self.assertEqual(puntos[0], ruta[0])
        self.assertEqual(puntos[-1], ruta[-1])
        self.assertAlmostEqual(puntos[3][1], 0.5)

    def test_demo_detecta_geocerca_de_cien_metros(self):
        ruta = crear_ruta_demo(ORIGEN_DEFECTO, CONTROL_DEFECTO, DESTINO_DEFECTO)
        datos = simular_telemetria(ruta, 28, 100, "Camion_01")
        df = calcular_telemetria(limpiar_datos(datos)[0])
        resultado = agregar_alertas(df, CONTROL_DEFECTO, 100, 60)
        self.assertEqual(resultado["dentro_geocerca"].sum(), 0)
        self.assertEqual(resultado["cruce_estimado"].sum(), 1)


if __name__ == "__main__":
    unittest.main()
