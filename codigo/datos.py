from __future__ import annotations

import csv
import math
import re
from pathlib import Path

from . import config
from .modelos import Estacion, Franja, Tramo


# Todos los errores de formato de los CSV lanzan ErrorDatos con el fichero y la línea, y la interfaz los
# muestra al arrancar. La coherencia entre ficheros (tramos que unen nodos existentes, min_ida/min_vuelta,
# red conexa) se comprueba al construir el grafo (grafo.py).
class ErrorDatos(ValueError):
    """Un CSV no tiene el formato esperado (el mensaje dice cuál y en qué línea)."""


def _leer(ruta, columnas):
    """Devuelve [(nº de línea, {columna: texto})] y comprueba que estén las columnas pedidas."""
    ruta = Path(ruta)
    if not ruta.exists():
        raise ErrorDatos(f"No encuentro el fichero {ruta}")
    try:
        with open(ruta, encoding=config.CODIFICACION_CSV, newline="") as f:
            lector = csv.DictReader(f, delimiter=config.SEPARADOR_CSV)
            cabecera = [c.strip() for c in (lector.fieldnames or [])]
            faltan = [c for c in columnas if c not in cabecera]
            if faltan:
                raise ErrorDatos(
                    f"{ruta.name}: faltan las columnas {faltan} (cabecera leída: {cabecera}). "
                    f"¿Separador '{config.SEPARADOR_CSV}' y codificación UTF-8?"
                )
            filas = []
            for n, fila in enumerate(lector, start=2):        # línea 1 = cabecera, como en Excel
                limpia = {(k or "").strip(): (v or "").strip() for k, v in fila.items() if k}
                if any(limpia.values()):                       # se saltan las filas vacías
                    filas.append((n, limpia))
    except UnicodeDecodeError:
        raise ErrorDatos(
            f"{ruta.name} no está en UTF-8 (probablemente se guardó desde Excel como CSV normal). "
            f"Vuelve a guardarlo como «CSV UTF-8 (delimitado por comas)» manteniendo el separador '{config.SEPARADOR_CSV}'."
        ) from None
    return filas


def _numero(texto, ruta, n, columna) -> float:
    try:
        valor = float(texto.replace(",", "."))      # Excel en español escribe "2,5"
    except ValueError:
        valor = math.nan
    if not math.isfinite(valor):                     # float() acepta "nan" e "inf"
        raise ErrorDatos(
            f"{Path(ruta).name}, línea {n}: «{texto}» no es un número válido en la columna {columna}"
        )
    return valor


def _texto(f, columna, ruta, n) -> str:
    """Valor obligatorio de texto: no puede estar vacío."""
    if not f.get(columna):
        raise ErrorDatos(f"{Path(ruta).name}, línea {n}: la columna {columna} está vacía")
    return f[columna]


def _si_no(texto, ruta, n, columna) -> bool:
    t = texto.strip().upper()
    if t in ("SI", "SÍ", "S", "TRUE", "1"):
        return True
    if t in ("NO", "N", "FALSE", "0"):
        return False
    raise ErrorDatos(f"{Path(ruta).name}, línea {n}: «{texto}» debería ser SI o NO en la columna {columna}")


def a_minutos(texto: str) -> int:
    """'5:00' -> 300; '23:55' -> 1435."""
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", texto.strip())
    if not m or int(m[2]) > 59 or int(m[1]) > 24:
        raise ValueError(f"«{texto}» no es una hora H:MM válida")
    return int(m[1]) * 60 + int(m[2])


def cargar_estaciones(ruta=None) -> list[Estacion]:
    ruta = Path(ruta or config.FICHERO_ESTACIONES)
    estaciones, vistos = [], set()
    for n, f in _leer(ruta, ["id_nodo", "nombre", "linea", "latitud", "longitud", "min_ida", "min_vuelta"]):
        id_nodo = _texto(f, "id_nodo", ruta, n)
        nombre = _texto(f, "nombre", ruta, n)
        linea = _texto(f, "linea", ruta, n)
        if linea not in config.LINEAS:
            raise ErrorDatos(f"{ruta.name}, línea {n}: línea «{linea}» desconocida (válidas: {', '.join(config.LINEAS)})")
        if id_nodo in vistos:
            raise ErrorDatos(f"{ruta.name}, línea {n}: id_nodo repetido ({id_nodo})")
        vistos.add(id_nodo)
        lat = _numero(f["latitud"], ruta, n, "latitud")
        lon = _numero(f["longitud"], ruta, n, "longitud")
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ErrorDatos(f"{ruta.name}, línea {n}: coordenadas fuera de rango ({lat}, {lon})")
        min_ida = _numero(_texto(f, "min_ida", ruta, n), ruta, n, "min_ida")
        min_vuelta = _numero(_texto(f, "min_vuelta", ruta, n), ruta, n, "min_vuelta")
        if min_ida < 0 or min_vuelta < 0:
            raise ErrorDatos(f"{ruta.name}, línea {n}: min_ida y min_vuelta no pueden ser negativos")
        estaciones.append(Estacion(
            id=id_nodo,
            nombre=nombre,
            linea=linea,
            lat=lat,
            lon=lon,
            min_ida=min_ida,
            min_vuelta=min_vuelta,
            accesible=_si_no(f.get("accesible") or "SI", ruta, n, "accesible"),   # vacío = accesible
        ))
    if not estaciones:
        raise ErrorDatos(f"{ruta.name}: no contiene estaciones")
    return estaciones


def cargar_tramos(ruta=None) -> list[Tramo]:
    ruta = Path(ruta or config.FICHERO_TRAMOS)
    tramos = []
    for n, f in _leer(ruta, ["origen_id", "destino_id", "tipo_tramo", "tiempo_min"]):
        minutos = _numero(f["tiempo_min"], ruta, n, "tiempo_min")
        if minutos < 0:
            raise ErrorDatos(f"{ruta.name}, línea {n}: tiempo_min negativo ({minutos})")
        tipo = f["tipo_tramo"].upper()
        if tipo not in config.TIPOS_TRAMO:
            raise ErrorDatos(f"{ruta.name}, línea {n}: tipo_tramo «{f['tipo_tramo']}» desconocido "
                             f"(válidos: {', '.join(config.TIPOS_TRAMO)})")
        tramos.append(Tramo(_texto(f, "origen_id", ruta, n), _texto(f, "destino_id", ruta, n), tipo, minutos))
    if not tramos:
        raise ErrorDatos(f"{ruta.name}: no contiene tramos")
    return tramos


_COLUMNA_FRECUENCIA = re.compile(r"frec_(.+)_min")    # frec_L1_L2_min -> "L1_L2"


def cargar_horarios(ruta=None, lineas=None) -> list[Franja]:
    """Una columna `frec_L1_L2_min` da la frecuencia de las líneas L1 y L2 (se admiten más).

    Las franjas deben ser consecutivas (sin huecos ni solapes) y terminar como muy tarde a las 24:00.
    Si se pasa `lineas`, cada franja tiene que dar frecuencia a todas ellas.
    """
    ruta = Path(ruta or config.FICHERO_HORARIOS)
    franjas = []
    for n, f in _leer(ruta, ["hora_inicio", "hora_fin"]):
        try:
            inicio, fin = a_minutos(f["hora_inicio"]), a_minutos(f["hora_fin"])
        except ValueError as e:
            raise ErrorDatos(f"{ruta.name}, línea {n}: {e}") from None
        if fin <= inicio:
            raise ErrorDatos(f"{ruta.name}, línea {n}: la franja termina antes de empezar")
        if fin > config.MINUTOS_DIA:
            raise ErrorDatos(f"{ruta.name}, línea {n}: hora_fin no puede pasar de 24:00")
        frecuencias = {}
        for columna, valor in f.items():
            m = _COLUMNA_FRECUENCIA.fullmatch(columna)
            if m and valor:
                frec = _numero(valor, ruta, n, columna)
                if frec <= 0:
                    raise ErrorDatos(f"{ruta.name}, línea {n}: la frecuencia de {columna} debe ser positiva")
                for linea in m.group(1).split("_"):
                    frecuencias[linea] = frec
        if not frecuencias:
            raise ErrorDatos(f"{ruta.name}, línea {n}: no hay columnas de frecuencia (frec_L1_L2_min, ...)")
        faltan = sorted(set(lineas or ()) - set(frecuencias))
        if faltan:
            raise ErrorDatos(f"{ruta.name}, línea {n}: la franja no da frecuencia a {', '.join(faltan)}")
        franjas.append(Franja(inicio, fin, frecuencias))
    if not franjas:
        raise ErrorDatos(f"{ruta.name}: no contiene franjas horarias")
    franjas.sort(key=lambda fr: fr.inicio)
    # Un hueco dejaría al metro sin frecuencia a mitad del día y horarios.py no sabría qué trenes salen.
    for a, b in zip(franjas, franjas[1:]):
        if b.inicio < a.fin:
            raise ErrorDatos(f"{ruta.name}: se solapan las franjas {a.inicio}-{a.fin} y {b.inicio}-{b.fin} (min)")
        if b.inicio > a.fin:
            raise ErrorDatos(f"{ruta.name}: hay un hueco sin servicio entre las franjas {a.inicio}-{a.fin} "
                             f"y {b.inicio}-{b.fin} (min)")
    return franjas
