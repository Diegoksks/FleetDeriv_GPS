# Sistema de Telemetría para Gestión de Flotas

Proyecto ABPro de Cálculo Diferencial aplicado a Ingeniería en Informática.

La aplicación permite simular y analizar la telemetría GPS de un vehículo de flota. El usuario puede marcar un punto fijo de control en el mapa o ingresarlo manualmente, generar una ruta que pase por ese punto, calcular velocidad instantánea aproximada, aceleración y alertas de conducción.

## Funcionalidades principales

- Dashboard interactivo en Streamlit.
- Mapa interactivo con Folium y streamlit-folium.
- Selección del punto fijo de control por latitud/longitud o clic en el mapa.
- Geocerca configurable en metros.
- Límite de velocidad configurable para la zona de control.
- Modo demo local sin API Key.
- Opción de Google Routes API para calcular rutas reales por carretera.
- Waypoint/intermediate en Google Routes API para forzar paso por el punto fijo.
- Simulación automática de puntos GPS sobre la ruta.
- Cálculo de velocidad instantánea aproximada y aceleración.
- Detección de estados: normal, exceso de velocidad, dentro de geocerca, alerta en punto de control, aceleración brusca y posible error GPS.
- Gráficos de velocidad y aceleración.
- Tabla de resultados y descarga en CSV.

## Instalación

Abre una terminal en la carpeta del proyecto e instala las dependencias:

```bash
pip install -r requirements.txt
```

## Ejecución

Ejecuta la aplicación con:

```bash
streamlit run app.py
```

La app funciona aunque no tengas API Key de Google, usando el modo **Demo local simulado**.

## Uso de Google Routes API

Para usar rutas reales por carretera necesitas:

1. Crear o usar un proyecto en Google Cloud.
2. Habilitar **Routes API**.
3. Crear una API Key en Google Maps Platform.
4. Ingresar la API Key en el sidebar de la app o definirla como variable de entorno.

En Windows puedes definirla así:

```bash
setx GOOGLE_MAPS_API_KEY "TU_API_KEY"
```

Luego cierra y vuelve a abrir la terminal antes de ejecutar Streamlit.

La API Key no se guarda en el código, no se muestra en pantalla y no se escribe en archivos del proyecto.

## Punto fijo de control y geocerca

El punto fijo de control representa una zona importante para la flota, por ejemplo una entrada a planta, un cruce crítico, una zona escolar o un punto de fiscalización.

Puedes seleccionarlo de dos formas:

- Ingresando latitud y longitud en el panel lateral.
- Eligiendo **Hacer clic en el mapa** y marcando el punto directamente.

La geocerca es un radio alrededor del punto fijo. Si el vehículo entra a esa zona, la app lo detecta. Si además supera el límite de velocidad configurado para esa zona, se genera una alerta crítica en el punto de control.

## Aplicación de Cálculo Diferencial

La velocidad instantánea se define como la derivada de la posición respecto del tiempo:

```text
v(t) = dx/dt
```

Como el sistema trabaja con datos GPS discretos, se aproxima la derivada usando diferencias finitas:

```text
v ≈ Δdistancia / Δtiempo
```

Además, la aceleración se calcula como la variación de la velocidad respecto del tiempo:

```text
a ≈ Δvelocidad / Δtiempo
```

Esto permite detectar excesos de velocidad, cambios bruscos en la conducción y posibles errores GPS cuando la velocidad calculada es exageradamente alta.

## CSV de ejemplo

El archivo `datos_gps.csv` usa estas columnas:

```csv
tiempo,vehiculo,latitud,longitud,limite_velocidad
```

Ejemplo:

```csv
0,Camion_01,-38.768700,-72.606900,50
105,Camion_01,-38.750200,-72.594500,50
```

## Archivos del proyecto

```text
telemetria_flotas_mapa/
├── app.py
├── datos_gps.csv
├── requirements.txt
└── README.md
```
