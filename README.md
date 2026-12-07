# FleetDeriv GPS

Dashboard de telemetría vehicular desarrollado como proyecto ABPro de Cálculo Diferencial aplicado a Ingeniería en Informática. A partir de posiciones GPS discretas, estima velocidad y aceleración, detecta excesos y muestra el paso por una zona de control.

![Dashboard de FleetDeriv GPS con las métricas de la simulación y el mapa de la geocerca](assets/fleetderiv-dashboard.png)

## Prueba rápida

Ejecuta estos comandos desde la raíz del repositorio con Python 3.13.

```powershell
python -m pip install -r telemetria_flotas_mapa/requirements.txt
python -m streamlit run telemetria_flotas_mapa/app.py
```

1. Abre **Simulación local**. El tablero genera un recorrido de ejemplo en La Araucanía y muestra el mapa, las métricas y los eventos.
2. Reduce el radio a **100 m** para ver un cruce estimado entre dos muestras. Prueba también **Elegir punto en el mapa** para mover la geocerca.
3. Cambia a **Archivo CSV** y alterna entre los dos vehículos del archivo de ejemplo. En **Registros** puedes filtrar eventos y descargar el resultado.

La simulación y el análisis de CSV funcionan sin credenciales. El mapa base requiere conexión a Internet. **Consultar trayecto en Google Maps** abre un enlace externo con el origen, el destino y el punto de control de la simulación.

## Datos de entrada

El archivo debe estar en UTF-8, con columnas separadas por comas y decimales con punto. `tiempo` representa segundos no negativos. Las posiciones se expresan en grados decimales y los límites en km/h.

```csv
tiempo,vehiculo,latitud,longitud,limite_velocidad
0,Camion_01,-38.768700,-72.606900,50
105,Camion_01,-38.750200,-72.594500,50
```

`tiempo`, `latitud` y `longitud` son obligatorias. Si faltan `vehiculo` o `limite_velocidad`, el tablero usa `Camion_01` y 100 km/h. Se descartan las filas con posiciones o tiempos inválidos. Ante tiempos duplicados de un vehículo, se conserva la primera fila válida. Cada vehículo necesita dos tiempos distintos para estimar velocidad.

## Método

| Indicador | Cálculo |
| --- | --- |
| Velocidad de tramo | Distancia de Haversine entre dos posiciones consecutivas del vehículo dividida por el tiempo entre muestras. |
| Aceleración | Diferencia de velocidades, en m/s, dividida por el tiempo entre los puntos medios de dos intervalos válidos. |
| Geocerca | Distancia al punto de control. Si ambas posiciones están fuera, se busca un posible cruce en el segmento que las une mediante una proyección local. |
| Calidad GPS | Los tramos sobre 180 km/h se marcan como posibles errores GPS y se excluyen de distancia válida, velocidad máxima y alertas de conducción. |

Las alertas se pueden superponer. Los excesos dentro de la geocerca se estiman usando la velocidad media del tramo que toca la zona. Los límites de la simulación son parámetros del escenario.

## Código y pruebas

- [`app.py`](telemetria_flotas_mapa/app.py) define el flujo del tablero en Streamlit.
- [`telemetria.py`](telemetria_flotas_mapa/telemetria.py) valida los datos y calcula las métricas y alertas.
- [`vistas.py`](telemetria_flotas_mapa/vistas.py) construye el mapa con Folium y los gráficos con Altair.

```powershell
python -m unittest discover -s tests -v
```
