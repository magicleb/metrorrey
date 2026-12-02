from __future__ import annotations

from bisect import bisect_left
from functools import lru_cache
from typing import NamedTuple, Optional

from . import config, datos
from .modelos import Estacion, Franja

# Todas las horas son minutos desde las 00:00 (5:00 -> 300). Con los datos actuales: acceso 04:45,
# primer tren 05:00, último tren 23:45 y cierre 00:21 (23:45 + 36 min hasta la otra terminal de la L1).
DIA = config.MINUTOS_DIA


class _Calendario(NamedTuple):
    franjas: list[Franja]
    acceso: float                        # abren las estaciones (apertura - ACCESO_ANTES_DEL_PRIMER_TREN)
    apertura: float                      # sale el primer tren: inicio de la primera franja
    fin: float                           # fin de la última franja: ningún tren sale a esa hora o después
    desfase_por_linea: dict[str, float]  # mayor min_ida/min_vuelta de cada línea


@lru_cache(maxsize=1)
def _calendario() -> _Calendario:
    estaciones = datos.cargar_estaciones()
    franjas = datos.cargar_horarios(lineas={e.linea for e in estaciones})
    desfases: dict[str, float] = {}
    for e in estaciones:                 # lo que tarda el tren de cada línea de una terminal a la otra
        desfases[e.linea] = max(desfases.get(e.linea, 0.0), e.min_ida, e.min_vuelta)
    apertura = franjas[0].inicio
    return _Calendario(franjas, apertura - config.ACCESO_ANTES_DEL_PRIMER_TREN, apertura, franjas[-1].fin,
                       desfases)


@lru_cache(maxsize=1)
def _cierre() -> float:
    """Hora a la que el último tren de la red llega a su terminal (máximo de las tres líneas)."""
    return max(_salidas(linea)[-1] + desfase for linea, desfase in _calendario().desfase_por_linea.items())


def _franjas() -> list[Franja]:
    return _calendario().franjas


def normalizar(minuto: float) -> float:
    """Minutos del día; los de después de medianoche hasta el cierre se suman a las 24 h.
    Con cierre 1461: 1450 -> 1450, 10 -> 1450, 1740 -> 300."""
    m = minuto % DIA
    # Hasta el cierre, las 00:10 son las 24:10 del mismo día de servicio (los trenes de las 23:45 siguen).
    return m + DIA if m <= _cierre() - DIA else m


def metro_abierto(minuto: float) -> bool:
    """Estaciones abiertas: del acceso al cierre (hoy, de 04:45 a 00:21).
    Entre las 04:45 y las 05:00 se puede entrar y esperar al primer tren."""
    return _calendario().acceso <= normalizar(minuto) <= _cierre()


def frecuencia(linea: str, minuto: float) -> Optional[float]:
    """Minutos entre salidas de trenes de `linea` desde las terminales a esa hora, o None si a esa hora no
    sale ninguno (antes del primer tren o después del último, aunque aún circulen trenes)."""
    m = minuto % DIA
    for franja in _franjas():
        if franja.inicio <= m < franja.fin:
            return franja.frecuencias.get(linea)
    return None


@lru_cache(maxsize=None)
def _salidas(linea: str) -> list[float]:
    """Horas de salida de la terminal: 5:00, 5:10 ... y la última que cabe en la frecuencia (hoy, 23:45).
    No se fuerza ningún tren al final de la última franja (23:55)."""
    cal = _calendario()
    base, k, frec = cal.apertura, 0, frecuencia(linea, cal.apertura)
    salidas = []
    # base + k · frec en vez de sumar la frecuencia una a una: con frecuencias decimales (5,4 min)
    # no se acumula error de redondeo.
    while (salida := base + k * frec) < cal.fin:
        actual = frecuencia(linea, salida)
        if actual != frec:                     # empieza otra franja: la nueva frecuencia cuenta desde aquí
            base, k, frec = salida, 0, actual
        salidas.append(salida)
        k += 1
    return salidas


def minutos_de_espera(origen: Estacion, destino: Estacion, minuto: float) -> Optional[float]:
    """Minutos hasta que pase por `origen` el próximo tren hacia `destino` (0 si ya vamos en él),
    o None si ya no quedan trenes."""
    if not metro_abierto(minuto):
        return None
    minuto = normalizar(minuto)
    # Sentido del tren: si min_ida aumenta va de ida, si baja va de vuelta. El desfase es lo que tarda
    # el tren desde su terminal de salida hasta `origen`.
    desfase = origen.min_ida if destino.min_ida > origen.min_ida else origen.min_vuelta
    salidas = _salidas(origen.linea)
    i = bisect_left(salidas, minuto - desfase - 1e-9)     # primer tren que pasa a esa hora o después
    if i == len(salidas):
        return None                                       # ya no quedan trenes
    return max(0.0, salidas[i] + desfase - minuto)
