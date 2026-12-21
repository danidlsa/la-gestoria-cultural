"""Las ferias navideñas de diciembre (config/ferias_navidenas.toml): cada feria y los espectáculos de su grilla.

Cada feria es un evento abierto todas las noches de su temporada (va a la pestaña "Ferias navideñas", al mapa y,
en la agenda, a "También en cartel"). Los espectáculos de las que tienen programa (Ideas+) son eventos sueltos, uno
por noche, con la feria como lugar: esos sí van en la agenda de su día.

La grilla de Ideas+ sale en placas de Instagram y se va actualizando. Con INSTAGRAM_TOKEN y tesseract instalados, se
leen las placas de los posts recientes (ver cartelera/grillas.py) y lo que difiere de la grilla cargada queda como
cambio propuesto en `datos/ferias/grilla.json`. `python -m cartelera avisos --github` los avisa en un issue con
casillas; lo tildado se aplica en la corrida siguiente. Sin la clave o sin tesseract, se usa la grilla cargada y listo.
"""

import json
import logging
import os
import re
import subprocess
import tomllib
from datetime import date, datetime, time, timedelta
from pathlib import Path

import httpx

from cartelera import grillas
from cartelera.categorias import clasificar
from cartelera.geo import sin_tildes
from cartelera.http import USER_AGENT
from cartelera.modelo import Entrada, EventoCrudo, Funcion, LugarCrudo, Precio
from cartelera.scrapers.base import MONTEVIDEO

NOMBRE = "ferias_navidenas"
PUEDE_ESTAR_VACIA = True  # fuera de diciembre no hay ninguna
CONFIG = Path("config/ferias_navidenas.toml")
ESTADO = Path("datos/ferias/grilla.json")  # los cambios que leyó el OCR y si se aprobaron
ETIQUETA = "grilla-ferias"
GRAPH = "https://graph.facebook.com/v27.0"
ANTIGUEDAD_MAXIMA = timedelta(days=45)
# Los posts de la grilla: "¡Ya está la grilla musical!", "Semana 2", "Agendá tus noches de diciembre".
_POST_DE_GRILLA = re.compile(r"grilla|semana\s*\d|agend[aá]|espect[aá]culos|programaci[oó]n", re.I)
DIAS_SEMANA = ["lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo"]
TRANSPORTE = None  # en los tests, respuestas simuladas
log = logging.getLogger(__name__)


def cargar(ruta: Path | None = None) -> list[dict]:
    ruta = ruta or CONFIG
    if not ruta.exists():
        return []
    return tomllib.loads(ruta.read_text(encoding="utf-8")).get("feria", [])


def cargar_ess(ruta: Path | None = None) -> list[dict]:
    """Las Ferias de Economía Social y Solidaria de la Intendencia ([[ess]]): un lugar, unos días y un horario."""
    ruta = ruta or CONFIG
    if not ruta.exists():
        return []
    return tomllib.loads(ruta.read_text(encoding="utf-8")).get("ess", [])


# El filtro "Qué hay" de la pestaña: la clave (en `hay` de cada feria) y cómo se lee.
QUE_HAY = {
    "libros": "Libros", "artesanias": "Artesanías y diseño", "ropa": "Ropa y regalos", "antiguedades": "Antigüedades",
    "comida": "Comida", "musica": "Música en vivo", "ninos": "Juegos para niños",
}


# Daniela (21/12/2026): toda feria tiene ropa y regalos, y las de Economía Social y Solidaria, además, artesanías.
# Va en el código para que no dependa de acordarse de ponerlo en cada una.
SIEMPRE = {"ropa"}
SIEMPRE_ESS = SIEMPRE | {"artesanias"}


def sin_fechas(ruta: Path | None = None) -> set[date]:
    """`sin_fechas`: los días que no se muestran (el 24 y el 25 de 2026). Sin la línea, ninguno."""
    ruta = ruta or CONFIG
    if not ruta.exists():
        return set()
    return set(tomllib.loads(ruta.read_text(encoding="utf-8")).get("sin_fechas", []))


def sin_esos_dias(eventos: list[EventoCrudo], dias: set[date]) -> list[EventoCrudo]:
    """Los eventos sin las funciones de esos días (y sin los que se quedan sin ninguna)."""
    if not dias:
        return eventos
    quedan = []
    for evento in eventos:
        evento.funciones = [f for f in evento.funciones if f.inicio.date() not in dias]
        if evento.funciones:
            quedan.append(evento)
    return quedan


def hay_ess(ruta: Path | None = None) -> list[str]:
    """Lo que tienen las de Economía Social y Solidaria (`hay_ess` más lo de siempre): todas lo mismo, en el orden del filtro."""
    ruta = ruta or CONFIG
    cargado = tomllib.loads(ruta.read_text(encoding="utf-8")).get("hay_ess", []) if ruta.exists() else []
    hay = set(cargado) | SIEMPRE_ESS
    return [clave for clave in QUE_HAY if clave in hay]


def que_hay(feria: dict) -> list[str]:
    """Lo de `hay`, en el orden del filtro: siempre con ropa y regalos, y las que tienen espectáculos, con música en vivo aunque no lo diga."""
    hay = set(feria.get("hay", [])) | SIEMPRE | ({"musica"} if feria.get("programa") else set())
    desconocidos = hay - QUE_HAY.keys()
    if desconocidos:
        log.warning("feria %s: no conozco %s en `hay` (valen: %s)", feria.get("id"), sorted(desconocidos), ", ".join(QUE_HAY))
    return [clave for clave in QUE_HAY if clave in hay]


def confirmadas(ferias: list[dict]) -> list[dict]:
    return [f for f in ferias if f.get("confirmada", True)]


def _hora(texto: str) -> time:
    horas, _, minutos = texto.partition(":")
    return time(int(horas) % 24, int(minutos or 0))


def _clave(texto: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", sin_tildes(texto).lower()).strip("-")


def lugar_de(feria: dict) -> LugarCrudo:
    return LugarCrudo(nombre=feria.get("lugar") or feria["nombre"], direccion=feria.get("direccion"),
                      lat=feria.get("lat"), lon=feria.get("lon"), barrio=feria.get("barrio"),
                      instagram=feria.get("instagram"))


def url_de(feria: dict) -> str:
    if feria.get("pagina"):
        return feria["pagina"]
    if feria.get("instagram"):
        return f"https://www.instagram.com/{feria['instagram']}/"
    return "https://lagestoriacultural.uy/ferias"


def funciones_de_la_feria(feria: dict, hoy: date) -> list[Funcion]:
    """Una por día abierto, de hoy (o de cuando arranca) al cierre. "24:00" es la medianoche.

    Los [[feria.cambio]] cambian un día puntual: otro `horario` (el 24 y el 31 muchas cierran antes) o
    `cerrada = true` (el 25, el 1.º)."""
    horario = feria.get("horario") or ["18:00"]
    abre = _hora(horario[0])
    cierra = horario[1] if len(horario) > 1 else None
    dias = {DIAS_SEMANA.index(d) for d in feria.get("dias", DIAS_SEMANA)}
    cambios = {c["fecha"]: c for c in feria.get("cambio", [])}
    funciones = []
    dia = max(feria["desde"], hoy)
    while dia <= feria["hasta"]:
        cambio = cambios.get(dia, {})
        if dia.weekday() in dias and not cambio.get("cerrada"):
            abre_hoy, cierra_hoy = abre, cierra
            if cambio.get("horario"):
                abre_hoy = _hora(cambio["horario"][0])
                cierra_hoy = cambio["horario"][1] if len(cambio["horario"]) > 1 else None
            inicio = datetime.combine(dia, abre_hoy, tzinfo=MONTEVIDEO)
            fin = None
            if cierra_hoy:
                fin_hora = _hora(cierra_hoy)
                fin = datetime.combine(dia + timedelta(days=1 if fin_hora <= abre_hoy else 0), fin_hora, tzinfo=MONTEVIDEO)
            funciones.append(Funcion(inicio=inicio, fin=fin))
        dia += timedelta(days=1)
    return funciones


def evento_de_la_feria(feria: dict, hoy: date) -> EventoCrudo | None:
    funciones = funciones_de_la_feria(feria, hoy)
    if not funciones:
        return None
    return EventoCrudo(
        fuente=NOMBRE, id_externo=f"feria-{feria['id']}-{feria['desde'].year}", url=url_de(feria),
        titulo=feria["nombre"], categoria="feria", categoria_segura=True,
        descripcion_corta=feria.get("descripcion"), lugar=lugar_de(feria), funciones=funciones,
        precio=Precio(gratis=True), entradas=[Entrada(url=url_de(feria), via="instagram" if not feria.get("pagina") else NOMBRE)],
        ciclo=f"Ferias navideñas {feria['desde'].year}", etiquetas=["feria-navidena"],
    )


CICLO_ESS = "Ferias de Economía Social y Solidaria"


def eventos_ess(ferias: list[dict], hoy: date) -> list[EventoCrudo]:
    """Una por feria y horario, con una función por cada día que queda. El id va con el primer día de la lista, para
    que dos tandas de la misma feria (la de Plaza de los 33 del 9 y la del 21) sean eventos distintos."""
    eventos = []
    for feria in ferias:
        horario = feria.get("horario") or ["10:00"]
        abre, cierra = _hora(horario[0]), (_hora(horario[1]) if len(horario) > 1 else None)
        funciones = [Funcion(inicio=datetime.combine(dia, abre, tzinfo=MONTEVIDEO),
                             fin=datetime.combine(dia, cierra, tzinfo=MONTEVIDEO) if cierra else None)
                     for dia in sorted(feria["fechas"]) if dia >= hoy]
        if not funciones:
            continue
        primero = min(feria["fechas"])
        url = feria.get("pagina") or "https://lagestoriacultural.uy/ferias"
        eventos.append(EventoCrudo(
            fuente=NOMBRE, id_externo=f"ess-{_clave(feria['nombre'])[:40]}-{primero:%Y%m%d}", url=url,
            titulo=feria["nombre"], categoria="feria", categoria_segura=True,
            descripcion_corta=f"Organiza {feria['colectivo']}." if feria.get("colectivo") else None,
            lugar=lugar_de(feria), funciones=funciones, precio=Precio(gratis=True),
            entradas=[Entrada(url=url, via=NOMBRE)],
            ciclo=f"{CICLO_ESS} {primero.year}", etiquetas=["feria-navidena"],
        ))
    return eventos


# --- La grilla -----------------------------------------------------------------------------------------------------


def _mismo_show(uno: str, otro: str) -> bool:
    """Si dos nombres son el mismo show: iguales, o uno es el otro cortado (lo que pasa con el OCR)."""
    a, b = grillas._clave(uno), grillas._clave(otro)
    return bool(a and b) and (a.startswith(b) or b.startswith(a))


def con_cambios(cargados: list[dict], aprobados: list[dict]) -> list[dict]:
    """La grilla cargada con los cambios del OCR que se aprobaron."""
    shows = [dict(s) for s in cargados if not s.get("quitar")]
    for cambio in aprobados:
        fecha = cambio["fecha"] if isinstance(cambio["fecha"], date) else date.fromisoformat(cambio["fecha"])
        titulo = cambio.get("titulo_aprobado") or cambio["titulo"]
        if cambio["tipo"] == "nuevo":
            # Si ese show ya está en el toml (el OCR suele cortar el nombre: "Nina Suárez (a"), no se repite.
            if any(s["fecha"] == fecha and _mismo_show(s["titulo"], titulo) for s in shows):
                continue
            shows.append({"fecha": fecha, "titulo": titulo, "hora": cambio.get("hora")})
        elif cambio["tipo"] == "cambia":
            for s in shows:
                if s["fecha"] == fecha and s["titulo"] == cambio["antes"]:
                    s["titulo"] = titulo
                    break
        elif cambio["tipo"] == "sale":
            shows = [s for s in shows if not (s["fecha"] == fecha and s["titulo"] == cambio["titulo"])]
    return shows


def eventos_de_la_grilla(feria: dict, shows: list[dict], hoy: date) -> list[EventoCrudo]:
    hora_shows = feria.get("hora_shows", "21:00")
    url = feria.get("grilla_post") or url_de(feria)
    eventos = []
    for show in shows:
        if show["fecha"] < hoy:
            continue
        hora = _hora(show.get("hora") or hora_shows)
        eventos.append(EventoCrudo(
            fuente=NOMBRE,
            # Con la fecha y el nombre: si cambia el show de una noche, el de las demás no se mueve de Mi plan.
            id_externo=f"{feria['id']}-{show['fecha']:%Y%m%d}-{_clave(show['titulo'])[:40]}",
            url=url, titulo=show["titulo"],
            categoria=clasificar(show["titulo"], por_defecto="musica"),
            descripcion_corta=(show["nota"][0].upper() + show["nota"][1:]) if show.get("nota") else None,
            lugar=lugar_de(feria),
            funciones=[Funcion(inicio=datetime.combine(show["fecha"], hora, tzinfo=MONTEVIDEO))],
            precio=Precio(gratis=True), entradas=[Entrada(url=url, via="instagram")],
            ciclo=f"{feria['nombre']} {show['fecha'].year}", etiquetas=["feria-navidena"],
        ))
    return eventos


# --- El OCR de las placas -------------------------------------------------------------------------------------------


def posts_de_grilla(http: httpx.Client, ig_id: str, usuario: str, ahora: datetime) -> list[dict]:
    """Los posts recientes de la cuenta que parecen de la grilla, del más nuevo al más viejo, con todas sus imágenes."""
    hijos = "children{media_type,media_url}"
    campos = f"id,caption,media_type,media_url,permalink,timestamp,{hijos}"
    pedido = f"business_discovery.username({usuario}){{media.limit(25){{{campos}}}}}"
    datos = http.get(f"{GRAPH}/{ig_id}", params={"fields": pedido}).json()
    if "error" in datos:
        # Sin los hijos del carrusel (si la API no los da para otras cuentas), al menos la primera imagen.
        pedido = pedido.replace(f",{hijos}", "")
        datos = http.get(f"{GRAPH}/{ig_id}", params={"fields": pedido}).json()
        if "error" in datos:
            raise RuntimeError(f"@{usuario}: {datos['error'].get('message')}")
    posts = []
    for post in ((datos.get("business_discovery") or {}).get("media") or {}).get("data") or []:
        publicado = datetime.fromisoformat(post["timestamp"].replace("+0000", "+00:00"))
        if ahora - publicado > ANTIGUEDAD_MAXIMA or not _POST_DE_GRILLA.search(post.get("caption") or ""):
            continue
        hijos_del_post = ((post.get("children") or {}).get("data")) or [post]
        imagenes = [h["media_url"] for h in hijos_del_post if h.get("media_type", "IMAGE") == "IMAGE" and h.get("media_url")]
        posts.append({"url": post.get("permalink"), "publicado": publicado, "imagenes": imagenes})
    return sorted(posts, key=lambda p: p["publicado"], reverse=True)


def leer_grilla(feria: dict, posts: list[dict], bajar) -> list[dict]:
    """La grilla según las placas: de cada noche vale la placa más nueva que la trae."""
    por_fecha: dict[date, list[dict]] = {}
    for post in posts:
        de_este_post: dict[date, list[dict]] = {}
        for imagen in post["imagenes"]:
            try:
                leidos = grillas.con_fechas(grillas.leer_placa(bajar(imagen)), feria["desde"], feria["hasta"])
            except Exception as error:  # noqa: BLE001 - una imagen rara no frena las demás
                log.warning("%s: no se pudo leer una placa de %s (%s)", NOMBRE, post["url"], error)
                continue
            for show in leidos:
                de_este_post.setdefault(show["fecha"], []).append({**show, "post": post["url"]})
        for fecha, shows in de_este_post.items():
            por_fecha.setdefault(fecha, shows)  # los posts van del más nuevo al más viejo
    return [s for fecha in sorted(por_fecha) for s in por_fecha[fecha]]


def cargar_estado() -> dict[str, dict]:
    if not ESTADO.exists():
        return {}
    return json.loads(ESTADO.read_text(encoding="utf-8"))


def guardar_estado(cambios: dict[str, dict]) -> None:
    ESTADO.parent.mkdir(parents=True, exist_ok=True)
    ESTADO.write_text(json.dumps(cambios, ensure_ascii=False, indent=1, default=str), encoding="utf-8")


_RENGLON = re.compile(r"^\s*[-*]\s*\[([ xX])\]\s*(.*?)<!--\s*grilla:([\w.-]+)\s*-->", re.M)


def leer_casillas(cuerpos: list[str]) -> tuple[dict[str, str | None], set[str]]:
    """De los avisos: los cambios tildados (con el nombre, si se corrigió entre **) y todos los ya avisados."""
    aprobados, avisados = {}, set()
    for cuerpo in cuerpos:
        for marca, resto, id_ in _RENGLON.findall(cuerpo or ""):
            avisados.add(id_)
            if marca.lower() == "x":
                titulo = re.search(r"\*\*(.+?)\*\*", resto)
                aprobados[id_] = titulo.group(1).strip() if titulo else None
    return aprobados, avisados


def avisos_en_github() -> list[dict] | None:
    if not os.environ.get("GH_TOKEN"):
        return None
    try:
        salida = subprocess.run(
            ["gh", "issue", "list", "--label", ETIQUETA, "--state", "all", "--limit", "100", "--json", "number,body,state"],
            check=True, capture_output=True, text=True,
        ).stdout
        return json.loads(salida or "[]")
    except (OSError, subprocess.CalledProcessError, ValueError) as error:
        log.warning("%s: no se pudieron leer los avisos de GitHub (%s)", NOMBRE, error)
        return None


def actualizar_propuestos(ferias: list[dict], ahora: datetime, errores: list[str]) -> None:
    """Lee las placas de las ferias con `grilla_instagram` y guarda lo que cambia (con lo que ya se aprobó)."""
    token = os.environ.get("INSTAGRAM_TOKEN", "").strip()
    con_grilla = [f for f in ferias if f.get("grilla_instagram") and f["hasta"] >= ahora.date()]
    if not con_grilla:
        return
    if not token or not grillas.hay_ocr():
        log.info("%s: sin INSTAGRAM_TOKEN o sin tesseract, no se leen las placas (queda la grilla cargada)", NOMBRE)
        return
    from cartelera.scrapers.instagram_bares import cuenta_de_la_gestoria  # noqa: PLC0415 - solo si hay clave

    anteriores = cargar_estado()
    propuestos: dict[str, dict] = {}
    with (httpx.Client(timeout=30, headers={"User-Agent": USER_AGENT, "Authorization": f"Bearer {token}"},
                       transport=TRANSPORTE) as http,
          httpx.Client(timeout=30, headers={"User-Agent": USER_AGENT}, follow_redirects=True, transport=TRANSPORTE) as imagenes):
        ig_id = cuenta_de_la_gestoria(http, token)
        for feria in con_grilla:
            try:
                posts = posts_de_grilla(http, ig_id, feria["grilla_instagram"], ahora)
                leidos = leer_grilla(feria, posts, lambda url: imagenes.get(url).raise_for_status().content)
            except (httpx.HTTPError, RuntimeError, ValueError) as error:
                errores.append(f"{feria['id']}: no se pudo leer la grilla ({type(error).__name__}: {error})")
                continue
            post_de = {(s["fecha"], s["titulo"]): s["post"] for s in leidos}
            for cambio in grillas.diferencias(leidos, feria.get("show", [])):
                if cambio["fecha"] < ahora.date():
                    continue
                id_ = grillas.id_del_cambio(feria["id"], cambio)
                anterior = anteriores.get(id_, {})
                propuestos[id_] = {
                    **cambio, "id": id_, "feria": feria["id"], "fecha": cambio["fecha"].isoformat(),
                    "post": post_de.get((cambio["fecha"], cambio["titulo"])) or (posts[0]["url"] if posts else None),
                    **{k: anterior[k] for k in ("aprobado", "titulo_aprobado") if k in anterior},
                }
    avisos = avisos_en_github()
    if avisos is not None:
        aprobados, _ = leer_casillas([a.get("body", "") for a in avisos])
        for id_, cambio in propuestos.items():
            cambio["aprobado"] = id_ in aprobados
            cambio["titulo_aprobado"] = aprobados.get(id_)
    guardar_estado(propuestos)
    log.info("%s: %s cambios de grilla leídos en las placas, %s aprobados", NOMBRE, len(propuestos),
             sum(1 for c in propuestos.values() if c.get("aprobado")))


def scrapear(cliente, ahora: datetime) -> tuple[list[EventoCrudo], list[str]]:
    ferias = confirmadas(cargar())
    errores: list[str] = []
    try:
        actualizar_propuestos(ferias, ahora, errores)
    except Exception as error:  # noqa: BLE001 - sin OCR, igual salen las ferias con la grilla cargada
        errores.append(f"grilla: {type(error).__name__}: {error}")
    aprobados = [c for c in cargar_estado().values() if c.get("aprobado")]
    eventos = []
    for feria in ferias:
        if feria["hasta"] < ahora.date():
            continue
        if base := evento_de_la_feria(feria, ahora.date()):
            eventos.append(base)
        de_esta = [c for c in aprobados if c.get("feria") == feria["id"]]
        eventos += eventos_de_la_grilla(feria, con_cambios(feria.get("show", []), de_esta), ahora.date())
    eventos += eventos_ess(cargar_ess(), ahora.date())
    return sin_esos_dias(eventos, sin_fechas()), errores


# --- El aviso -------------------------------------------------------------------------------------------------------


def renglon_del_cambio(cambio: dict, ferias: dict[str, dict]) -> str:
    fecha = date.fromisoformat(cambio["fecha"])
    dias = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
    cuando = f"{dias[fecha.weekday()]} {fecha.day}/{fecha.month}" + (f", {cambio['hora']}" if cambio.get("hora") else "")
    feria = ferias.get(cambio["feria"], {}).get("nombre", cambio["feria"])
    if cambio["tipo"] == "cambia":
        que = f"**{cambio['titulo']}** en lugar de «{cambio['antes']}»"
    elif cambio["tipo"] == "nuevo":
        que = f"**{cambio['titulo']}** (nuevo)"
    else:
        que = f"sale «{cambio['titulo']}»"
    post = f" · [la placa]({cambio['post']})" if cambio.get("post") else ""
    return f"- [ ] {feria}, {cuando}: {que} <!-- grilla:{cambio['id']} -->\n  {post.lstrip(' ·')}\n"


def avisar(en_github: bool = False, ahora: datetime | None = None) -> list[dict]:
    """Abre un aviso con los cambios de grilla que todavía no se avisaron y cierra los que ya pasaron."""
    ahora = ahora or datetime.now(MONTEVIDEO)
    vigentes = {i: c for i, c in cargar_estado().items() if date.fromisoformat(c["fecha"]) >= ahora.date()}
    avisos = avisos_en_github() if en_github else None
    _, avisados = leer_casillas([a.get("body", "") for a in avisos or []])
    nuevos = [c for i, c in vigentes.items() if i not in avisados]
    for c in nuevos:
        log.info("grilla de feria: %s %s %s", c["tipo"], c["fecha"], c["titulo"])
    if not en_github or avisos is None:
        return nuevos
    if nuevos:
        subprocess.run(["gh", "label", "create", ETIQUETA, "--color", "E07B39", "--force",
                        "--description", "Cambios en la grilla de una feria, leídos de sus placas"], check=False, capture_output=True)
        ferias = {f["id"]: f for f in cargar()}
        cuerpo = ("Leído con OCR de las placas de Instagram: puede tener errores de letras. Tildá lo que esté bien "
                  "(si un nombre está mal leído, corregilo entre los `**` antes de tildar). Se aplica en la corrida "
                  "siguiente; para que quede para siempre, pasalo a `config/ferias_navidenas.toml`.\n\n"
                  + "\n".join(renglon_del_cambio(c, ferias) for c in sorted(nuevos, key=lambda c: c["fecha"])))
        titulo = f"Grilla de ferias: {len(nuevos)} {'cambio' if len(nuevos) == 1 else 'cambios'} para revisar ({ahora:%d/%m %H:%M})"
        comando = ["gh", "issue", "create", "--title", titulo, "--body", cuerpo, "--label", ETIQUETA]
        repo = os.environ.get("GH_REPO", "")
        if "/" in repo:
            comando += ["--assignee", repo.split("/")[0]]
        subprocess.run(comando, check=True)
    for aviso in avisos:
        if aviso.get("state") != "OPEN":
            continue
        _, ids = leer_casillas([aviso.get("body", "")])
        if ids and not ids & set(vigentes):
            subprocess.run(["gh", "issue", "close", str(aviso["number"]), "--comment", "Ya pasaron todas las fechas."],
                           check=False)
    return nuevos
