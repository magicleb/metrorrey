# Metrorrey: ruta óptima con A*

Aplicación que calcula con el algoritmo A* el mejor trayecto entre dos estaciones de las líneas 1, 2 y 3
del metro de Monterrey. Práctica de Inteligencia Artificial, curso 2026-27.

## Requisitos

* Python 3.10 o superior (probado con 3.10 y 3.13).
* Conexión a internet para el mapa (Leaflet y OpenStreetMap). Sin internet, la app funciona pero el mapa no
  se dibuja.

## Instalación y ejecución

Desde la carpeta `metrorrey` (donde está `app.py`):

```
python -m pip install -r requisitos.txt
python -m streamlit run app.py
```

Se abre el navegador en http://localhost:8501. Para parar la app, `Ctrl+C` en la terminal.

* Si `python` no se reconoce, probad `py`; si tampoco, instalad Python desde python.org marcando
  «Add python.exe to PATH».
* Ejecutadlo siempre desde la carpeta `metrorrey`, para que Streamlit encuentre `.streamlit/config.toml`.
* Si se cambian los CSV de `datos/`, hay que reiniciar la app.
