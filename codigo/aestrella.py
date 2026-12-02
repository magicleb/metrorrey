from __future__ import annotations

from dataclasses import dataclass, field
from itertools import count
from typing import Callable, Iterable, NamedTuple, Optional

from . import config, costes, heuristica
from .modelos import Paso, hhmm

EPS = 1e-9


class Entrada(NamedTuple):
    """Un nodo tal como aparece en la lista abierta."""
    id: str
    g: float
    h: float
    f: float
    padre: Optional[str] = None          # direccionador


class Generado(NamedTuple):
    """Un sucesor que ha entrado (o vuelto a entrar) en Abierta al desarrollar un nodo."""
    entrada: Entrada
    accion: str                          # "nuevo" | "mejora" | "reabre"


class Descartado(NamedTuple):
    """Un sucesor que NO entra en Abierta: ya había un camino igual de bueno o mejor hasta él."""
    id: str
    g_nuevo: float                       # g' = g(n) + c(n, m) por el camino que se estudia
    g_previo: float                      # g que ya tenía en Abierta o en Cerrada
    motivo: str                          # "antecesor" (está en el camino hasta n) | "no se redirige"


@dataclass
class Iteracion:
    """Una fila de la traza."""
    n: int
    abierta: list[Entrada]               # Abierta antes de extraer, ordenada por f (el 1.º es el extraído)
    extraido: Entrada
    generados: list[Generado]
    cerrada: list[str]                   # Cerrada al terminar la iteración, en orden de cierre
    meta: bool = False                   # True si el nodo extraído es meta (A* termina aquí)
    descartados: list[Descartado] = field(default_factory=list)   # sucesores que no entran en Abierta


@dataclass
class PasoRuta:
    """Un nodo de la ruta solución con lo acumulado hasta él."""
    nodo: str
    paso: Paso                           # paso que llega a este nodo (EMBARQUE en el primero)
    g: float                             # coste acumulado
    minutos: float                       # minutos reales desde la hora de salida


@dataclass
class Resultado:
    exito: bool
    mensaje: str = ""                    # si no hay éxito: qué ha pasado
    camino: list[PasoRuta] = field(default_factory=list)
    coste: float = 0.0                   # g de la meta: lo que minimiza A*
    minutos: float = 0.0                 # tiempo real del viaje (sin penalizaciones)
    traza: list[Iteracion] = field(default_factory=list)
    expandidos: list[str] = field(default_factory=list)    # nodos extraídos de Abierta, en orden
    generados: int = 0                   # nodos distintos que han llegado a Abierta
    descripcion_h: str = ""              # texto que describe la heurística usada
    hora_salida: float = 0.0             # minutos desde las 00:00

    @property
    def ruta(self) -> list[str]:
        return [p.nodo for p in self.camino]

    @property
    def n_transbordos(self) -> int:
        return sum(1 for p in self.camino if p.paso.tipo.startswith("TRANSBORDO"))


class _Nodo:
    __slots__ = ("id", "g", "h", "minutos", "padre", "paso", "orden")

    def __init__(self, id, g, h, minutos, padre, paso, orden):
        self.id, self.g, self.h, self.minutos = id, g, h, minutos
        self.padre, self.paso, self.orden = padre, paso, orden

    @property
    def f(self) -> float:
        return self.g + self.h


def _clave(n: _Nodo):
    # Orden de Abierta: menor f; si empatan, menor h (más cerca de la meta); si siguen, el más antiguo.
    return (n.f, n.h, n.orden)


def _entrada(n: _Nodo) -> Entrada:
    return Entrada(n.id, n.g, n.h, n.f, n.padre.id if n.padre else None)


def _reconstruir(meta: _Nodo) -> list[PasoRuta]:
    camino, n = [], meta
    while n is not None:                 # siguiendo los direccionadores hasta el origen
        camino.append(PasoRuta(n.id, n.paso, n.g, n.minutos))
        n = n.padre
    camino.reverse()
    return camino


def aestrella(
    inicios: Iterable[tuple[str, Paso]],
    es_meta: Callable[[str], bool],
    sucesores: Callable[[str, float], Iterable[tuple[str, Paso]]],
    funcion_h: Callable[[str], float],
    *,
    con_traza: bool = True,
    limite_iteraciones: int = 100_000,
) -> Resultado:
    """A* con listas abierta y cerrada. No sabe nada del metro: todo le llega por parámetro.

    inicios:    pares (id, Paso) de los nodos de salida; Paso.coste es su g inicial.
    es_meta:    es_meta(id) -> bool.
    sucesores:  sucesores(id, minutos_acumulados) -> pares (id_vecino, Paso). Los minutos
                acumulados permiten que el coste dependa de la hora de llegada al nodo.
    funcion_h:  funcion_h(id) -> estimación del coste que falta (debe ser admisible).
    con_traza:  si es False no se guarda la traza (más rápido).
    """
    abierta: dict[str, _Nodo] = {}
    cerrada: dict[str, _Nodo] = {}
    orden_cierre: list[str] = []
    expandidos: list[str] = []
    traza: list[Iteracion] = []
    orden = count()
    h_cache: dict[str, float] = {}

    def h(id_nodo: str) -> float:
        if id_nodo not in h_cache:
            h_cache[id_nodo] = float(funcion_h(id_nodo))
        return h_cache[id_nodo]

    # 1. Abierta = nodos de salida (una estación de transbordo tiene uno por línea); Cerrada = vacía.
    for id_nodo, paso in inicios:
        previo = abierta.get(id_nodo)
        if previo is None or paso.coste < previo.g - EPS:
            abierta[id_nodo] = _Nodo(id_nodo, paso.coste, h(id_nodo), paso.minutos, None, paso, next(orden))
    generados = len(abierta)
    if not abierta:
        return Resultado(False, "No hay ningún nodo de salida válido.")

    iteracion = 0
    while abierta:                       # 2. Abierta vacía -> fracaso (return del final)
        iteracion += 1
        if iteracion > limite_iteraciones:
            return Resultado(False, f"Se superó el límite de {limite_iteraciones} iteraciones.",
                             traza=traza, expandidos=expandidos, generados=generados)

        # Abierta es pequeña: se ordena entera en cada vuelta (así sirve también para la traza).
        # Si la red llegara a ser grande, sustituir por un heap (heapq).
        if con_traza:
            ordenada = sorted(abierta.values(), key=_clave)
            actual = ordenada[0]
            antes = [_entrada(n) for n in ordenada]
        else:
            actual = min(abierta.values(), key=_clave)

        # 3. Extraer el de menor f y pasarlo a Cerrada.
        del abierta[actual.id]
        cerrada[actual.id] = actual
        orden_cierre.append(actual.id)
        expandidos.append(actual.id)

        # 4. Test de meta al extraer, no al generar: con h admisible, el camino extraído es óptimo.
        if es_meta(actual.id):
            if con_traza:
                traza.append(Iteracion(iteracion, antes, _entrada(actual), [], list(orden_cierre), True))
            return Resultado(True, camino=_reconstruir(actual), coste=actual.g, minutos=actual.minutos,
                             traza=traza, expandidos=expandidos, generados=generados)

        # 5. Desarrollar el nodo. Los minutos acumulados dan la hora de llegada, de la que depende la espera.
        nuevos: list[Generado] = []
        descartados: list[Descartado] = []
        antecesores: Optional[set[str]] = None
        for id_vecino, paso in sucesores(actual.id, actual.minutos):
            g_nuevo = actual.g + paso.coste
            en_abierta = abierta.get(id_vecino)
            en_cerrada = cerrada.get(id_vecino)
            if en_abierta is None and en_cerrada is None:
                accion = "nuevo"
                generados += 1
            elif en_abierta is not None and g_nuevo < en_abierta.g - EPS:
                accion = "mejora"            # se redirige el direccionador
            elif en_cerrada is not None and g_nuevo < en_cerrada.g - EPS:
                accion = "reabre"            # vuelve de cerrada a abierta
                # Con la heurística de heuristica.py (consistente) no ocurre; queda por si se cambia h.
                del cerrada[id_vecino]
                orden_cierre.remove(id_vecino)
            else:                        # ya había un camino igual o mejor
                if con_traza:
                    if antecesores is None:
                        antecesores, p = set(), actual.padre
                        while p is not None:
                            antecesores.add(p.id)
                            p = p.padre
                    previo = en_abierta if en_abierta is not None else en_cerrada
                    motivo = "antecesor" if id_vecino in antecesores else "no se redirige"
                    descartados.append(Descartado(id_vecino, g_nuevo, previo.g, motivo))
                continue
            # Se sustituye la entrada anterior: cada nodo tiene una sola etiqueta (g, padre) en Abierta.
            nodo = _Nodo(id_vecino, g_nuevo, h(id_vecino), actual.minutos + paso.minutos,
                         actual, paso, next(orden))
            abierta[id_vecino] = nodo
            nuevos.append(Generado(_entrada(nodo), accion))

        if con_traza:
            traza.append(Iteracion(iteracion, antes, _entrada(actual), nuevos, list(orden_cierre),
                                   descartados=descartados))

    return Resultado(False, "A* agotó la lista abierta sin llegar a la meta.",
                     traza=traza, expandidos=expandidos, generados=generados)


def buscar_ruta(
    grafo,
    origen: str,
    destino: str,
    hora_salida: float,
    opciones: Optional[dict] = None,
    *,
    con_heuristica: bool = True,
    con_traza: bool = True,
) -> Resultado:
    """Ruta óptima entre dos estaciones (por nombre) saliendo a `hora_salida` (min desde 00:00).

    Una estación de transbordo tiene un nodo por línea: A* sale de todos los nodos del origen
    y termina en cuanto extrae cualquiera de los nodos del destino.
    `con_heuristica=False` usa h = 0 (equivale a coste uniforme) para comparar cuántos nodos
    ahorra la heurística.
    """
    opciones = {**config.opciones_por_defecto(), **(opciones or {})}     # las que falten, por defecto
    nodos_origen = grafo.nodos_de(origen)
    nodos_destino = set(grafo.nodos_de(destino))
    if not nodos_origen:
        raise ValueError(f"Estación de origen desconocida: {origen!r}")
    if not nodos_destino:
        raise ValueError(f"Estación de destino desconocida: {destino!r}")

    if opciones.get("movilidad_reducida"):
        # Con movilidad reducida solo se entra y se sale por nodos accesibles
        for nombre, nodos in ((origen, nodos_origen), (destino, nodos_destino)):
            if not any(grafo.estaciones[i].accesible for i in nodos):
                return Resultado(False, f"{nombre} no es accesible según los datos: con «Movilidad reducida» "
                                        f"no se puede entrar ni salir por esa estación.", hora_salida=hora_salida)
        nodos_destino = {i for i in nodos_destino if grafo.estaciones[i].accesible}

    if origen == destino:
        paso = Paso(0.0, 0.0, "EMBARQUE", "Ya estás en el destino")
        return Resultado(True, camino=[PasoRuta(nodos_origen[0], paso, 0.0, 0.0)],
                         hora_salida=hora_salida, descripcion_h="no hace falta buscar")

    if con_heuristica:
        h = heuristica.crear_heuristica(grafo, nodos_destino, opciones)
    else:
        def h(id_nodo: str) -> float:
            return 0.0
        h.descripcion = "h(n) = 0 (sin heurística)"

    inicios = []
    for id_nodo in nodos_origen:
        paso = costes.coste_inicial(grafo.estaciones[id_nodo], hora_salida, opciones)
        if paso is not None:
            inicios.append((id_nodo, paso))
    if not inicios:
        return Resultado(False, f"No hay servicio en {origen} a las {hhmm(hora_salida)}.",
                         hora_salida=hora_salida)

    def sucesores(id_nodo: str, minutos: float):
        reloj = hora_salida + minutos      # hora a la que se llega al nodo
        desde = grafo.estaciones[id_nodo]
        for tramo in grafo.vecinos(id_nodo):
            paso = costes.coste_tramo(tramo, desde, grafo.estaciones[tramo.destino], reloj, opciones)
            if paso is not None:
                yield tramo.destino, paso

    # Meta: cualquier nodo de la estación de destino (con movilidad reducida, solo los accesibles).
    res = aestrella(inicios, nodos_destino.__contains__, sucesores, h, con_traza=con_traza)
    res.hora_salida = hora_salida
    res.descripcion_h = getattr(h, "descripcion", "")
    if not res.exito:
        res.mensaje = (f"No se ha encontrado ruta de {origen} a {destino} saliendo a las "
                       f"{hhmm(hora_salida)}. Si es muy tarde, el servicio puede terminar antes de llegar.")
    return res


@dataclass
class Etapa:
    """Un tramo del itinerario para mostrar al usuario."""
    tipo: str                            # "espera" | "tren" | "transbordo"
    linea: str                           # línea del tren (en "transbordo": línea a la que se pasa)
    desde: str                           # nombre de estación
    hasta: str
    estaciones: list[str] = field(default_factory=list)    # "tren": nombres, de la subida a la bajada
    inicio: float = 0.0                  # minutos desde la salida en que empieza
    fin: float = 0.0                     # y en que termina
    coste: float = 0.0
    nota: str = ""
    linea_origen: str = ""               # "transbordo": línea de la que se viene

    @property
    def minutos(self) -> float:
        return self.fin - self.inicio

    @property
    def paradas(self) -> int:
        return max(len(self.estaciones) - 1, 0)


def construir_itinerario(res: Resultado, grafo) -> list[Etapa]:
    """Agrupa la ruta nodo a nodo en etapas: espera inicial, tramos de tren y transbordos."""
    if not res.exito or len(res.camino) < 2:
        return []
    est = grafo.estaciones
    raiz = res.camino[0]
    e0 = est[raiz.nodo]
    etapas: list[Etapa] = []
    if raiz.minutos > EPS:
        etapas.append(Etapa("espera", e0.linea, e0.nombre, e0.nombre, inicio=0.0, fin=raiz.minutos,
                            coste=raiz.g, nota=raiz.paso.nota))
    tren = Etapa("tren", e0.linea, e0.nombre, e0.nombre, [e0.nombre], inicio=raiz.minutos, fin=raiz.minutos)
    for ant, nodo in zip(res.camino, res.camino[1:]):
        a, b = est[ant.nodo], est[nodo.nodo]
        if nodo.paso.tipo.startswith("TRANSBORDO"):
            etapas.append(tren)
            etapas.append(Etapa("transbordo", b.linea, a.nombre, b.nombre, inicio=ant.minutos,
                                fin=nodo.minutos, coste=nodo.paso.coste, nota=nodo.paso.nota,
                                linea_origen=a.linea))
            tren = Etapa("tren", b.linea, b.nombre, b.nombre, [b.nombre], inicio=nodo.minutos, fin=nodo.minutos)
        else:
            if len(tren.estaciones) == 1:
                # Primer tramo de vía de esta etapa: separar la espera al tren (va incluida en el paso)
                via = next((t.minutos for t in grafo.vecinos(ant.nodo) if t.destino == nodo.nodo), 0.0)
                espera = nodo.paso.minutos - via
                if espera > EPS:
                    if etapas and etapas[-1].tipo == "transbordo":
                        # Tras un transbordo, la espera al nuevo tren se muestra dentro del transbordo
                        tb = etapas[-1]
                        tb.fin += espera
                        tb.coste += espera
                        tb.nota = f"{tb.nota} y {nodo.paso.nota}" if tb.nota else nodo.paso.nota
                    else:
                        etapas.append(Etapa("espera", a.linea, a.nombre, a.nombre, inicio=ant.minutos,
                                            fin=ant.minutos + espera, coste=espera, nota=nodo.paso.nota))
                    tren.inicio = tren.fin = ant.minutos + espera
                    tren.coste -= espera
            tren.hasta = b.nombre
            tren.estaciones.append(b.nombre)
            tren.fin = nodo.minutos
            tren.coste += nodo.paso.coste
    etapas.append(tren)
    return etapas
