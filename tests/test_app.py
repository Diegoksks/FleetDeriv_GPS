import unittest
from pathlib import Path

from streamlit.testing.v1 import AppTest


APP = Path(__file__).resolve().parents[1] / "telemetria_flotas_mapa" / "app.py"


class TableroTest(unittest.TestCase):
    def test_simulacion_y_cruce_entre_muestras(self):
        tablero = AppTest.from_file(str(APP)).run(timeout=25)
        self.assertFalse(tablero.exception)
        self.assertEqual([tab.label for tab in tablero.tabs], ["Mapa", "Velocidad", "Aceleración", "Registros"])
        self.assertEqual(len(tablero.metric), 4)
        tablero.slider(key="radio").set_value(100).run(timeout=25)
        self.assertFalse(tablero.exception)
        self.assertTrue(any("Cruces estimados 1" in pie.value for pie in tablero.caption))

    def test_csv_de_ejemplo_y_selector_de_vehiculo(self):
        tablero = AppTest.from_file(str(APP)).run(timeout=25)
        tablero.selectbox(key="fuente").select("Archivo CSV").run(timeout=25)
        self.assertFalse(tablero.exception)
        self.assertEqual(tablero.dataframe[0].value["Vehículo"].unique().tolist(), ["Camion_01"])
        selector = next(campo for campo in tablero.selectbox if campo.label == "Vehículo analizado")
        selector.select("Furgon_02").run(timeout=25)
        self.assertFalse(tablero.exception)
        self.assertEqual(tablero.dataframe[0].value["Vehículo"].unique().tolist(), ["Furgon_02"])
