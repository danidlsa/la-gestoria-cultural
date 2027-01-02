"""Genera la web estática a partir de los JSON de datos/.

Todo lo que se puede calcular de antemano (textos, rangos de precio, conteos) se calcula acá, en
Python. El JavaScript del navegador solo filtra, dibuja el calendario y el mapa.
"""

import html
import json
import logging
import re
import shutil
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import unquote

from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup

from cartelera import especiales
from cartelera.caminatas import caminatas
from cartelera.donde_pasa import cargar as donde_pasa
from cartelera.donde_pasa import donde as donde_del_evento
from cartelera.donde_pasa import reglas_aire_libre
from cartelera.geo import VARIOS_BARRIOS, sin_tildes
from cartelera.scrapers import ferias_navidenas, programas_especiales
from cartelera.scrapers.base import MONTEVIDEO
from cartelera.scrapers.propuestos import configuracion as configuracion_agrega

log = logging.getLogger(__name__)
DIR_DATOS = Path("datos")
SALIDA = Path("sitio_generado")
AQUI = Path(__file__).parent
# El texto de la pestaña "¿Qué es La Gestoría?". Se edita en Markdown.
QUE_ES = Path("docs/que-es-la-gestoria.md")

NOMBRE_SITIO = "La Gestoría Cultural"
# La dirección pública del sitio: para la vista previa al compartir, el sitemap y la dirección oficial (canonical).
URL_SITIO = "https://lagestoriacultural.uy/"
DIAS = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]
MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
CATEGORIAS = {
    "musica": "Música", "teatro": "Teatro", "danza": "Danza", "humor": "Humor", "cine": "Cine",
    "exposicion": "Exposiciones", "infantil": "Infantil", "fiesta": "Fiestas", "festival": "Festivales",
    "carnaval": "Carnaval", "tour": "Recorridos y tours", "charla": "Charlas", "taller": "Talleres y cursos",
    "feria": "Ferias", "otros": "Otros",
}
# Subrubros que se ofrecen al elegir un rubro, aunque todavía no haya eventos (llegan con nuevas fuentes).
SUBCATEGORIAS = {
    "teatro": {"comedia_nacional": "Comedia Nacional"},
    "danza": {"ballet_sodre": "Ballet Nacional del Sodre"},
    "humor": {"stand_up": "Stand up"},
    "cine": {"cinemateca": "Cinemateca"},
    # Géneros gruesos: el rock, el pop y lo que no se pudo clasificar van juntos en el botón de "otros".
    "musica": {"clasica": "Clásica y lírica", "tropical": "Tropical"},
}
# Nombre del botón "Otros" de cada rubro, si no es "Otros".
SUBCATEGORIAS_OTROS = {"musica": "Rock, pop y otros"}
# Rubros cuyos subrubros se adivinan (y pueden fallar): llevan una nota de "experimental".
SUBCATEGORIAS_EXPERIMENTALES = ["musica"]
# Presupuesto según el precio "desde" (en pesos uruguayos).
PRESUPUESTOS = [
    ("gratis", "Gratis", ""),
    ("ganga", "Ganga", "menos de $500"),
    ("accesible", "Accesible", "$500 a $999"),
    ("normal", "Normal", "$1.000 a $1.600"),
    ("carito", "Carito", "más de $1.600"),
]
FUENTES = {
    "tickantel": "Tickantel", "redtickets": "RedTickets", "sodre": "el Sodre", "cinemateca": "Cinemateca",
    "cartelera_mvd": "la Cartelera de Montevideo Portal", "solis": "el Teatro Solís",
    "teatro_de_verano": "el Teatro de Verano", "galpon": "El Galpón", "abitab": "Abitab",
    "portal_im": "el portal de eventos de la Intendencia", "zitarrosa": "la Sala Zitarrosa",
    "ticketmaster_uy": "Ticketmaster", "sala_del_museo": "la Sala del Museo", "gaucho": "Gaucho",
    "piano_piano": "Piano Piano", "ladiaria": "los beneficios de la diaria", "fever": "Fever",
    "museos_im": "los museos de la Intendencia", "mnav": "el Museo Nacional de Artes Visuales",
    "torres_garcia": "el Museo Torres García", "gurvich": "el Museo Gurvich", "mapi": "el MAPI",
    "mec_museos": "el calendario del Ministerio de Educación y Cultura",
    "salacamacua": "la Sala Camacuá", "mientrada": "MiEntrada", "cobraticket": "CobraTicket", "entraste": "Entraste",
    "corchea": "la cartelera de Corchea", "propuestos": "los organizadores que mandan sus eventos",
    "mapas_especiales": "el programa oficial de los eventos especiales", "tikzet": "Tikzet",
    "instagram_bares": "las cuentas de Instagram de bares y salas chicas", "peatonal_tours": "Peatonal Tours",
    "notas_especiales": "el programa oficial de los eventos especiales",
    "programas_especiales": "el programa oficial de los eventos especiales",
    "ferias_navidenas": "las grillas de las ferias navideñas",
}
# Para los botones de compra: dónde se consigue la entrada.
VIAS = {
    "cartelera_mvd": "la Cartelera", "solis": "el Solís", "teatro_de_verano": "el Teatro de Verano", "sodre": "el Sodre",
    "portal_im": "la Intendencia", "zitarrosa": "la Zitarrosa", "sala_del_museo": "la Sala del Museo",
    "antel_arena": "el Antel Arena", "ladiaria": "la diaria",
    "museos_im": "el museo", "mnav": "el MNAV", "torres_garcia": "el Museo Torres García",
    "gurvich": "el Museo Gurvich", "mapi": "el MAPI", "mec_museos": "el MEC",
    "salacamacua": "la Sala Camacuá", "corchea": "Corchea", "passline": "Passline", "entradasfans": "Entradas Fans",
    "instagram": "Instagram", "propuestos": "su web", "mapas_especiales": "la Intendencia", "tikzet": "Tikzet",
    "peatonal_tours": "Peatonal Tours", "notas_especiales": "el Municipio B",
    "programas_especiales": "el programa oficial", "ferias_navidenas": "la feria",
}
# Vías que son la ficha del evento, no una venta: el botón dice "Ver en …" y no "Entradas en …".
SOLO_INFORMACION = {
    "cartelera_mvd", "solis", "teatro_de_verano", "sodre", "galpon", "cinemateca", "portal_im", "zitarrosa",
    "sala_del_museo", "gaucho", "piano_piano", "ladiaria", "museos_im", "mnav", "torres_garcia",
    "gurvich", "mapi", "mec_museos", "salacamacua", "corchea", "instagram", "propuestos", "mapas_especiales",
    "notas_especiales", "ferias_navidenas", "programas_especiales",
}


# Nunca se enlaza a la Cartelera de Montevideo Portal: es otra cartelera, no donde se compra ni la sala.
NUNCA_ENLAZAR = {"cartelera_mvd"}
# Programas de promos genéricos: van después de los que nombran a alguien (la diaria, un banco, un club).
PROMOS_GENERICAS = ("2x1 para todos", "Promo grupal", "Otras promos")
PROMOS_VISIBLES = 2


def entrada_principal(evento: dict) -> dict | None:
    """El único enlace de la tarjeta: una ticketera si hay; si no, la página de la sala o del organizador."""
    entradas = [e for e in evento.get("entradas", []) if e["via"] not in NUNCA_ENLAZAR]
    venta = [e for e in entradas if e["via"] not in SOLO_INFORMACION]
    if venta or entradas:
        return (venta or entradas)[0]
    fuente = next((f for f in evento["fuentes"] if f.get("fuente") not in NUNCA_ENLAZAR), None)
    return {"url": fuente["url"], "via": fuente.get("fuente", "")} if fuente else None


def promos_ordenadas(evento: dict) -> list[dict]:
    """Las promos de una tarjeta, primero las de programas con nombre."""
    return sorted(evento.get("beneficios", []), key=lambda b: b["programa"] in PROMOS_GENERICAS)


def fecha_corta(inicio: str, sin_hora: bool = False) -> str:
    """'2026-10-30T17:30:00-03:00' -> 'vie 30 oct · 17:30'."""
    momento = datetime.fromisoformat(inicio)
    texto = f"{DIAS[momento.weekday()]} {momento.day} {MESES[momento.month - 1]}"
    return texto if sin_hora else f"{texto} · {momento:%H:%M}"


def periodo_muestra(evento: dict) -> str:
    """'Hasta el 28 feb 2027', 'Desde el 28 nov · hasta el 4 abr 2027', 'Inaugura el jue 3 dic · 19:00' o 'En exhibición'
    (sin fecha de cierre)."""
    def fecha(texto: str, con_anio: bool = True) -> str:
        dia = datetime.fromisoformat(texto[:10])
        return f"{dia.day} {MESES[dia.month - 1]}" + (f" {dia.year}" if con_anio else "")
    hoy = datetime.now().date().isoformat()
    inicio = evento["funciones"][0]["inicio"][:10] if evento.get("funciones") else hoy
    hasta = evento.get("hasta")
    # La inauguración, con su hora (las de Instagram): "Inaugura el jue 3 dic · 19:00 · hasta el 20 dic 2026".
    primera = (evento.get("funciones") or [{}])[0]
    if primera and not primera.get("sin_hora", True) and inicio >= hoy:
        return f"Inaugura el {fecha_corta(primera['inicio'])}" + (f" · hasta el {fecha(hasta)}" if hasta else "")
    if inicio > hoy:
        return f"Desde el {fecha(inicio, False)}" + (f" · hasta el {fecha(hasta)}" if hasta else "")
    return f"Hasta el {fecha(hasta)}" if hasta else "En exhibición"


def especiales_para_la_pagina(eventos: list[dict], ciclos: list[dict], lugares: dict[str, dict], hoy) -> list[dict]:
    """Los eventos especiales, cada uno con sus actividades listas para mostrar (fecha, título, sala y enlace)."""
    armados = especiales.armar(eventos, ciclos, hoy)
    for especial in armados:
        especial["actividades"] = [
            {
                "titulo": e["titulo"],
                "url": (entrada_principal(e) or e["fuentes"][0])["url"],
                "lugar": lugares.get(e["lugar_id"], {}).get("nombre", ""),
                # La primera función dentro de las fechas del especial.
                "cuando": next(
                    (fecha_corta(f["inicio"], f.get("sin_hora", False)) for f in e["funciones"] if f["inicio"][:10] >= especial["desde"].isoformat()),
                    fecha_corta(e["funciones"][0]["inicio"], e["funciones"][0].get("sin_hora", False)),
                ),
            }
            for e in especial["eventos"]
        ]
        especial["cantidad_lugares"] = len({e["lugar_id"] for e in especial["eventos"]})
        if especiales.es_temporada(especial) and especial["eventos"]:
            funciones, _, _ = funciones_de_temporada(especial, lugares)
            especial["cantidad_lugares"] = len({lugar for _, _, lugar in funciones})
            especial["cantidad_funciones"] = len(funciones)
            especial["cantidad_obras"] = len({_clave_sala(e["titulo"]) for e in especial["eventos"]})
        if especial.get("horario"):
            # "01:00" -> "1:00"
            desde, hasta = (f"{int(h[:2])}:{h[3:]}" for h in especial["horario"])
            especial["horario_texto"] = f"de {desde} a {hasta}"
    return armados


def _clave_sala(nombre: str | None) -> str:
    return re.sub(r"\s+", " ", sin_tildes(nombre or "").lower()).strip()


def salas_de_temporada(especial: dict, lugares: dict[str, dict]):
    """Para un especial que dura semanas (`vista = "temporada"`, Montevideo de las Artes): en qué sala es cada función.

    Las obras que giran vienen en un lugar "Varios barrios de Montevideo" con la sala en cada función; las de una sala,
    en su lugar. Cada sala se busca entre los lugares conocidos (por nombre o alias) y se completa con lo de
    `[especial.salas]`: barrio, cómo se consiguen las entradas y, si no la conocíamos, dirección y coordenadas.
    Devuelve una función (evento, función) -> id del lugar, los lugares tocados (para el navegador) y las entradas
    por lugar."""
    por_nombre = {}
    for id_, lugar in lugares.items():
        for nombre in [lugar.get("nombre"), *lugar.get("alias", [])]:
            por_nombre.setdefault(_clave_sala(nombre), id_)
    config = {_clave_sala(nombre): datos for nombre, datos in (especial.get("salas") or {}).items()}
    tocados: dict[str, dict] = {}
    entradas: dict[str, str] = {}

    def lugar_de(evento: dict, funcion: dict) -> str:
        propio = lugares.get(evento["lugar_id"], {})
        nombre = funcion.get("sala") or propio.get("nombre") or ""
        if funcion.get("sala"):
            id_ = por_nombre.get(_clave_sala(nombre)) or "sala-" + re.sub(r"[^a-z0-9]+", "-", _clave_sala(nombre)).strip("-")
        else:
            id_ = evento["lugar_id"]
        if id_ not in tocados:
            lugar = {**lugares.get(id_, {"nombre": nombre})}
            extra = config.get(_clave_sala(lugar.get("nombre"))) or config.get(_clave_sala(nombre)) or {}
            for clave in ("barrio", "direccion"):
                if extra.get(clave):
                    lugar[clave] = extra[clave]
            if lugar.get("lat") is None and extra.get("lat") is not None:
                lugar["lat"], lugar["lon"] = extra["lat"], extra["lon"]
            tocados[id_] = lugar
            if extra.get("entradas"):
                entradas[id_] = extra["entradas"]
        return id_

    return lugar_de, tocados, entradas


def funciones_de_temporada(especial: dict, lugares: dict[str, dict]) -> tuple[list[tuple[dict, dict, str]], dict, dict]:
    """Cada función del especial dentro de sus fechas, con el id de su sala, en orden."""
    lugar_de, tocados, entradas = salas_de_temporada(especial, lugares)
    desde, hasta = especial["desde"].isoformat(), especial["hasta"].isoformat()
    funciones = sorted(((e, f, lugar_de(e, f)) for e in especial["eventos"] for f in e["funciones"]
                        if desde <= f["inicio"][:10] <= hasta), key=lambda x: x[1]["inicio"])
    return funciones, tocados, entradas


def publico_de(especial: dict) -> dict[str, str]:
    """La edad de cada obra (`[especial.publico]`: un pedazo del título, sin tildes, y "+15 años"), por id de evento."""
    edades = especial.get("publico") or {}
    resultado = {}
    for e in especial["eventos"]:
        titulo = _clave_sala(e["titulo"])
        # El pedazo más largo primero: "un lugar al que volver" antes que "amor" (si alguno lo contuviera).
        for pedazo in sorted(edades, key=len, reverse=True):
            if _clave_sala(pedazo) in titulo:
                resultado[e["id"]] = edades[pedazo]
                break
    return resultado


def especiales_para_el_navegador(armados: list[dict], lugares: dict[str, dict], calcular_caminatas=caminatas) -> list[dict]:
    """Lo que necesita la pestaña "Especiales": qué eventos son de cada uno y cuánto se camina entre sus lugares."""
    resultado = []
    for a in armados:
        if not a["eventos"]:
            continue
        if especiales.es_temporada(a):
            funciones, _, entradas = funciones_de_temporada(a, lugares)
            resultado.append({
                "id": a["id"], "nombre": a["nombre"], "lugares": a.get("lugares", "salas"), "enlace": a.get("enlace"),
                "vista": "temporada", "grilla": False, "corto": a.get("pestana_corta") or a["nombre"], "filtros": a.get("filtros", True),
                "nombresTipo": a.get("nombres_tipo", {}),
                "desde": a["desde"].isoformat(), "hasta": a["hasta"].isoformat(),
                # Una actividad por función: cada una en su sala (las obras giran por los barrios).
                "actividades": [{"id": e["id"], "inicio": f["inicio"], "lugar": lugar,
                                 # "En 5 lugares: Sala Verdi, …" lo pone el portal: acá cada función ya dice su sala.
                                 "desc": re.sub(r"^En \d+ lugares: [^.]*\.\s*", "", e.get("descripcion_corta") or "")}
                                for e, f, lugar in funciones],
                "entradas": entradas, "publico": publico_de(a),
                **({"mapaPrograma": True} if a.get("mapa_programa") else {}),
            })
            continue
        zonas = zonas_del_programa(a, lugares)
        ubicados = {
            e["lugar_id"]: (lugares[e["lugar_id"]]["lat"], lugares[e["lugar_id"]]["lon"])
            for e in a["eventos"] if lugares.get(e["lugar_id"], {}).get("lat") is not None
        }
        resultado.append({
            "id": a["id"], "nombre": a["nombre"], "lugares": a.get("lugares", "lugares"), "enlace": a.get("enlace"),
            # Sin grilla (`grilla = false` en la config): "Por lugar" es siempre la lista, en la compu y en el celular.
            "grilla": a.get("grilla", True),
            # El barrio de los lugares que no lo tienen cargado (todo Sábados en Ciudad Vieja es en Ciudad Vieja).
            "barrio": a.get("barrio"),
            # `vista = "tipo"`: el programa por tipo de evento en vez de por lugar; `filtros = false`: sin filtros.
            "vista": a.get("vista", "lugares"), "filtros": a.get("filtros", True),
            # Otro nombre para algún tipo, solo en este especial: `{ teatro = "Artes escénicas" }`.
            "nombresTipo": a.get("nombres_tipo", {}),
            # De día (arranca antes de las 17, como Sábados en Ciudad Vieja): "Durante todo el día", no "toda la noche".
            **({"deDia": True} if a.get("horario") and a["horario"][0] < "17:00" else {}),
            "actividades": [{"id": e["id"], "desc": e.get("descripcion_corta") or "",
                             **({"zona": zonas[e["id"]]} if e["id"] in zonas else {})} for e in a["eventos"]],
            # Para "Mi recorrido": metros y minutos a pie entre cada par de lugares, por la calle.
            "caminatas": calcular_caminatas(ubicados) if len(ubicados) > 1 else {},
            # Con un programa a mano (Museos en la Noche): sus zonas en orden y la portada de noche.
            **({"zonas": a["zonas"]} if a.get("zonas") else {}),
            **({"tema": a["tema"]} if a.get("tema") else {}),
            **({"mapaZonas": a["mapa_zonas"]} if a.get("mapa_zonas") else {}),
            # `mapa_programa = true`: el programa arranca en un mapa de los lugares (para quien lo mira mientras recorre).
            **({"mapaPrograma": True} if a.get("mapa_programa") else {}),
        })
    return resultado


def zonas_del_programa(especial: dict, lugares: dict[str, dict]) -> dict[str, str]:
    """Para un especial con programa a mano: la zona de cada actividad (la de su lugar en el archivo; lo que viene de
    otra fuente, la del lugar del programa más cercano)."""
    if not especial.get("programa"):
        return {}
    try:
        programa = programas_especiales.cargar_programa(especial["programa"])
    except (OSError, ValueError) as error:
        log.warning("programa de %s: %s", especial["id"], error)
        return {}
    anio = especial["desde"].year
    propios = {programas_especiales.id_externo(especial, anio, lugar["clave"], *extra): lugar
               for lugar in programa for extra in [(), *((a["clave"],) for a in lugar.get("actividad", []))]}
    zonas = {}
    for e in especial["eventos"]:
        propio = next((propios[f["id_externo"]] for f in e.get("fuentes", [])
                       if f["fuente"] == programas_especiales.NOMBRE and f["id_externo"] in propios), None)
        if propio:
            zonas[e["id"]] = propio["zona"]
            continue
        sala = lugares.get(e["lugar_id"], {})
        if sala.get("lat") is not None:
            cerca = min(programa, key=lambda l: (l["lat"] - sala["lat"]) ** 2 + (l["lon"] - sala["lon"]) ** 2)
            zonas[e["id"]] = cerca["zona"]
    return zonas


# Otro especial (la Noche de los Museos) se adueña de la pestaña de la barra si arranca dentro de estos días; si no,
# la tiene "Ferias navideñas" (un especial con `vista = "ferias"`), que en diciembre está siempre.
DIAS_ESPECIAL_CERCA = 7


def separar_ferias(lista: list[dict]) -> tuple[list[dict], dict | None]:
    """Los especiales de siempre y, aparte, el de las ferias (va en su propia pestaña)."""
    ferias = next((e for e in lista if e.get("vista") == "ferias"), None)
    return [e for e in lista if e is not ferias], ferias


def pestana_de_la_barra(otros: list[dict], ferias: dict | None) -> str | None:
    """Qué especial va en la barra de abajo del celular (en lugar de "Mapa") y primero en el menú: "ferias" si no
    hay otro especial en curso o por empezar; si lo hay, ese ("especiales") y las ferias pasan a "Más"."""
    cerca = [e for e in otros if e.get("en_curso") or 0 <= e.get("dias_para", 99) <= DIAS_ESPECIAL_CERCA]
    if ferias and not cerca:
        return "ferias"
    if otros:
        return "especiales"
    return None


def _cuando_feria(feria: dict) -> str:
    """'Del 1 al 24 de diciembre · de 19 a 24 h', 'Del 25 de noviembre al 5 de enero · de 18 a 24 h'."""
    desde, hasta = feria["desde"], feria["hasta"]
    mes = lambda d: especiales.NOMBRES_MES[d.month - 1]  # noqa: E731
    fechas = f"del {desde.day}" + ("" if desde.month == hasta.month else f" de {mes(desde)}") + f" al {hasta.day} de {mes(hasta)}"
    if desde == hasta:
        fechas = f"el {especiales.NOMBRES_DIA[desde.weekday()]} {desde.day} de {mes(desde)}"
    horario = feria.get("horario") or []
    hora = lambda h: str(int(h[:2])) + (h[2:] if h[3:] != "00" else "")  # noqa: E731
    texto = fechas
    if len(horario) > 1:
        texto += f" · de {hora(horario[0])} a {hora(horario[1])} h"
    elif horario:
        texto += f" · desde las {hora(horario[0])} h"
    if feria.get("dias") and len(feria["dias"]) < 7:
        texto += " · " + ("de lunes a viernes" if feria["dias"] == ferias_navidenas.DIAS_SEMANA[:5] else ", ".join(feria["dias"]))
    return texto[0].upper() + texto[1:]


# Las noches en que muchas ferias cambian el horario (o cierran): si la feria está abierta y no hay un
# [[feria.cambio]] cargado para ese día, la tarjeta lo avisa.
NOCHES_DISTINTAS = {(12, 24): "el 24", (12, 31): "el 31"}


def _avisos_feria(feria: dict) -> list[dict]:
    """Los avisos de horario de la tarjeta, cada uno con los días a los que se refiere (para mostrarlo solo esos días):
    'El 24, de 18 a 21 h', 'El 25 no abre', 'El 31 puede que no abra o que cambie el horario: confirmalo antes de ir'."""
    hora = lambda h: str(int(h[:2])) + (h[2:] if h[3:] != "00" else "")  # noqa: E731
    cambios = {c["fecha"]: c for c in feria.get("cambio", [])}
    sin_fechas = ferias_navidenas.sin_fechas()
    avisos = []
    for fecha, cambio in sorted(cambios.items()):
        if not feria["desde"] <= fecha <= feria["hasta"] or fecha in sin_fechas:
            continue
        dia = f"El {fecha.day}" + ("" if fecha.month == 12 else f" de {especiales.NOMBRES_MES[fecha.month - 1]}")
        if cambio.get("cerrada"):
            avisos.append({"texto": f"{dia} no abre", "fechas": [fecha.isoformat()]})
        elif cambio.get("horario"):
            h = cambio["horario"]
            texto = f"{dia}, de {hora(h[0])} a {hora(h[1])} h" if len(h) > 1 else f"{dia}, desde las {hora(h[0])} h"
            avisos.append({"texto": texto, "fechas": [fecha.isoformat()]})
    sin_dato = []
    dia = feria["desde"]
    while dia <= feria["hasta"]:
        if (dia.month, dia.day) in NOCHES_DISTINTAS and dia not in cambios and dia not in sin_fechas:
            sin_dato.append(dia)
        dia += timedelta(days=1)
    if sin_dato:
        noches = " y ".join(NOCHES_DISTINTAS[(d.month, d.day)] for d in sin_dato)
        avisos.append({"texto": f"{noches[0].upper()}{noches[1:]} puede que no abra o que cambie el horario: confirmalo antes de ir",
                       "fechas": [d.isoformat() for d in sin_dato]})
    return avisos


def ferias_para_el_navegador(especial: dict | None, configuradas: list[dict]) -> dict | None:
    """Lo que necesita la pestaña "Ferias navideñas": cada feria con su evento (abierta tal día) y sus espectáculos.

    Las actividades del especial que no son de ninguna feria de la lista (la Feria Bohemia navideña, un post de una
    nocturna) van aparte, en "otras".
    """
    if not especial or not especial["eventos"]:
        return None
    de_la_fuente = {}
    for e in especial["eventos"]:
        for f in e["fuentes"]:
            if f["fuente"] == ferias_navidenas.NOMBRE and f["id_externo"].startswith("feria-"):
                de_la_fuente[f["id_externo"]] = e
    ferias, usados = [], set()
    for feria in configuradas:
        base = de_la_fuente.get(f"feria-{feria['id']}-{feria['desde'].year}")
        if not base:
            continue
        shows = [e for e in especial["eventos"] if e["lugar_id"] == base["lugar_id"] and e is not base]
        usados |= {base["id"], *(e["id"] for e in shows)}
        ferias.append({
            "id": feria["id"], "nombre": feria["nombre"], "descripcion": feria.get("descripcion") or "",
            "lugar": base["lugar_id"], "base": base["id"], "programa": bool(feria.get("programa")),
            "cuando": _cuando_feria(feria), "instagram": feria.get("instagram"), "pagina": feria.get("pagina"),
            "hay": ferias_navidenas.que_hay(feria), "avisos": _avisos_feria(feria),
            "shows": [e["id"] for e in sorted(shows, key=lambda e: e["funciones"][0]["inicio"])],
        })
    ess = {e["id"] for e in especial["eventos"]
           if any(f["fuente"] == ferias_navidenas.NOMBRE and f["id_externo"].startswith("ess-") for f in e["fuentes"])}
    # Primero las que tienen programa; después, por cuándo arrancan.
    orden = {f["id"]: i for i, f in enumerate(configuradas)}
    ferias.sort(key=lambda f: (not f["programa"], orden[f["id"]]))
    return {
        "id": especial["id"], "nombre": especial["nombre"], "enlace": especial.get("enlace"), "ferias": ferias,
        # Las Ferias de Economía Social y Solidaria de la Intendencia: su propia sección, antes de "otras".
        "ess": [e["id"] for e in especial["eventos"] if e["id"] in ess],
        "hay_ess": [c for c in ferias_navidenas.QUE_HAY if c in ferias_navidenas.hay_ess()],
        "que_hay": ferias_navidenas.QUE_HAY,
        "otras": [e["id"] for e in especial["eventos"] if e["id"] not in usados and e["id"] not in ess],
        # Lo que acompaña al nombre en la grilla ("Presenta LBR"), y la descripción de las otras (en dos líneas, con
        # "Ver más" para leerla entera).
        "descripciones": {e["id"]: e["descripcion_corta"] for e in especial["eventos"]
                          if e.get("descripcion_corta") and e["id"] not in {f["base"] for f in ferias}},
    }


def presupuesto(precio: dict | None) -> str | None:
    if not precio:
        return None
    if precio.get("gratis") or (precio.get("desde") == 0 and not precio.get("hasta")):
        return "gratis"
    desde = precio.get("desde")
    if desde is None:
        return None
    if desde < 500:
        return "ganga"
    if desde < 1000:
        return "accesible"
    if desde <= 1600:
        return "normal"
    return "carito"


def precio_texto(precio: dict | None) -> str | None:
    if not precio:
        return None
    if presupuesto(precio) == "gratis":
        return "Gratis"
    desde, hasta = precio.get("desde"), precio.get("hasta")
    if desde is None:
        return None
    pesos = lambda valor: f"${valor:,.0f}".replace(",", ".")  # noqa: E731
    return f"{pesos(desde)} a {pesos(hasta)}" if hasta and hasta != desde else pesos(desde)


def _leer(nombre: str, clave: str) -> tuple[list[dict], str]:
    ruta = DIR_DATOS / nombre
    if not ruta.exists():
        return [], ""
    contenido = json.loads(ruta.read_text(encoding="utf-8"))
    return contenido[clave], contenido["generado"]


# Para colorear el mapa. Los escenarios grandes (de unas mil personas o más) van por id; el resto, por el
# nombre de la sala o por lo que se hace ahí.
ESCENARIOS_GRANDES = {
    "antel-arena", "estadio-centenario", "velodromo-municipal", "teatro-de-verano", "auditorio-nacional-del-sodre",
    "teatro-solis", "montevideo-music-box", "rural-del-prado", "centro-de-eventos-latu", "palacio-penarol",
}
TIPOS_DE_LUGAR = {
    "grande": "Escenarios grandes", "sala": "Teatros, salas y centros culturales",
    "museo": "Museos y exposiciones", "otro": "Bares, clubes, plazas y otros",
}
_ES_MUSEO = re.compile(r"\b(museo|cabildo|subte|galer[ií]a)", re.I)
_ES_SALA = re.compile(r"teatr|\bsala\b|auditorio|cinemateca|cine\b|espacio|centro cultural|\bciclo", re.I)


def tipo_de_lugar(lugar_id: str, nombre: str, eventos_del_lugar: list[dict]) -> str:
    if lugar_id in ESCENARIOS_GRANDES:
        return "grande"
    categorias = Counter(e["categoria"] for e in eventos_del_lugar)
    de_museo = sum("museo" in e.get("etiquetas", []) for e in eventos_del_lugar)
    escenicas = sum(categorias[c] for c in ("teatro", "danza", "humor", "cine", "infantil"))
    if de_museo * 2 > len(eventos_del_lugar) > 0:
        return "museo"
    # La sala va antes que el museo: la Sala del Museo es de conciertos.
    if _ES_SALA.search(nombre):
        return "sala"
    if _ES_MUSEO.search(nombre):
        return "museo"
    if escenicas * 2 > len(eventos_del_lugar) > 0:
        return "sala"
    return "otro"


def en_cartel(evento: dict) -> bool:
    """Temporadas y muestras: muchas fechas a lo largo de varias semanas.

    En el calendario van aparte ("También en cartel") para que no tapen lo que pasa solo ese día.
    """
    dias = sorted({f["inicio"][:10] for f in evento["funciones"]})
    duracion = (datetime.fromisoformat(dias[-1]) - datetime.fromisoformat(dias[0])).days
    return len(dias) >= 6 and duracion >= 14


def datos_para_el_navegador(eventos: list[dict], lugares: dict[str, dict], ciclos: list[dict]) -> dict:
    """Versión compacta de los eventos para filtrar en el navegador."""
    por_lugar: dict[str, list[dict]] = {}
    for e in eventos:
        por_lugar.setdefault(e["lugar_id"], []).append(e)
    nombre_ciclo = {c["id"]: c["titulo"] for c in ciclos}
    nombres_donde, de_lugar = donde_pasa()
    reglas = reglas_aire_libre()
    return {
        "eventos": [
            {
                "id": e["id"],
                "titulo": e["titulo"],
                "url": (entrada_principal(e) or e["fuentes"][0])["url"],
                "precioTexto": precio_texto(e.get("precio")),
                "categoria": e["categoria"],
                "enCartel": en_cartel(e),
                # Un subrubro sin botón propio (por ejemplo, rock_pop) va con "otros".
                "sub": e.get("subcategoria") if e.get("subcategoria") in SUBCATEGORIAS.get(e["categoria"], {}) else None,
                "etiquetas": e.get("etiquetas", []),
                "ciclo": e.get("ciclo_id"),
                "lugar": e["lugar_id"],
                # "Dónde pasa": el grupo del lugar y, si lo es, "aire_libre" (que también depende del evento).
                "donde": donde_del_evento(e, de_lugar, reglas),
                # Un recorrido que no dice de dónde sale: el lugar es una de sus paradas (en el mapa se avisa).
                "aprox": e.get("ubicacion_aproximada", False),
                "presupuesto": presupuesto(e.get("precio")),
                # Para "Ordenar por precio": 0 si es gratis; None si no se sabe (va al final).
                "precioDesde": 0 if presupuesto(e.get("precio")) == "gratis" else (e.get("precio") or {}).get("desde"),
                "promos": [b["programa"] for b in e.get("beneficios", [])],
                "funciones": [[f["inicio"], f.get("sin_hora", False), f.get("fin")] for f in e["funciones"]],
                # Lo que mira el buscador: también el nombre del ciclo, para encontrar "cine accesible" y similares.
                "texto": " ".join(filter(None, [e["titulo"], lugares.get(e["lugar_id"], {}).get("nombre"), e.get("productor"),
                                                nombre_ciclo.get(e.get("ciclo_id"))])),
            }
            for e in eventos
        ],
        "lugares": {
            id_: {
                "nombre": l["nombre"], "lat": l.get("lat"), "lon": l.get("lon"), "direccion": l.get("direccion"),
                "barrio": l.get("barrio"), "instagram": l.get("instagram"),
                "tipo": tipo_de_lugar(id_, l["nombre"], por_lugar.get(id_, [])),
            }
            for id_, l in lugares.items()
        },
        "ciclos": {c["id"]: c["titulo"] for c in ciclos},
        "tiposDeLugar": TIPOS_DE_LUGAR,
        "dondePasa": nombres_donde,
        "categorias": CATEGORIAS,
        "subcategorias": SUBCATEGORIAS,
        "subcategoriasOtros": SUBCATEGORIAS_OTROS,
        "subcategoriasExperimentales": SUBCATEGORIAS_EXPERIMENTALES,
    }


def _en_linea(texto: str) -> str:
    """Enlaces y negritas de Markdown, con el resto del texto escapado. Solo enlaces web, mail o internos."""
    texto = html.escape(texto, quote=False)
    texto = re.sub(r"\[([^\]]+)\]\(((?:https?://|mailto:)[^)\s]+|[\w./#-][^)\s:]*)\)",
                   lambda m: f'<a href="{html.escape(m.group(2))}">{m.group(1)}</a>', texto)
    return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", texto)


PAGINA_AGREGA = "agrega-tu-evento.html"


def formulario_para_agregar(config: dict) -> str | None:
    """El enlace del formulario de "Agregá tu evento" (Tally o Google Forms), o None si todavía no hay."""
    enlace = (config.get("formulario") or "").strip()
    return enlace if re.match(r"https://(docs\.google\.com/forms/|tally\.so/)", enlace) else None


def servicio_del_formulario(enlace: str | None) -> str | None:
    """Dónde está el formulario, para contarlo en la página y en Privacidad."""
    if not enlace:
        return None
    return "Tally" if "tally.so" in enlace else "Google Forms"


# --- Para buscadores e IAs (ChatGPT, Perplexity, Copilot) -----------------------------------------------------------
# IndexNow: cada corrida le avisa a Bing (y a Yandex, Naver, Seznam) qué páginas cambiaron. La clave es pública: va en
# /indexnow.txt para que comprueben que el aviso viene del dueño del sitio, y el workflow la lee de ahí.
INDEXNOW_CLAVE = "9a42ec6ed84ca189f3f7a1a7608bf339"


def _primera_funcion(evento: dict, desde: str | None = None) -> dict:
    """La primera función del evento a partir de `desde` (una fecha "2026-12-12"); si no hay, la primera."""
    funciones = evento["funciones"]
    return next((f for f in funciones if not desde or f["inicio"][:10] >= desde), funciones[0])


def _dia_largo(fecha: str) -> str:
    """'2026-12-12' -> 'Sábado 12 de diciembre'."""
    dia = datetime.fromisoformat(fecha[:10])
    return f"{especiales.NOMBRES_DIA[dia.weekday()].capitalize()} {dia.day} de {especiales.NOMBRES_MES[dia.month - 1]}"


def evento_schema(evento: dict, lugar: dict, desde: str | None = None) -> dict:
    """Un evento como schema.org/Event, lo que leen Google, Bing y las IAs para entender fecha, lugar y precio."""
    funcion = _primera_funcion(evento, desde)
    inicio = funcion["inicio"][:10] if funcion.get("sin_hora") else funcion["inicio"]
    datos = {
        "@type": "Event", "name": evento["titulo"], "startDate": inicio,
        # Suspendido "hasta nuevo aviso": postergado sin fecha nueva.
        "eventStatus": "https://schema.org/" + ("EventPostponed" if evento.get("suspendido") else "EventScheduled"),
        "eventAttendanceMode": "https://schema.org/OfflineEventAttendanceMode",
    }
    fin = funcion.get("fin") or (evento.get("hasta") if evento.get("muestra") else None)
    if fin:
        datos["endDate"] = fin
    direccion = {"@type": "PostalAddress", "addressLocality": lugar.get("ciudad") or "Montevideo", "addressCountry": "UY"}
    if lugar.get("direccion"):
        direccion["streetAddress"] = lugar["direccion"]
    datos["location"] = {"@type": "Place", "name": lugar.get("nombre") or "Montevideo", "address": direccion}
    if lugar.get("lat") is not None:
        datos["location"]["geo"] = {"@type": "GeoCoordinates", "latitude": lugar["lat"], "longitude": lugar["lon"]}
    if evento.get("descripcion_corta"):
        datos["description"] = evento["descripcion_corta"]
    if (evento.get("imagen_url") or "").startswith("https://"):
        datos["image"] = evento["imagen_url"]
    enlace = entrada_principal(evento)
    if enlace:
        datos["url"] = enlace["url"]
    precio = evento.get("precio") or {}
    if presupuesto(precio) == "gratis":
        datos["isAccessibleForFree"] = True
        datos["offers"] = {"@type": "Offer", "price": 0, "priceCurrency": "UYU", **({"url": enlace["url"]} if enlace else {})}
    elif precio.get("desde") is not None:
        datos["offers"] = {"@type": "Offer", "price": precio["desde"], "priceCurrency": precio.get("moneda") or "UYU",
                           **({"url": enlace["url"]} if enlace else {})}
    return datos


def json_ld(datos: dict) -> Markup:
    """Para <script type="application/ld+json">: un "<" en los datos no puede cerrar el script."""
    return Markup(json.dumps({"@context": "https://schema.org", **datos}, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c"))


def pagina_de_especial(especial: dict, lugares: dict[str, dict], ferias: dict | None = None) -> dict:
    """Lo que lleva la página de un especial (lagestoriacultural.uy/ferias-navidenas.html): el programa entero en HTML,
    para que lo lean los buscadores y las IAs sin correr JavaScript. Las ferias navideñas van feria por feria; los
    demás, día por día."""
    desde = especial["desde"].isoformat()
    por_id = {e["id"]: e for e in especial["eventos"]}

    def fila(evento: dict) -> dict:
        funcion = _primera_funcion(evento, desde)
        lugar = lugares.get(evento["lugar_id"], {})
        enlace = entrada_principal(evento)
        return {
            "titulo": evento["titulo"], "url": enlace["url"] if enlace else None,
            "lugar": lugar.get("nombre", ""), "direccion": lugar.get("direccion"), "barrio": lugar.get("barrio"),
            "hora": None if funcion.get("sin_hora") else funcion["inicio"][11:16],
            "dia": funcion["inicio"][:10], "precio": precio_texto(evento.get("precio")),
            "descripcion": evento.get("descripcion_corta") or "",
        }

    grupos = []
    if ferias:
        for feria in ferias["ferias"]:
            base = por_id.get(feria["base"])
            if not base:
                continue
            lugar = lugares.get(feria["lugar"], {})
            grupos.append({
                "titulo": feria["nombre"],
                "detalle": " · ".join(x for x in (feria["cuando"].capitalize(), lugar.get("nombre"), lugar.get("direccion")) if x),
                "texto": feria.get("descripcion") or base.get("descripcion_corta") or "",
                "pagina": feria.get("pagina"),
                "filas": [fila(por_id[i]) for i in feria["shows"] if i in por_id],
            })
        for titulo, ids in (("Ferias de Economía Social y Solidaria", ferias["ess"]), ("Otras ferias y actividades", ferias["otras"])):
            if ids:
                grupos.append({"titulo": titulo, "filas": sorted((fila(por_id[i]) for i in ids if i in por_id),
                                                                  key=lambda f: (f["dia"], f["hora"] or ""))})
    elif especiales.es_temporada(especial):
        # Función por función, cada una en su sala (las obras giran por los barrios).
        funciones, salas, entradas = funciones_de_temporada(especial, lugares)
        filas = []
        for evento, funcion, sala in funciones:
            lugar = salas.get(sala, {})
            enlace = entrada_principal(evento)
            filas.append({
                "titulo": evento["titulo"], "url": enlace["url"] if enlace else None,
                "lugar": lugar.get("nombre", ""), "direccion": lugar.get("direccion"), "barrio": lugar.get("barrio"),
                "hora": None if funcion.get("sin_hora") else funcion["inicio"][11:16], "dia": funcion["inicio"][:10],
                "precio": precio_texto(evento.get("precio")), "descripcion": entradas.get(sala, ""),
            })
        for dia in dict.fromkeys(f["dia"] for f in filas):
            grupos.append({"titulo": _dia_largo(dia), "por_dia": True, "filas": [f for f in filas if f["dia"] == dia]})
    else:
        filas = sorted((fila(e) for e in especial["eventos"]), key=lambda f: (f["dia"], f["hora"] or "", f["lugar"]))
        for dia in dict.fromkeys(f["dia"] for f in filas):
            grupos.append({"titulo": _dia_largo(dia), "por_dia": True, "filas": [f for f in filas if f["dia"] == dia]})

    return {
        "id": especial["id"], "nombre": especial["nombre"], "ruta": f"{especial['id']}.html", "anio": especial["desde"].year,
        "descripcion": especial.get("descripcion") or "", "fecha_texto": especial.get("fecha_texto") or "",
        "horario_texto": especial.get("horario_texto"), "pagina": especial.get("pagina"),
        "enlace": especial.get("enlace") or ("ferias" if ferias else None),
        "cantidad": especial.get("cantidad_funciones") or len(especial["eventos"]), "cantidad_lugares": especial.get("cantidad_lugares") or len({e["lugar_id"] for e in especial["eventos"]}),
        "grupos": grupos,
        "schema": [evento_schema(e, lugares.get(e["lugar_id"], {}), desde) for e in especial["eventos"]],
    }


def robots_txt(url_sitio: str) -> str:
    """Todo el sitio se puede indexar; el sitemap dice qué páginas hay."""
    return f"User-agent: *\nAllow: /\n\nSitemap: {url_sitio}sitemap.xml\n"


def sitemap_xml(url_sitio: str, actualizado: str, con_agrega: bool = False, especiales: tuple[str, ...] = ()) -> str:
    """Las páginas del sitio, con la fecha de la última actualización de la cartelera. `especiales`: las rutas de las
    páginas de los especiales en curso (cambian con cada corrida, como la portada)."""
    paginas = [("", "daily", "1.0"), *((ruta, "daily", "0.8") for ruta in especiales), ("que-es.html", "monthly", "0.5")]
    if con_agrega:
        paginas.append((PAGINA_AGREGA, "monthly", "0.5"))
    urls = "".join(
        f"  <url><loc>{url_sitio}{ruta}</loc><lastmod>{actualizado}</lastmod><changefreq>{frecuencia}</changefreq>"
        f"<priority>{prioridad}</priority></url>\n"
        for ruta, frecuencia, prioridad in paginas
    )
    return f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{urls}</urlset>\n'


def markdown_simple(texto: str) -> Markup:
    """Lo poco de Markdown que usa el texto de la pestaña: párrafos, listas, títulos, enlaces y negritas.
    Un salto de línea simple se respeta (la firma, por ejemplo).

    Cada título principal ("# ¿Cómo funciona?") abre una sección desplegable, que llega hasta el título
    siguiente o hasta una línea "---" (lo que va después, como la despedida, queda siempre a la vista)."""
    bloques, abierta = [], False

    def cerrar():
        nonlocal abierta
        if abierta:
            bloques.append("</div></details>")
            abierta = False

    for bloque in re.split(r"\n\s*\n", texto.strip()):
        lineas = [l.rstrip() for l in bloque.splitlines()]
        if bloque.strip() == "---":
            cerrar()
        elif all(l.startswith("- ") for l in lineas):
            items = "".join(f"<li>{_en_linea(l[2:])}</li>" for l in lineas)
            bloques.append(f"<ul>{items}</ul>")
        elif titulo := re.match(r"(#{1,3})\s+(.*)", bloque):
            nivel = len(titulo.group(1)) + 1
            if nivel == 2:
                cerrar()
                bloques.append(f'<details class="pregunta" open><summary><h2>{_en_linea(titulo.group(2))}</h2></summary><div>')
                abierta = True
            else:
                bloques.append(f"<h{nivel}>{_en_linea(titulo.group(2))}</h{nivel}>")
        else:
            bloques.append(f"<p>{'<br>'.join(_en_linea(l) for l in lineas)}</p>")
    cerrar()
    return Markup("\n".join(bloques))


def generar() -> Path:
    eventos, generado = _leer("eventos.json", "eventos")
    lugares_lista, _ = _leer("lugares.json", "lugares")
    ciclos, _ = _leer("ciclos.json", "ciclos")
    lugares = {l["id"]: l for l in lugares_lista}

    entorno = Environment(loader=FileSystemLoader(AQUI / "plantillas"), autoescape=select_autoescape(["html", "j2"]))
    entorno.filters["fecha_corta"] = fecha_corta
    # "municipiob.montevideo.gub.uy/llega-la-primera-noche-de-los-cafés…" y no "…caf%C3%A9s…".
    entorno.filters["enlace_legible"] = lambda url: unquote(re.sub(r"^https?://", "", url or ""))
    entorno.filters["precio_texto"] = precio_texto
    entorno.filters["presupuesto"] = presupuesto
    entorno.filters["entrada_principal"] = entrada_principal
    entorno.filters["periodo_muestra"] = periodo_muestra
    entorno.filters["promos_ordenadas"] = promos_ordenadas

    ahora = datetime.now(MONTEVIDEO)
    if especiales.activo():
        especiales.corregir_categorias(eventos, ciclos, ahora.date())
        eventos = especiales.sin_repetir_del_mapa(eventos, ciclos, lugares, ahora.date())
    por_categoria = Counter(e["categoria"] for e in eventos)
    por_lugar = Counter(e["lugar_id"] for e in eventos)
    promos = Counter(b["programa"] for e in eventos for b in e.get("beneficios", []))
    datos = datos_para_el_navegador(eventos, lugares, ciclos)
    # Un especial que ya terminó (la Noche de las Librerías, el sábado a la 1) deja de mostrarse en la primera
    # corrida después: la pestaña desaparece y vuelven "Mapa" y "Festivales". El navegador hace lo mismo antes, solo.
    lista_especiales = [
        e for e in (especiales_para_la_pagina(eventos, ciclos, lugares, ahora.date()) if especiales.activo() else [])
        if not (fin := especiales.termina({**e, "hasta": e["fecha_cargada"], "estimada": False, "a_confirmar": False}
                                          if e.get("fecha_cargada") else e)) or fin > ahora
    ]
    # Las ferias navideñas van en su propia pestaña (ver pestana_de_la_barra).
    lista_especiales, especial_ferias = separar_ferias(lista_especiales)
    datos["especiales"] = especiales_para_el_navegador(lista_especiales, lugares)
    # Las salas de un especial que dura semanas (con su barrio y, las que no conocíamos, su dirección y coordenadas).
    for e in lista_especiales:
        if especiales.es_temporada(e) and e["eventos"]:
            for id_, lugar in funciones_de_temporada(e, lugares)[1].items():
                datos["lugares"][id_] = {**datos["lugares"].get(id_, {"tipo": "sala", "instagram": None}),
                                         **{k: lugar.get(k) for k in ("nombre", "lat", "lon", "direccion", "barrio")}}
    datos["ferias"] = ferias_para_el_navegador(especial_ferias, ferias_navidenas.confirmadas(ferias_navidenas.cargar()))
    if not datos["ferias"]:
        especial_ferias = None
    barra = pestana_de_la_barra(lista_especiales, especial_ferias)
    # Una página con el programa entero de cada especial en curso (para buscadores e IAs; la pestaña es para la gente).
    paginas_especiales = [pagina_de_especial(e, lugares) for e in lista_especiales if e["eventos"]]
    if especial_ferias:
        paginas_especiales.append(pagina_de_especial(especial_ferias, lugares, datos["ferias"]))

    # "Festivales" va como etiqueta aparte (incluye festivales de cualquier rubro).
    categorias = [(k, v, por_categoria[k]) for k, v in CATEGORIAS.items() if por_categoria[k] and k != "festival"]
    # Los botones de tipo de evento (se suman entre sí). Los que pasan de los visibles quedan plegados detrás de
    # "Más tipos".
    rubros = [("categoria", clave, nombre) for clave, nombre, _ in categorias]
    # "Dónde pasa": el tipo de lugar (bares y cafés, salas chicas, salas grandes, al aire libre). No se suma a los tipos
    # sino que los achica (Música + Bares y cafés: música en bares), así que va aparte. Solo los que tienen eventos.
    nombres_donde, de_lugar = donde_pasa()
    reglas = reglas_aire_libre()
    con_eventos = {clave for e in eventos for clave in donde_del_evento(e, de_lugar, reglas)}
    solo_en = [(clave, nombre) for clave, nombre in nombres_donde.items() if clave in con_eventos]
    nombres_fuentes = [FUENTES[f] for f in sorted({p["fuente"] for e in eventos for p in e["fuentes"]}) if f in FUENTES]
    agrega = formulario_para_agregar(configuracion_agrega())
    pagina = entorno.get_template("index.html.j2").render(
        sitio=NOMBRE_SITIO,
        agrega_tu_evento=bool(agrega),
        url_sitio=URL_SITIO,
        eventos=eventos,
        lugares=lugares,
        ciclos={c["id"]: c for c in ciclos},
        categorias=categorias,
        nombres_categoria=CATEGORIAS,
        varios_barrios=VARIOS_BARRIOS,
        nombres_subcategoria={clave: nombre for opciones in SUBCATEGORIAS.values() for clave, nombre in opciones.items()},
        presupuestos=PRESUPUESTOS,
        salas=sorted(((l["id"], l["nombre"], por_lugar[l["id"]]) for l in lugares_lista), key=lambda s: s[1].lower()),
        promos=promos.most_common(),
        rubros=rubros,
        solo_en=solo_en,
        rubros_visibles=7,
        programas_visibles=6,
        fuentes={**FUENTES, **VIAS},
        solo_informacion=SOLO_INFORMACION,
        promos_visibles=PROMOS_VISIBLES,
        nombres_fuentes=nombres_fuentes,
        generado=fecha_corta(generado) if generado else "",
        cantidad_gratis=sum(1 for e in eventos if presupuesto(e.get("precio")) == "gratis"),
        cantidad_promos=sum(1 for e in eventos if e.get("beneficios")),
        cantidad_festivales=sum(1 for e in eventos if "festival" in e.get("etiquetas", [])),
        # En diciembre (mientras están las ferias) tampoco va "Festivales".
        sin_festivales=bool(lista_especiales or especial_ferias),
        ferias=especial_ferias,
        # Qué pestaña va en la barra de abajo del celular, en lugar de "Mapa": "ferias", "especiales" o ninguna.
        barra=barra,
        tipos_de_lugar=TIPOS_DE_LUGAR,
        # Se prenden y se eligen en config/eventos_especiales.toml (`activo` y `mostrar`).
        con_especiales=especiales.activo() and bool(lista_especiales),
        # Con un solo especial, la pestaña lleva su nombre ("Noche de las Librerías"); con varios, "Especiales".
        nombre_pestana=lista_especiales[0]["pestana"] if len(lista_especiales) == 1 else "Especiales",
        # En el celular, mientras haya uno, va en la barra de abajo en lugar de "Mapa" (que pasa a "Más").
        pestana_celu=(lista_especiales[0]["pestana_corta"] or lista_especiales[0]["pestana"].split()[-1]) if len(lista_especiales) == 1 else "Especiales",
        icono_especial=lista_especiales[0]["icono"] if len(lista_especiales) == 1 else None,
        especiales=lista_especiales,
        paginas_especiales=paginas_especiales,
        sitio_schema=json_ld({"@type": "WebSite", "name": NOMBRE_SITIO, "url": URL_SITIO, "inLanguage": "es-UY",
                              "description": "Agenda cultural de Montevideo: teatro, música, cine, museos, talleres y "
                                             "más, de muchas fuentes en un solo lugar. Gratis y sin publicidad."}),
        # Un "<" en los datos podría cerrar el <script> donde van embebidos: va escapado (JSON lo lee igual).
        datos_json=json.dumps(datos, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c"),
    )

    if SALIDA.exists():
        shutil.rmtree(SALIDA)
    shutil.copytree(AQUI / "estaticos", SALIDA)
    (SALIDA / "index.html").write_text(pagina, encoding="utf-8")
    if QUE_ES.exists():
        que_es = entorno.get_template("que-es.html.j2").render(
            sitio=NOMBRE_SITIO, url_sitio=URL_SITIO, contenido=markdown_simple(QUE_ES.read_text(encoding="utf-8")), nombres_fuentes=nombres_fuentes,
            agrega_tu_evento=bool(agrega), servicio_agrega=servicio_del_formulario(agrega),
        )
        (SALIDA / "que-es.html").write_text(que_es, encoding="utf-8")
    if agrega:
        (SALIDA / PAGINA_AGREGA).write_text(entorno.get_template("agrega.html.j2").render(
            sitio=NOMBRE_SITIO, url_sitio=URL_SITIO, formulario=agrega, servicio=servicio_del_formulario(agrega),
        ), encoding="utf-8")
    # Atajos para difundir los especiales (lagestoriacultural.uy/librerias): llevan a su pestaña. Se generan para
    # todos los que tienen `enlace`, aunque no se muestren: un posteo viejo lleva a la agenda y no a un error.
    for especial in especiales.cargar():
        if re.fullmatch(r"[a-z0-9-]+", especial.get("enlace") or ""):
            carpeta = SALIDA / especial["enlace"]
            carpeta.mkdir(exist_ok=True)
            (carpeta / "index.html").write_text(entorno.get_template("atajo.html.j2").render(
                sitio=NOMBRE_SITIO, url_sitio=URL_SITIO, nombre=especial["nombre"], enlace=especial["enlace"],
                descripcion=f"{especial['nombre']}: todo el programa en un lugar, para filtrar y armar tu recorrido.",
            ), encoding="utf-8")
    for pagina_especial in paginas_especiales:
        (SALIDA / pagina_especial["ruta"]).write_text(entorno.get_template("especial.html.j2").render(
            sitio=NOMBRE_SITIO, url_sitio=URL_SITIO, especial=pagina_especial, agrega_tu_evento=bool(agrega),
            generado=fecha_corta(generado) if generado else "",
            schema=json_ld({"@graph": pagina_especial["schema"]}),
        ), encoding="utf-8")
    # Para los buscadores.
    (SALIDA / "robots.txt").write_text(robots_txt(URL_SITIO), encoding="utf-8")
    (SALIDA / "sitemap.xml").write_text(sitemap_xml(
        URL_SITIO, (generado or datetime.now().isoformat())[:10], bool(agrega), tuple(p["ruta"] for p in paginas_especiales),
    ), encoding="utf-8")
    (SALIDA / "indexnow.txt").write_text(INDEXNOW_CLAVE, encoding="utf-8")
    # Los afiches que mandan los organizadores (ver cartelera/scrapers/propuestos.py).
    if (DIR_DATOS / "afiches").is_dir():
        shutil.copytree(DIR_DATOS / "afiches", SALIDA / "afiches")
    # Los datos también quedan publicados, por si alguien quiere usarlos.
    for nombre in ("eventos.json", "lugares.json", "ciclos.json"):
        if (DIR_DATOS / nombre).exists():
            shutil.copy(DIR_DATOS / nombre, SALIDA / nombre)
    return SALIDA / "index.html"
