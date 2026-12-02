from pathlib import Path

# Rutas absolutas: la app y los tests funcionan aunque se lancen desde otra carpeta.
RAIZ = Path(__file__).resolve().parent.parent
DIR_DATOS = RAIZ / "datos"
FICHERO_ESTACIONES = DIR_DATOS / "estaciones.csv"
FICHERO_TRAMOS = DIR_DATOS / "tramos.csv"
FICHERO_HORARIOS = DIR_DATOS / "horarios.csv"

SEPARADOR_CSV = ";"
CODIFICACION_CSV = "utf-8-sig"   # los CSV llevan BOM; con "utf-8" la 1.ª columna sale como "﻿id_nodo"

# Valores que datos.py acepta en las columnas linea y tipo_tramo
LINEAS = ("L1", "L2", "L3")
TIPOS_TRAMO = ("VIA", "TRANSBORDO_TREN", "TRANSBORDO_PIE")

MINUTOS_DIA = 1440
# Según la web de Metrorrey, el acceso es desde las 4:45 y el primer tren a las 5:00: quien llega
# antes de las 5:00 espera al primer tren en vez de quedarse sin ruta.
ACCESO_ANTES_DEL_PRIMER_TREN = 15

# Cada entrada crea un control en la barra lateral y llega a costes.py (y a heuristica.py) dentro del
# diccionario `opciones` con su `clave`.
OPCIONES: list = [
    {"clave": "movilidad_reducida", "tipo": "checkbox", "etiqueta": "Movilidad reducida", "defecto": False,
     "ayuda": "Solo se entra, se sale y se cambia de línea en estaciones accesibles, "
              "y los transbordos a pie tardan 1,5 veces más."},
]


def opciones_por_defecto() -> dict:
    """{clave: valor por defecto} de todas las opciones."""
    return {op["clave"]: op["defecto"] for op in OPCIONES}
