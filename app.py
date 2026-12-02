from __future__ import annotations

import html
import inspect
import json
import math
import unicodedata
from datetime import datetime
from urllib.parse import quote, unquote

import folium
import streamlit as st

# De codigo/ la interfaz solo usa cargar_grafo(), buscar_ruta(), construir_itinerario() y config.OPCIONES
# (más horarios.py para los próximos trenes de Favoritas): el algoritmo no depende de Streamlit.
from codigo import config, horarios
from codigo.aestrella import buscar_ruta, construir_itinerario
from codigo.datos import ErrorDatos
from codigo.grafo import cargar_grafo
from codigo.modelos import fmt_num, hhmm

st.set_page_config(page_title="Metrorrey: ruta óptima", page_icon="🚇", layout="wide")

# Colores muestreados del plano oficial: azul y rojo del logo, y las tres líneas.
AZUL = "#043C74"
ROJO = "#E40C24"
TINTA = "#14243D"
GRIS = "#5B6B82"
COLOR_LINEA = {"L1": "#FCAC2C", "L2": "#64B45C", "L3": "#EC4C14"}
# Contraste (WCAG): en el mapa el amarillo de la L1 se oscurece para llegar a 3:1 sobre el fondo gris
# claro (#C17D00: 3,03:1 frente a 1,69:1), y la insignia de la L3 se oscurece para que el texto blanco
# llegue a 4,5:1 (#C93A0C: 5,13:1 frente a 4,16:1).
COLOR_LINEA_MAPA = {**COLOR_LINEA, "L1": "#C17D00"}
COLOR_INSIGNIA = {**COLOR_LINEA, "L3": "#C93A0C"}
NOMBRE_LINEA = {"L1": "Línea 1", "L2": "Línea 2", "L3": "Línea 3"}

ESTILOS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Barlow:wght@400;500;600;700&family=Barlow+Semi+Condensed:wght@500;600;700&display=swap');
.stApp { font-family: 'Barlow', system-ui, sans-serif; }
h1, h2, h3 { font-family: 'Barlow Semi Condensed', 'Barlow', sans-serif; color: #043C74; letter-spacing: 0; }
.etapa { display: grid; grid-template-columns: 8px 1fr; column-gap: 14px; }
.etapa .barra { border-radius: 4px; }
.etapa .titulo { font-weight: 600; font-size: 1.05rem; color: #14243D; line-height: 1.35; }
.etapa .detalle { color: #5B6B82; font-size: .92rem; margin-bottom: 4px; }
.etapa details { margin-bottom: 10px; }
.etapa summary { cursor: pointer; color: #043C74; font-size: .92rem; }
.etapa ul { margin: 4px 0 0 0; padding-left: 18px; color: #33415C; font-size: .92rem; }
.insignia { display: inline-block; min-width: 2.1em; text-align: center; padding: 0 .55em;
            margin-right: .55em; border-radius: 999px; font-weight: 700; font-size: .85rem; }
.transbordo { margin: 8px 0 8px 3px; padding: 2px 0 2px 17px; border-left: 2px dashed #8EA0BA;
              color: #33415C; font-size: .95rem; }
.transbordo .detalle { color: #5B6B82; font-size: .9rem; }
.espera { margin: 0 0 10px 22px; color: #5B6B82; font-size: .92rem; }
/* Sin el menú de Streamlit (Rerun, Clear cache, Deploy...). */
[data-testid="stToolbar"], [data-testid="stMainMenu"], [data-testid="stAppDeployButton"] { display: none !important; }
.ficha { background: #F2F5FA; border-radius: 14px; padding: 14px 18px; margin-bottom: 12px; }
.ficha .nombre { font: 700 1.35rem 'Barlow Semi Condensed', 'Barlow', sans-serif; color: #043C74; }
.ficha .sub { color: #5B6B82; font-size: .92rem; margin-top: 4px; }
.sentido { border: 1px solid #DCE3EE; border-radius: 14px; padding: 12px 16px; margin-bottom: 10px; }
.sentido .cab { font-weight: 600; color: #14243D; }
.sentido .tiempos { display: flex; gap: 34px; margin-top: 8px; }
.sentido .min { font: 700 1.45rem 'Barlow Semi Condensed', 'Barlow', sans-serif; color: #14243D; }
.sentido .hora { color: #5B6B82; font-size: .85rem; }
.sentido .aviso { color: #5B6B82; font-size: .95rem; margin-top: 6px; }
section[data-testid="stSidebar"] { width: 340px !important; min-width: 340px !important; }
</style>
"""


def color_linea(linea: str) -> str:
    return COLOR_LINEA.get(linea, GRIS)


def color_mapa(linea: str) -> str:
    return COLOR_LINEA_MAPA.get(linea, GRIS)


def color_insignia(linea: str) -> str:
    return COLOR_INSIGNIA.get(linea, GRIS)


def nombre_linea(linea: str) -> str:
    return NOMBRE_LINEA.get(linea, linea)


def _luminancia(hexa: str) -> float:
    """Luminancia relativa WCAG 2.x de un color #RRGGBB."""
    def canal(c: int) -> float:
        c /= 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (canal(int(hexa[i:i + 2], 16)) for i in (1, 3, 5))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def color_texto(fondo: str) -> str:
    """Tinta oscura o blanco, el que más contraste dé sobre `fondo` (criterio WCAG)."""
    lf = _luminancia(fondo)

    def contraste(otro: float) -> float:
        return (max(lf, otro) + 0.05) / (min(lf, otro) + 0.05)

    return TINTA if contraste(_luminancia(TINTA)) >= contraste(1.0) else "#FFFFFF"


def clave_orden(texto: str) -> str:
    """Para ordenar sin que los acentos descoloquen: «Anáhuac» va con la A."""
    return "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(c) != "Mn")


# Streamlit relanza el script en cada clic: con la caché, los CSV se leen una sola vez.
@st.cache_resource(show_spinner=False)
def cargar_red():
    return cargar_grafo()


def _pin(letra: str, color: str) -> folium.DivIcon:
    return folium.DivIcon(
        html=(f'<div style="width:30px;height:30px;border-radius:50%;background:{color};color:#fff;'
              f'border:3px solid #fff;box-shadow:0 1px 4px rgba(0,0,0,.45);display:flex;'
              f'align-items:center;justify-content:center;font:700 14px Barlow,Arial,sans-serif">{letra}</div>'),
        icon_size=(30, 30), icon_anchor=(15, 15))


def _icono_transbordo() -> folium.DivIcon:
    return folium.DivIcon(
        html=(f'<div style="width:26px;height:26px;border-radius:50%;background:#fff;color:{AZUL};'
              f'border:3px solid {AZUL};display:flex;align-items:center;justify-content:center;'
              f'font:700 13px Barlow,Arial,sans-serif">&#8644;</div>'),
        icon_size=(26, 26), icon_anchor=(13, 13))


def _popup_estacion(nombre: str, nodos) -> folium.Popup:
    lineas = ", ".join(nombre_linea(n.linea) for n in nodos)
    if all(n.accesible for n in nodos):
        acceso = "Accesible"
    elif not any(n.accesible for n in nodos):
        acceso = "No accesible"
    else:
        acceso = "Accesible solo en parte"
    return folium.Popup(f"<b>{html.escape(nombre)}</b><br>{html.escape(lineas)}<br>{acceso}", max_width=240)


def construir_mapa(grafo, res=None) -> folium.Map:
    """Red completa en gris-color y, si hay ruta, la ruta resaltada encima."""
    est = grafo.estaciones
    hay_ruta = res is not None and res.exito and len(res.camino) > 1
    lats = [e.lat for e in est.values()]
    lons = [e.lon for e in est.values()]
    # Mapa base de OpenStreetMap. Se pasa a grises
    # con una regla CSS para que destaquen los colores de las líneas.
    mapa = folium.Map(location=[sum(lats) / len(lats), sum(lons) / len(lons)], zoom_start=12,
                      tiles=None, control_scale=True)
    folium.TileLayer("OpenStreetMap", name="Calles", className="base-suave").add_to(mapa)
    mapa.get_root().header.add_child(folium.Element(
        "<style>.base-suave { filter: grayscale(1) contrast(.9) brightness(1.06); }</style>"))

    # 1) Toda la red; se atenúa cuando hay una ruta que destacar.
    for t in grafo.tramos():
        if t.es_transbordo:
            continue
        a, b = est[t.origen], est[t.destino]
        folium.PolyLine([[a.lat, a.lon], [b.lat, b.lon]], color=color_mapa(a.linea),
                        weight=4 if hay_ruta else 6, opacity=0.5 if hay_ruta else 0.9,
                        tooltip=f"{nombre_linea(a.linea)}: {a.nombre} a {b.nombre}").add_to(mapa)

    # 2) La ruta: primero todos los contornos blancos, luego los colores (sin cortes en las uniones).
    en_ruta: set[str] = set()
    if hay_ruta:
        en_ruta = {p.nodo for p in res.camino}
        segmentos = [(est[ant.nodo], est[cur.nodo]) for ant, cur in zip(res.camino, res.camino[1:])
                     if not cur.paso.tipo.startswith("TRANSBORDO")]
        for a, b in segmentos:
            folium.PolyLine([[a.lat, a.lon], [b.lat, b.lon]], color="#FFFFFF", weight=12, opacity=1).add_to(mapa)
        for a, b in segmentos:
            folium.PolyLine([[a.lat, a.lon], [b.lat, b.lon]], color=color_mapa(a.linea), weight=7, opacity=1,
                            tooltip=f"{nombre_linea(a.linea)}: {a.nombre} a {b.nombre}").add_to(mapa)

    # 3) Estaciones (una marca por estación física; las de transbordo, más grandes).
    por_nombre: dict[str, list] = {}
    for e in est.values():
        por_nombre.setdefault(e.nombre, []).append(e)
    nombres_ruta = {est[i].nombre for i in en_ruta}
    for nombre, nodos in por_nombre.items():
        e0 = nodos[0]
        transbordo = len(nodos) > 1
        atenuada = hay_ruta and nombre not in nombres_ruta
        folium.CircleMarker(
            [e0.lat, e0.lon], radius=8 if transbordo else 5,
            color=AZUL if transbordo else color_mapa(e0.linea), weight=3,
            opacity=0.45 if atenuada else 1,
            fill=True, fill_color="#FFFFFF", fill_opacity=0.6 if atenuada else 1,
            tooltip=nombre, popup=_popup_estacion(nombre, nodos),
        ).add_to(mapa)

    # 4) Transbordos y extremos de la ruta.
    if hay_ruta:
        for ant, cur in zip(res.camino, res.camino[1:]):
            if cur.paso.tipo.startswith("TRANSBORDO"):
                a, b = est[ant.nodo], est[cur.nodo]
                folium.Marker([b.lat, b.lon], icon=_icono_transbordo(),
                              tooltip=f"Transbordo en {b.nombre}: {nombre_linea(a.linea)} a {nombre_linea(b.linea)}"
                              ).add_to(mapa)
        ini, fin = est[res.camino[0].nodo], est[res.camino[-1].nodo]
        folium.Marker([ini.lat, ini.lon], icon=_pin("A", AZUL), tooltip=f"Origen: {ini.nombre}").add_to(mapa)
        folium.Marker([fin.lat, fin.lon], icon=_pin("B", ROJO), tooltip=f"Destino: {fin.nombre}").add_to(mapa)

    puntos = [(est[i].lat, est[i].lon) for i in en_ruta] if hay_ruta else list(zip(lats, lons))
    mapa.fit_bounds([[min(p[0] for p in puntos), min(p[1] for p in puntos)],
                     [max(p[0] for p in puntos), max(p[1] for p in puntos)]], padding=(30, 30))
    return mapa


def mostrar_mapa(mapa: folium.Map, alto: int = 480) -> None:
    try:
        from streamlit_folium import st_folium
    except ImportError:
        st.error("Falta la librería streamlit-folium. Instálala con: pip install -r requisitos.txt")
        return
    # El nombre del parámetro de ancho cambia entre versiones de streamlit-folium: se prueba de más nuevo a más viejo.
    for extra in ({"use_container_width": True}, {"width": "100%"}, {}):
        try:
            st_folium(mapa, height=alto, returned_objects=[], **extra)
            return
        except TypeError:
            continue
    st.error("No se ha podido dibujar el mapa: revisa la versión de streamlit-folium.")


def html_itinerario(etapas, res) -> str:
    """Itinerario por etapas."""
    salida = res.hora_salida
    partes = []
    for e in etapas:
        t0, t1 = hhmm(salida + e.inicio), hhmm(salida + e.fin)
        if e.tipo == "espera":
            partes.append(f'<div class="espera">Espera del tren en {html.escape(e.desde)}: '
                          f'{fmt_num(e.minutos)} min</div>')
        elif e.tipo == "tren":
            c, ci = color_linea(e.linea), color_insignia(e.linea)
            parada = "parada" if e.paradas == 1 else "paradas"
            lista = "".join(f"<li>{html.escape(n)}</li>" for n in e.estaciones)
            partes.append(
                f'<div class="etapa"><div class="barra" style="background:{c}"></div><div>'
                f'<div class="titulo"><span class="insignia" style="background:{ci};color:{color_texto(ci)}">'
                f'{html.escape(e.linea)}</span>{html.escape(e.desde)} a {html.escape(e.hasta)}</div>'
                f'<div class="detalle">{e.paradas} {parada}, {fmt_num(e.minutos)} min. De {t0} a {t1}</div>'
                f'<details><summary>Ver estaciones</summary><ul>{lista}</ul></details>'
                f'</div></div>')
        else:
            nota = f'<div class="detalle">{html.escape(e.nota)}</div>' if e.nota else ""
            partes.append(
                f'<div class="transbordo">Transbordo en {html.escape(e.desde)} a la '
                f'{html.escape(nombre_linea(e.linea))} ({fmt_num(e.minutos)} min){nota}</div>')
    return "".join(partes)


def panel_opciones() -> dict:
    """Un control por cada entrada de config.OPCIONES; devuelve {clave: valor}."""
    valores = {}
    for op in getattr(config, "OPCIONES", []):
        clave, tipo = op["clave"], op.get("tipo", "checkbox")
        etiqueta, ayuda, k = op.get("etiqueta", clave), op.get("ayuda"), f"opcion_{clave}"
        if tipo == "slider":
            valores[clave] = st.slider(etiqueta, min_value=float(op["min"]), max_value=float(op["max"]),
                                       value=float(op["defecto"]), step=float(op.get("paso", 1.0)),
                                       key=k, help=ayuda)
        elif tipo == "select":
            lista = list(op["opciones"])
            indice = lista.index(op["defecto"]) if op.get("defecto") in lista else 0
            valores[clave] = st.selectbox(etiqueta, lista, index=indice, key=k, help=ayuda)
        else:
            valores[clave] = st.checkbox(etiqueta, value=bool(op.get("defecto", False)), key=k, help=ayuda)
    return valores


def aviso_accesibilidad(grafo, nombre) -> None:
    """Debajo del selector: avisa si la estación no figura como accesible en los datos."""
    if nombre and not all(grafo.estaciones[i].accesible for i in grafo.nodos_de(nombre)):
        st.caption(f"⚠ {nombre} no figura como accesible: con «Movilidad reducida» no se puede usar.")


def usar_hora_actual() -> None:
    """Vacía 'Hora de salida': la ruta se calcula con la hora actual de Monterrey."""
    st.session_state["hora"] = None


def intercambiar() -> None:
    s = st.session_state
    s["origen"], s["destino"] = s.get("destino"), s.get("origen")


# Favoritas: no hay base de datos: las favoritas viven en st.session_state mientras dura la sesión y se
# copian en una cookie del navegador de cada usuario, que se lee al volver a abrir la app.
COOKIE_FAV = "metrorrey_favoritas"
ZONA_HORARIA = "America/Monterrey"


def cargar_favoritas(nombres: list[str]) -> None:
    """Primera vez en la sesión: lee la cookie. Las estaciones que ya no existan se descartan."""
    if "favoritas" in st.session_state:
        return
    favoritas = []
    try:
        crudo = st.context.cookies.get(COOKIE_FAV)
        if crudo:
            favoritas = [n for n in json.loads(unquote(crudo)) if n in nombres]
    except Exception:                          # cookie ausente, antigua o manipulada: se empieza de cero
        favoritas = []
    st.session_state["favoritas"] = favoritas


def guardar_favoritas() -> None:
    """Escribe la cookie desde el navegador (1 año). Solo se llama cuando la lista cambia."""
    valor = quote(json.dumps(st.session_state["favoritas"], ensure_ascii=False))
    script = (f"<script>window.parent.document.cookie = '{COOKIE_FAV}={valor}; max-age=31536000; "
              f"path=/; SameSite=Lax';</script>")
    if "unsafe_allow_javascript" in inspect.signature(st.html).parameters:   # Streamlit reciente
        st.html(script, unsafe_allow_javascript=True)
    else:                                                                     # versiones anteriores
        import streamlit.components.v1 as components
        components.html(script, height=0)


def alternar_favorita(nombre: str) -> None:
    fav = st.session_state["favoritas"]
    if nombre in fav:
        fav.remove(nombre)
    else:
        fav.append(nombre)
    st.session_state["favoritas_cambiadas"] = True


def abrir_estacion(nombre: str) -> None:
    st.session_state["estacion_abierta"] = nombre


def abrir_buscada() -> None:
    """Abre la estación elegida en el buscador y lo deja vacío para la siguiente búsqueda."""
    if st.session_state.get("buscar_estacion"):
        abrir_estacion(st.session_state["buscar_estacion"])
    st.session_state["buscar_estacion"] = None


def minuto_actual() -> float:
    """Hora de Monterrey en minutos desde las 00:00 (o la hora del equipo si falta la zona horaria)."""
    try:
        from zoneinfo import ZoneInfo
        ahora = datetime.now(ZoneInfo(ZONA_HORARIA))
    except Exception:
        ahora = datetime.now()
    return ahora.hour * 60 + ahora.minute + ahora.second / 60


def proximos_trenes(grafo, nombre: str, ahora: float, cuantos: int = 3) -> list[dict]:
    """Por cada línea y sentido que pasan por la estación, los próximos trenes (minutos que faltan)."""
    sentidos = []
    for id_nodo in grafo.nodos_de(nombre):
        e = grafo.estaciones[id_nodo]
        linea = [x for x in grafo.estaciones.values() if x.linea == e.linea]
        for terminal in (max(linea, key=lambda x: x.min_ida), min(linea, key=lambda x: x.min_ida)):
            if terminal.nombre == e.nombre:    # en la cabecera solo hay un sentido
                continue
            # Se reutiliza minutos_de_espera: mismo horario simulado que usa A* para las rutas.
            faltan, t = [], ahora
            while len(faltan) < cuantos:
                espera = horarios.minutos_de_espera(e, terminal, t)
                if espera is None:
                    break
                faltan.append(t + espera - ahora)
                t += espera + 0.5              # justo después de ese tren, para buscar el siguiente
            primero = None
            if not faltan:                     # cerrado: hora del primer tren de la mañana
                espera = horarios.minutos_de_espera(e, terminal, 300)
                primero = None if espera is None else 300 + espera
            sentidos.append({"linea": e.linea, "hacia": terminal.nombre, "faltan": faltan, "primero": primero})
    return sentidos


def html_proximos(sentidos: list[dict], ahora: float) -> str:
    partes = []
    for s in sentidos:
        c = color_insignia(s["linea"])
        cab = (f'<div class="cab"><span class="insignia" style="background:{c};color:{color_texto(c)}">'
               f'{html.escape(s["linea"])}</span>Hacia {html.escape(s["hacia"])}</div>')
        if s["faltan"]:
            celdas = "".join(
                f'<div><div class="min">{"Llegando" if m < 1 else f"{math.floor(m)} min"}</div>'
                f'<div class="hora">{hhmm(ahora + m)}</div></div>' for m in s["faltan"])
            cuerpo = f'<div class="tiempos">{celdas}</div>'
        elif s["primero"] is not None:
            cuerpo = f'<div class="aviso">Sin servicio ahora. Primer tren a las {hhmm(s["primero"])}.</div>'
        else:
            cuerpo = '<div class="aviso">Sin servicio ahora.</div>'
        partes.append(f'<div class="sentido">{cab}{cuerpo}</div>')
    return "".join(partes)


def ficha_estacion(grafo, nombre: str) -> None:
    nodos = [grafo.estaciones[i] for i in grafo.nodos_de(nombre)]
    insignias = "".join(
        f'<span class="insignia" style="background:{color_insignia(n.linea)};color:{color_texto(color_insignia(n.linea))}">'
        f'{html.escape(n.linea)}</span>' for n in nodos)
    if all(n.accesible for n in nodos):
        acceso = "Accesible"
    elif not any(n.accesible for n in nodos):
        acceso = "No accesible"
    else:
        acceso = "Accesible solo en parte"
    st.markdown(f'<div class="ficha"><div class="nombre">{html.escape(nombre)}</div>'
                f'<div class="sub">{insignias}{acceso}</div></div>', unsafe_allow_html=True)

    es_fav = nombre in st.session_state["favoritas"]
    c1, c2 = st.columns(2)
    c1.button("♥ Quitar de favoritas" if es_fav else "♡ Añadir a favoritas", key=f"corazon_{nombre}",
              on_click=alternar_favorita, args=(nombre,), use_container_width=True)
    c2.button("↻ Actualizar", key=f"actualizar_{nombre}", use_container_width=True)

    @st.fragment(run_every=30)                 # los minutos se recalculan solos cada 30 s
    def tiempos():
        ahora = minuto_actual()
        st.markdown("#### Estimación de los próximos trenes")
        st.markdown(html_proximos(proximos_trenes(grafo, nombre, ahora), ahora), unsafe_allow_html=True)
    tiempos()


def pantalla_favoritas(grafo, nombres: list[str], etiquetas: dict) -> None:
    col_lista, col_ficha = st.columns([2, 3], gap="large")
    with col_lista:
        st.markdown("### ♥ Favoritas")
        favoritas = st.session_state["favoritas"]
        if not favoritas:
            st.caption("Aún no tienes favoritas. Busca una estación y pulsa el corazón para guardarla aquí.")
        for n in favoritas:
            st.button(etiquetas.get(n, n), key=f"fav_{n}", on_click=abrir_estacion, args=(n,),
                      use_container_width=True,
                      type="primary" if st.session_state.get("estacion_abierta") == n else "secondary")
        st.divider()
        st.selectbox("Buscar estación", nombres, index=None, key="buscar_estacion", format_func=etiquetas.get,
                     placeholder="Escribe o elige una estación",
                     on_change=abrir_buscada)
    with col_ficha:
        abierta = st.session_state.get("estacion_abierta")
        if abierta not in nombres:
            abierta = favoritas[0] if favoritas else None
        if abierta is None:
            st.caption("Elige una estación para ver cuánto falta para los próximos trenes.")
        else:
            ficha_estacion(grafo, abierta)


def main() -> None:
    st.markdown(ESTILOS, unsafe_allow_html=True)
    try:
        grafo = cargar_red()
    except Exception as e:                     # datos mal formados: se explica en pantalla
        st.error(f"No se han podido cargar los datos de la red. {e}")
        st.stop()

    nombres = sorted(grafo.nombres(), key=clave_orden)
    etiquetas = {n: f"{n} ({', '.join(grafo.lineas_de(n))})" for n in nombres}
    # Origen y destino empiezan sin elegir; solo se limpia un valor guardado que ya no exista en los datos.
    for clave in ("origen", "destino"):
        guardado = st.session_state.get(clave)
        if guardado is not None and guardado not in nombres:
            st.session_state[clave] = None
    if "hora" not in st.session_state:
        st.session_state["hora"] = None          # vacío = salir ahora (hora de Monterrey)
    cargar_favoritas(nombres)
    if st.session_state.pop("favoritas_cambiadas", False):
        guardar_favoritas()

    with st.sidebar:
        st.markdown("### Metrorrey")
        st.caption("Ruta óptima entre estaciones")
        st.selectbox("Origen", nombres, index=None, key="origen", format_func=etiquetas.get,
                     placeholder="Elige una estación")
        aviso_accesibilidad(grafo, st.session_state.get("origen"))
        st.button("Intercambiar origen y destino", on_click=intercambiar)
        st.selectbox("Destino", nombres, index=None, key="destino", format_func=etiquetas.get,
                     placeholder="Elige una estación")
        aviso_accesibilidad(grafo, st.session_state.get("destino"))
        # Sin hora elegida se usa la hora actual de Monterrey: los horarios
        # del metro son de allí. st.time_input por defecto tomaría la hora local del equipo.
        st.time_input("Hora de salida", key="hora", step=60,
                      help="Déjala vacía para salir ahora (hora actual de Monterrey).")
        if st.session_state.get("hora") is None:
            st.caption(f"Saliendo ahora: {hhmm(int(minuto_actual()))} en Monterrey.")
        else:
            st.button("Usar la hora actual", on_click=usar_hora_actual)
        opciones = panel_opciones()            # vacío si config.OPCIONES no define ninguna

    origen, destino = st.session_state.get("origen"), st.session_state.get("destino")
    hora = st.session_state.get("hora")
    ahora = hora is None
    # int(): la ruta y el texto «Saliendo ahora» usan el mismo minuto.
    salida = int(minuto_actual()) if ahora else hora.hour * 60 + hora.minute

    res = None
    if origen and destino and origen != destino:
        try:
            res = buscar_ruta(grafo, origen, destino, salida, opciones)
        except ErrorDatos as e:                # datos mal formados (p. ej. horarios.csv): mensaje claro
            st.error(f"Hay un error en los datos de la red. {e}")
            st.stop()
        except Exception as e:                 # un fallo del código, no de los datos
            st.error("No se ha podido calcular la ruta: hay un error en el código.")
            st.exception(e)
            st.stop()

    # Vista activa guardada en session_state
    if st.session_state.get("vista") is None:     # sin elegir o deseleccionada: se mantiene la última
        st.session_state["vista"] = st.session_state.get("vista_ultima", "Ruta")
    vista = st.segmented_control("Vista", ["Ruta", "Favoritas"], key="vista", label_visibility="collapsed")
    vista = vista or st.session_state.get("vista_ultima", "Ruta")
    st.session_state["vista_ultima"] = vista

    if vista == "Ruta":
        if res is None and origen and destino:
            st.markdown("## Elige dos estaciones distintas")
            st.write("El origen y el destino son la misma estación.")
        elif res is None:
            st.markdown("## Elige origen y destino")
            st.write("Selecciónalos en la barra lateral y la ruta aparecerá en el mapa.")
        elif not res.exito:
            st.markdown("## No hay ruta")
            st.warning(res.mensaje)
        else:
            st.markdown(f"## {fmt_num(res.minutos)} min hasta {destino}")
            transbordos = ("Sin transbordos." if res.n_transbordos == 0 else
                           "1 transbordo." if res.n_transbordos == 1 else f"{res.n_transbordos} transbordos.")
            cuando = f"ahora ({hhmm(salida)} en Monterrey)" if ahora else f"a las {hhmm(salida)}"
            st.write(f"Sales de {origen} {cuando} y llegas a las {hhmm(salida + res.minutos)}. {transbordos}")

        col_mapa, col_info = st.columns([3, 2], gap="large")
        with col_mapa:
            mostrar_mapa(construir_mapa(grafo, res))
        with col_info:
            if res is not None and res.exito:
                st.markdown(html_itinerario(construir_itinerario(res, grafo), res), unsafe_allow_html=True)
            else:
                st.caption("Aquí aparecerá el itinerario paso a paso cuando haya una ruta.")

    else:
        pantalla_favoritas(grafo, nombres, etiquetas)


main()
