from __future__ import annotations

from . import datos
from .datos import ErrorDatos
from .modelos import Estacion, Tramo

EPS = 1e-9


class Grafo:
    """Nodos = pares (estación, línea), con id como "L2_CUAUHTEMOC". Al construirlo se validan los datos."""

    def __init__(self, estaciones: list[Estacion], tramos: list[Tramo]):
        self.estaciones: dict[str, Estacion] = {}
        for e in estaciones:
            if e.id in self.estaciones:
                raise ErrorDatos(f"Nodo repetido: {e.id}")
            self.estaciones[e.id] = e

        self._tramos = list(tramos)
        self._vecinos: dict[str, list[Tramo]] = {i: [] for i in self.estaciones}
        dirigidos = set()
        for t in self._tramos:
            for extremo in (t.origen, t.destino):
                if extremo not in self.estaciones:
                    raise ErrorDatos(f"tramos.csv: el nodo «{extremo}» no existe en estaciones.csv")
            if t.origen == t.destino:
                raise ErrorDatos(f"tramos.csv: el tramo {t.origen} -> {t.destino} une un nodo consigo mismo")
            if (t.origen, t.destino) in dirigidos:
                raise ErrorDatos(f"tramos.csv: tramo repetido {t.origen} -> {t.destino}")
            self._comprobar_tramo(t)
            dirigidos.add((t.origen, t.destino))
            self._vecinos[t.origen].append(t)
        # El CSV lista cada tramo en un solo sentido: se añade el inverso si no está escrito.
        for t in self._tramos:
            if (t.destino, t.origen) not in dirigidos:
                dirigidos.add((t.destino, t.origen))
                self._vecinos[t.destino].append(t.invertido())

        self._nodos_por_nombre: dict[str, list[str]] = {}
        for e in self.estaciones.values():
            self._nodos_por_nombre.setdefault(e.nombre, []).append(e.id)
        # Un nombre repetido en la misma línea suele ser una errata que juntaría dos estaciones.
        for nombre, ids in self._nodos_por_nombre.items():
            lineas = [self.estaciones[i].linea for i in ids]
            if len(set(lineas)) != len(lineas):
                raise ErrorDatos(f"estaciones.csv: «{nombre}» aparece dos veces en la misma línea ({', '.join(ids)})")
        self._comprobar_conexa()

    def _comprobar_tramo(self, t: Tramo) -> None:
        """Estructura de cada tramo y coherencia de min_ida/min_vuelta con su tiempo. Si no cuadran,
        horarios.py calcularía mal a qué hora pasa el tren por cada estación."""
        a, b = self.estaciones[t.origen], self.estaciones[t.destino]
        if t.es_transbordo:
            if a.nombre != b.nombre or a.linea == b.linea:
                raise ErrorDatos(f"tramos.csv: el transbordo {t.origen} -> {t.destino} debe unir la misma estación "
                                 f"en dos líneas distintas")
            return
        if a.linea != b.linea:
            raise ErrorDatos(f"tramos.csv: el tramo de vía {t.origen} -> {t.destino} une dos líneas distintas")
        # El tren que pasa por `a` llega a `b` t.minutos después, en el sentido que sea:
        # min_ida cambia en t.minutos en un sentido y min_vuelta en t.minutos en el contrario.
        d_ida, d_vuelta = b.min_ida - a.min_ida, b.min_vuelta - a.min_vuelta
        if abs(abs(d_ida) - t.minutos) > EPS or abs(abs(d_vuelta) - t.minutos) > EPS or d_ida * d_vuelta > EPS:
            raise ErrorDatos(
                f"estaciones.csv: min_ida/min_vuelta de {t.origen} y {t.destino} no cuadran con el tramo de "
                f"{t.minutos:g} min (diferencias {d_ida:g} y {d_vuelta:g}; deben ser ±{t.minutos:g} y de signo contrario)")

    def _comprobar_conexa(self) -> None:
        """Desde cualquier nodo se tiene que poder llegar a todos los demás."""
        inicio = next(iter(self.estaciones))
        vistos, pila = {inicio}, [inicio]
        while pila:
            for t in self._vecinos[pila.pop()]:
                if t.destino not in vistos:
                    vistos.add(t.destino)
                    pila.append(t.destino)
        aislados = sorted(set(self.estaciones) - vistos)
        if aislados:
            raise ErrorDatos(f"La red no es conexa: no se llega a {', '.join(aislados[:5])}"
                             f"{' ...' if len(aislados) > 5 else ''}")

    def vecinos(self, id_nodo: str) -> list[Tramo]:
        """Tramos que salen del nodo, en los dos sentidos."""
        return self._vecinos[id_nodo]

    def nodos_de(self, nombre: str) -> list[str]:
        """Ids de una estación física: dos si es de transbordo."""
        return list(self._nodos_por_nombre.get(nombre, []))

    def nombres(self) -> list[str]:
        return list(self._nodos_por_nombre)

    def lineas_de(self, nombre: str) -> list[str]:
        return [self.estaciones[i].linea for i in self._nodos_por_nombre.get(nombre, [])]

    def tramos(self) -> list[Tramo]:
        """Tramos tal como están en el CSV, sin los inversos (la interfaz dibuja cada uno una vez)."""
        return list(self._tramos)


def cargar_grafo(ruta_estaciones=None, ruta_tramos=None, ruta_horarios=None) -> Grafo:
    """Construye el Grafo y comprueba también horarios.csv, para que un error de datos salga al arrancar."""
    grafo = Grafo(datos.cargar_estaciones(ruta_estaciones), datos.cargar_tramos(ruta_tramos))
    datos.cargar_horarios(ruta_horarios, lineas={e.linea for e in grafo.estaciones.values()})
    return grafo
