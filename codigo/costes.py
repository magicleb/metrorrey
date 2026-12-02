from __future__ import annotations

from typing import Optional

from . import horarios
from .modelos import Estacion, Paso, Tramo, fmt_num

FACTOR_MOVILIDAD_REDUCIDA = 1.5   # suposición: andar por el pasillo es 1,5 veces más lento


def coste_inicial(estacion: Estacion, minuto: float, opciones: Optional[dict]) -> Optional[Paso]:
    """Entrar en la estación de origen: coste 0, o None si está cerrada o no es accesible."""
    if (opciones or {}).get("movilidad_reducida") and not estacion.accesible:
        return None
    # La espera no se cuenta aquí sino en el primer tramo de vía, porque depende del sentido del tren.
    return Paso(0.0, 0.0, "EMBARQUE") if horarios.metro_abierto(minuto) else None


def coste_tramo(tramo: Tramo, origen: Estacion, destino: Estacion, minuto: float,
                opciones: Optional[dict]) -> Optional[Paso]:
    """Coste de recorrer `tramo` llegando a `origen` en `minuto`, o None si no se puede."""
    if tramo.es_transbordo:
        movilidad = bool((opciones or {}).get("movilidad_reducida"))
        if movilidad and not (origen.accesible and destino.accesible):
            return None                               # sin accesibilidad no se puede cambiar de línea
        minutos = float(tramo.minutos)
        if tramo.tipo == "TRANSBORDO_PIE" and movilidad:
            minutos *= FACTOR_MOVILIDAD_REDUCIDA      # 1,5
        nota = f"{fmt_num(minutos)} min andando" if tramo.tipo == "TRANSBORDO_PIE" else "cambio de tren en el mismo andén"
        # La espera al tren de la nueva línea se suma en el tramo de vía siguiente.
        return Paso(minutos, minutos, tramo.tipo, nota)

    # Tramo de vía. Si ya vamos en el tren, el reloj coincide con su paso por la estación y la espera es 0.
    espera = horarios.minutos_de_espera(origen, destino, minuto)
    if espera is None:
        return None                                   # ya no quedan trenes
    nota = f"espera de {fmt_num(espera)} min en {origen.linea}" if espera > 0 else ""
    return Paso(espera + tramo.minutos, espera + tramo.minutos, tramo.tipo, nota)
