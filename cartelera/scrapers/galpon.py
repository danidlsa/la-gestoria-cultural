"""Teatro El Galpón: cada obra tiene su ficha con las funciones por día, sala y horario.

Casi todo se vende por RedTickets y cada función enlaza ahí, así que el cruce es exacto. El Galpón
suma la duración (para la hora de fin), la sala interna y las promociones escritas en la ficha.

El calendario de la ficha se rellena solo, por día de semana, entre el "Inicio" y el "Fin" que cargó el teatro, y a
veces marca días sin función: Kinky Boots (22/12/2026) tenía de inicio el 8 de diciembre y salía con 78 funciones desde
entonces, cuando estrena el 31 de marzo. Por eso se cruza con el texto "Funciones:" de la misma ficha.
"""

import html
import re
from collections.abc import Callable
from datetime import date, datetime, time, timedelta

from cartelera.beneficios import beneficios_de_entradas
from cartelera.categorias import clasificar, esta_cancelado
from cartelera.extraer import meta, recortar, texto_plano
from cartelera.geo import sin_tildes
from cartelera.http import Cliente
from cartelera.modelo import Entrada, EventoCrudo, Funcion, LugarCrudo, Precio
from cartelera.scrapers.mvd_cms import MESES

NOMBRE = "galpon"
BASE = "https://www.teatroelgalpon.org.uy"
LUGAR = LugarCrudo(nombre="Teatro El Galpón", direccion="Av. 18 de Julio 1618", lat=-34.90403, lon=-56.181082)
_DIA = re.compile(r'<li\s+data-day="(\d{4}-\d{2}-\d{2})"\s+class="per_day"(.*?)</li>\s*(?=<li\s+data-day|</ol>)', re.S)
_FUNCIONES = re.compile(r'<li class="Funciones">(.*?)</li>', re.S)
_SEMANA = ["lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo"]
_DIA_SEMANA = rf"(?:{'|'.join(_SEMANA)})s?"
_MES = rf"(?:{'|'.join(MESES)})"
_LISTA = r"\d{1,2}(?:\s*(?:,|y)\s*\d{1,2})*"
_HORA = re.compile(r"\bhoras?\s*\d{1,2}(?:[:.]\d{2})?(?:\s*hs?\b)?|\b\d{1,2}[:.]\d{2}(?:\s*hs?\b)?|\b\d{1,2}\s*hs?\b")
# "Desde el 1 al 30 de abril: miércoles, jueves y viernes" (con los días de semana hasta el final de la frase).
_PERIODO = re.compile(rf"\b(?:desde el|del) (\d{{1,2}})(?: de ({_MES}))? al (\d{{1,2}}) de ({_MES})\b([^.\d]*)")
_NO_SE_ENTIENDE = re.compile(r"\d|\b(?:desde|hasta|excepto|salvo|todos|menos)\b")


def dias_del_texto(texto: str) -> Callable[[date], bool] | None:
    """Qué días nombra el texto "Funciones:" de la ficha. None si alguna parte no se entiende (o no nombra ninguno)."""
    plano = _HORA.sub(" ", sin_tildes(texto).lower())
    plano = re.sub(r"\s+", " ", re.sub(r"\b20\d{2}\b", " ", plano))
    sueltos: set[tuple[int, int]] = set()
    periodos: list[tuple[tuple[int, int], tuple[int, int], set[int]]] = []

    def periodo(m: re.Match) -> str:
        fin = (MESES[m.group(4)], int(m.group(3)))
        inicio = (MESES[m.group(2) or m.group(4)], int(m.group(1)))
        semana = {i for i, dia in enumerate(_SEMANA) if re.search(rf"\b{dia}s?\b", m.group(5))}
        periodos.append((inicio, fin, semana or set(range(7))))
        return " "

    def lista(dias: str, mes: str) -> str:
        sueltos.update((MESES[mes], int(d)) for d in re.findall(r"\d+", dias))
        return " "

    plano = _PERIODO.sub(periodo, plano)
    plano = re.sub(rf"\b{_DIA_SEMANA} (?=\d)", "", plano)
    plano = re.sub(rf"\b({_LISTA}) de ({_MES})\b", lambda m: lista(m.group(1), m.group(2)), plano)
    plano = re.sub(rf"\b({_MES}): ?({_LISTA})", lambda m: lista(m.group(2), m.group(1)), plano)
    if _NO_SE_ENTIENDE.search(plano) or not (sueltos or periodos):
        return None

    def nombrado(dia: date) -> bool:
        clave = (dia.month, dia.day)
        return clave in sueltos or any(
            (inicio <= clave <= fin if inicio <= fin else clave >= inicio or clave <= fin) and dia.weekday() in semana
            for inicio, fin, semana in periodos
        )

    return nombrado


def _campo(texto: str, nombre: str) -> str | None:
    encontrado = re.search(rf"{nombre}:\s*(.+?)\s*(?:Autor|Dirección|Elenco|Funciones|Sala|Entradas|Duración|Calificación|Inicio|Seleccionar):", texto)
    return encontrado.group(1).strip() if encontrado else None


def parsear_ficha(pagina: str, url: str, ahora: datetime) -> EventoCrudo | None:
    titulo = re.search(r"<title>\s*(.+?)\s*-\s*Teatro El Galp", pagina)
    titulo = html.unescape(titulo.group(1)).strip() if titulo else None
    if not titulo or esta_cancelado(titulo):
        return None
    texto = texto_plano(pagina)
    duracion = re.search(r"Duración:\s*(\d+)\s*min", texto)
    entradas = _campo(texto, "Entradas") or ""

    funciones, compras = [], []
    for dia, bloque in _DIA.findall(pagina):
        sala = re.search(r'<strong class="sala">SALA</strong>\s*([^<]+)', bloque)
        compra = re.search(r'class="adquirir-localidad">\s*<a href="([^"]+)"', bloque)
        if compra:
            compras.append(compra.group(1))
        for hora, minuto in re.findall(r"<li>\s*(\d{1,2})[:.](\d{2})\s*</li>", bloque):
            inicio = datetime.combine(datetime.fromisoformat(dia).date(), time(int(hora), int(minuto)), tzinfo=ahora.tzinfo)
            if inicio < ahora - timedelta(hours=6):
                continue
            funciones.append(Funcion(
                inicio=inicio,
                fin=inicio + timedelta(minutes=int(duracion.group(1))) if duracion else None,
                sala=f"Sala {html.unescape(sala.group(1)).strip()}" if sala else None,
            ))
    # Si el texto se entiende, el calendario vale solo en los días que nombra. Los que falten y se estén vendiendo los
    # suma la ticketera al unificar. Si no se entiende, o no coincide en nada, queda el calendario como está.
    escrito = _FUNCIONES.search(pagina)
    nombrado = dias_del_texto(texto_plano(escrito.group(1))) if escrito else None
    if nombrado:
        funciones = [f for f in funciones if nombrado(f.inicio.date())] or funciones
    if not funciones:
        return None

    generales = [float(m.replace(".", "")) for m in re.findall(r"Generales?\s*\$\s*([\d.]+)", entradas)]
    descripcion = meta(pagina, "og:description")
    compras = list(dict.fromkeys(compras))
    return EventoCrudo(
        fuente=NOMBRE,
        id_externo=url.rstrip("/").rsplit("/", 1)[1],
        url=url,
        titulo=titulo,
        categoria=clasificar(titulo, descripcion, por_defecto="teatro"),
        descripcion_corta=recortar(descripcion),
        lugar=LUGAR,
        funciones=sorted(funciones, key=lambda f: f.inicio),
        precio=Precio(desde=min(generales), hasta=max(generales)) if generales else None,
        entradas=[Entrada(url=c, via="redtickets" if "redtickets" in c else NOMBRE) for c in compras] or [Entrada(url=url, via=NOMBRE)],
        beneficios=beneficios_de_entradas(re.split(r"\.\s+|,\s+", entradas), url),
        imagen_url=meta(pagina, "og:image"),
        productor=(re.search(r"(Producción de .+?)\s+(?:Autor|Dirección|Elenco):", texto) or [None, "Teatro El Galpón"])[1].strip(),
        enlaces=compras,
    )


def scrapear(cliente: Cliente, ahora: datetime) -> tuple[list[EventoCrudo], list[str]]:
    listado = cliente.texto(f"{BASE}/espectaculos/")
    urls = list(dict.fromkeys(re.findall(r'href="(https://www\.teatroelgalpon\.org\.uy/espectaculos/[a-z0-9-]+/)"', listado)))
    eventos, errores = [], []
    for url in urls:
        try:
            evento = parsear_ficha(cliente.texto(url), url, ahora)
        except Exception as error:  # noqa: BLE001 - una ficha rota no frena el resto
            errores.append(f"{url}: {type(error).__name__}: {error}")
            continue
        if evento:
            eventos.append(evento)
    return eventos, errores
