from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping

from .config import MINUTOS_DIA


@dataclass(frozen=True)
class Estacion:
    """Una fila de estaciones.csv. Cada pareja (estación, línea) es un nodo del grafo."""
    id: str                  # id_nodo, p. ej. "L1_CENTRAL"
    nombre: str              # las estaciones de transbordo repiten nombre en varias líneas
    linea: str               # "L1", "L2", "L3"
    lat: float
    lon: float
    min_ida: float = 0.0     # minutos desde la terminal de salida en sentido ida (0 en esa terminal)
    min_vuelta: float = 0.0  # ídem en sentido vuelta; horarios.py los usa como desfase de paso del tren
    accesible: bool = True


@dataclass(frozen=True)
class Tramo:
    """Una fila de tramos.csv (o su inverso, que construye el grafo)."""
    origen: str              # id de nodo
    destino: str             # id de nodo
    tipo: str                # "VIA", "TRANSBORDO_TREN", "TRANSBORDO_PIE"
    minutos: float           # minutos de vía (VIA) o de pasillo (TRANSBORDO), sin esperas

    @property
    def es_transbordo(self) -> bool:
        return self.tipo.startswith("TRANSBORDO")

    def invertido(self) -> "Tramo":
        return Tramo(self.destino, self.origen, self.tipo, self.minutos)


@dataclass(frozen=True)
class Franja:
    """Una fila de horarios.csv. Los instantes son minutos desde las 00:00."""
    inicio: int
    fin: int
    frecuencias: Mapping[str, float] = field(default_factory=dict)   # línea -> min entre trenes


@dataclass(frozen=True)
class Paso:
    """Lo que cuesta dar un paso en el grafo (recorrer un tramo o subir al primer tren).

    coste:   lo que se suma a g(n).
    minutos: tiempo real transcurrido; es lo que hace avanzar el reloj.
    tipo:    "VIA", "TRANSBORDO" o "EMBARQUE" (subida al tren en la estación de salida).
    nota:    texto para el itinerario (p. ej. «espera de 4 min en L1»).
    """
    coste: float
    minutos: float
    tipo: str = "VIA"
    nota: str = ""


def fmt_num(x: float) -> str:
    """Número con coma decimal y sin ceros sobrantes: 41.0 -> '41', 2.5 -> '2,5'."""
    s = f"{x:.1f}"              # una cifra decimal basta: los transbordos son de medio minuto
    if s.endswith(".0"):
        s = s[:-2]
    return s.replace(".", ",")


def hhmm(minutos: float) -> str:
    """Minutos desde las 00:00 -> 'HH:MM' (da la vuelta a las 24 h)."""
    m = int(round(minutos)) % MINUTOS_DIA
    return f"{m // 60:02d}:{m % 60:02d}"
