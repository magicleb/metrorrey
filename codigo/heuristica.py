from __future__ import annotations

import heapq
import math
from typing import Callable, Iterable, Optional

from .costes import FACTOR_MOVILIDAD_REDUCIDA

def crear_heuristica(grafo, ids_meta: Iterable[str], opciones: Optional[dict] = None) -> Callable[[str], float]:
    """Devuelve h(id_nodo) en minutos: minutos de vía y transbordo hasta la meta más cercana, sin esperas."""
    movilidad = bool((opciones or {}).get("movilidad_reducida"))
    # Aristas invertidas: Dijkstra desde las metas da a la vez la distancia de todos los nodos a la meta.
    entrantes: dict[str, list[tuple[str, float]]] = {i: [] for i in grafo.estaciones}
    for origen in grafo.estaciones:
        for t in grafo.vecinos(origen):
            minutos = t.minutos * (FACTOR_MOVILIDAD_REDUCIDA if movilidad and t.tipo == "TRANSBORDO_PIE" else 1)
            entrantes[t.destino].append((origen, minutos))
    dist = {i: math.inf for i in grafo.estaciones}
    cola: list[tuple[float, str]] = []
    for m in ids_meta:
        dist[m] = 0.0
        heapq.heappush(cola, (0.0, m))
    while cola:                                  # Dijkstra desde las metas
        d, n = heapq.heappop(cola)
        if d > dist[n]:
            continue                              # entrada antigua de la cola: ya se encontró algo mejor
        for anterior, minutos in entrantes[n]:
            if d + minutos < dist[anterior]:
                dist[anterior] = d + minutos
                heapq.heappush(cola, (dist[anterior], anterior))

    def h(id_nodo: str) -> float:
        return dist[id_nodo]

    h.descripcion = ("h(n) = minutos mínimos de vía y transbordo hasta la meta, sin esperas "
                     "(Dijkstra inverso sobre el problema relajado)")
    return h

