"""Formularios de GitHub pensados para el celular (`.github/ISSUE_TEMPLATE/`), que procesa el workflow `formularios.yml`
apenas se mandan:

- **Corregir un borrador de Instagram.** Cada renglón del aviso diario trae un link "✏️ corregir" que abre el formulario
  ya completado con lo que va a salir en el sitio (título, día, hora, lugar, dirección, categoría). Se cambia solo lo que
  está mal; lo distinto se guarda en `datos/instagram/correcciones.json` (manda sobre las `[[correccion]]` del toml), el
  renglón del aviso se actualiza y queda tildado, y el formulario se cierra solo.
- **Sumar un post de Instagram.** Un post suelto de una cuenta que no vale la pena leer todos los días: alcanza con el
  link (la cuenta sale de la página pública del post). Lo lee GG (texto y afiche) y, si no hay GG, las mismas reglas (y
  OCR del afiche) que las cuentas de la lista; una cuenta personal, que la API no lee, desde la página. El borrador queda en
  `datos/instagram/sueltos.json`, ya aprobado: el renglón (tildado) se agrega al mismo formulario, que pasa a contar
  como un aviso más (se puede destildar o corregir ahí).
- **Releer un borrador con GG.** Al lado de "✏️ corregir" va "🔁 releer con GG": para cuando las reglas leyeron mal
  muchas cosas y es más fácil que GG (Google Gemini, cartelera/lector_ia.py) lo vuelva a leer que corregir campo por
  campo. Se abre el formulario, se manda tal cual, y lo que GG lee (título, día, hora, lugar, dirección, categoría) se
  guarda como una corrección, igual que con ✏️: el renglón del aviso se actualiza y queda tildado.

Solo se procesan los formularios de la dueña del repo (lo controla el workflow). Lo que se cambia sale en el sitio en la
actualización siguiente.
"""

import html
import json
import logging
import os
import re
import subprocess
import tomllib
import typing
from datetime import date, datetime
from urllib.parse import quote, urlencode

import httpx

from cartelera import lector_ia
from cartelera.geo import sin_tildes
from cartelera.http import USER_AGENT
from cartelera.modelo import Categoria
from cartelera.scrapers import instagram_bares as ig
from cartelera.scrapers.base import MONTEVIDEO

log = logging.getLogger(__name__)

REPO_POR_DEFECTO = "danidlsa/la-gestoria-cultural"
PLANTILLA_CORREGIR = "corregir-borrador.yml"
PLANTILLA_SUMAR = "sumar-post.yml"
PLANTILLA_RELEER = "releer-borrador.yml"
ETIQUETA_CORREGIR = "corregir-borrador"
ETIQUETA_SUMAR = "sumar-post"
ETIQUETA_RELEER = "releer-borrador"
TITULO_CORREGIR = "Corregir: "
TITULO_SUMAR = "Sumar post"
TITULO_RELEER = "Releer con GG: "
# Marca en el cuerpo de un formulario ya procesado: si después se edita (un tilde), no se vuelve a procesar.
PROCESADO = "<!-- procesado -->"
CUANDO_SALE = "Sale en el sitio con la próxima actualización (8:17, 12:17 o 18:17)."
CATEGORIAS = typing.get_args(Categoria)

# Los nombres de los campos tal como salen en el cuerpo del issue ("### Título"): tienen que ser los `label` de las
# plantillas. La clave es el `id` del campo (el nombre del parámetro del link que lo completa).
CAMPOS_CORREGIR = {
    "id": "Borrador (no lo cambies)",
    "titulo": "Título",
    "dia": "Día",
    "hora": "Hora",
    "lugar": "Lugar",
    "direccion": "Dirección",
    "categoria": "Categoría",
    "hasta": "Si es una muestra: sigue hasta",
    "descartar": "No publicarlo",
}
CAMPOS_SUMAR = {
    "link": "Link del post",
    "cuenta": "Cuenta de Instagram",
    "titulo": "Título (opcional)",
    "dia": "Día (opcional)",
    "hora": "Hora (opcional)",
    "lugar": "Lugar (opcional)",
    "direccion": "Dirección (opcional)",
    "categoria": "Categoría (opcional)",
}
CAMPOS_RELEER = {"id": "Borrador (no lo cambies)"}
SIN_RESPUESTA = "_No response_"


def _repo() -> str:
    return os.environ.get("GH_REPO") or REPO_POR_DEFECTO


# --- El link "✏️ corregir" -------------------------------------------------------------------------------------------


def valores_actuales(b: dict, ahora: datetime) -> dict[str, str]:
    """Lo que va a salir en el sitio de un borrador (con las correcciones), como texto para el formulario."""
    try:
        evento = ig.evento_de(b, ahora)
    except OSError:  # sin la lista de cuentas
        evento = None
    if evento:
        titulo, funcion, lugar = evento.titulo, evento.funciones[0], evento.lugar
        nombre, direccion, categoria = lugar.nombre, lugar.direccion or "", evento.categoria
        hasta = evento.hasta if evento.muestra else None
    else:  # descartado, o ya pasó: como lo dice el post
        titulo, funcion = b.get("titulo_aprobado") or b["titulo"], ig._funciones(b)[0]
        nombre, direccion, categoria = b["lugar"], b.get("direccion") or "", b.get("categoria") or ""
        hasta = date.fromisoformat(b["hasta"]) if b.get("muestra") and b.get("hasta") else None
    inicio = funcion.inicio.astimezone(MONTEVIDEO)
    return {
        "id": b["id"],
        "titulo": titulo.replace("*", ""),
        "dia": f"{inicio.day}/{inicio.month}",
        "hora": "" if funcion.sin_hora else f"{inicio:%H:%M}",
        "lugar": nombre,
        "direccion": direccion,
        "categoria": categoria,
        "hasta": f"{hasta.day}/{hasta.month}" if hasta else "",
    }


def link_para_corregir(b: dict, ahora: datetime) -> str:
    """El link al formulario: solo con el borrador. Lo que va a salir se ve en el título del formulario, y los campos
    quedan vacíos: GitHub vuelve a poner lo que trae el link en un campo cuando se lo edita (6/12/2026), así que
    completados no se podían cambiar."""
    v = valores_actuales(b, ahora)
    cuando = f"{v['dia']} {v['hora'] or 'sin hora'}"
    resumen = " · ".join(x for x in (ig.recortar(v["titulo"], 70), cuando, v["lugar"], v["categoria"]) if x)
    parametros = {"template": PLANTILLA_CORREGIR, "title": TITULO_CORREGIR + resumen, "id": v["id"]}
    return f"https://github.com/{_repo()}/issues/new?" + urlencode(parametros, quote_via=quote)


def link_para_releer(b: dict, ahora: datetime) -> str:
    """El link al formulario "Releer con GG": con el borrador y, en el título, lo que sale ahora."""
    v = valores_actuales(b, ahora)
    resumen = " · ".join(x for x in (ig.recortar(v["titulo"], 70), f"{v['dia']} {v['hora'] or 'sin hora'}") if x)
    parametros = {"template": PLANTILLA_RELEER, "title": TITULO_RELEER + resumen, "id": v["id"]}
    return f"https://github.com/{_repo()}/issues/new?" + urlencode(parametros, quote_via=quote)


def renglon_de_links(b: dict, ahora: datetime) -> str:
    """El renglón de los formularios de un borrador, en el aviso."""
    return f"  ✏️ [corregir]({link_para_corregir(b, ahora)}) · 🔁 [releer con GG]({link_para_releer(b, ahora)})"


def agregar_links(cuerpo: str, borradores: dict[str, dict], ahora: datetime) -> str:
    """El renglón "✏️ corregir · 🔁 releer con GG" de cada borrador de un aviso, al día: se agrega abajo del 🔗 si no
    está, y se rehace si es de una versión anterior (los primeros traían los campos completados, que GitHub no deja
    cambiar; los de antes del 18/12/2026 no tenían "releer")."""
    salida, actual, puesto = [], None, set()
    # Una edición a mano del 6/12/2026 dejó al final de los avisos abiertos un pie que no va: se saca.
    cuerpo = re.sub(r"\n+---\n_Generated by \[Claude Code\]\(https://claude\.ai/code\)_\s*$", "\n", cuerpo)
    # Esa edición también dejó los links "corregir" entre comillas de código (no se pueden tocar).
    cuerpo = re.sub(r"✏️ `+ (\[corregir\]\([^)\s]+\)) `+", r"✏️ \1", cuerpo)
    for linea in cuerpo.splitlines():
        if casilla := ig._RENGLON.match(linea):
            actual = casilla.group(3)
        if actual in borradores and "✏️" in linea and "[corregir](" in linea:
            if actual not in puesto:
                salida.append(renglon_de_links(borradores[actual], ahora))
                puesto.add(actual)
            continue
        salida.append(linea)
    # Los renglones sin link: abajo del 🔗.
    resultado, actual = [], None
    for linea in salida:
        if casilla := ig._RENGLON.match(linea):
            actual = casilla.group(3)
        resultado.append(linea)
        if actual in borradores and actual not in puesto and linea.lstrip().startswith("🔗"):
            resultado.append(renglon_de_links(borradores[actual], ahora))
            puesto.add(actual)
    return "\n".join(resultado) + ("\n" if cuerpo.endswith("\n") else "")


# --- Leer un formulario ----------------------------------------------------------------------------------------------


def leer_formulario(cuerpo: str, campos: dict[str, str]) -> dict[str, str]:
    """{"titulo": "…", …} de un cuerpo de issue armado por un formulario ("### Título\n\nvalor"). Vacío: ""."""
    por_titulo = {v: k for k, v in campos.items()}
    resultado = {k: "" for k in campos}
    partes = re.split(r"^###\s+(.+?)\s*$", cuerpo or "", flags=re.M)
    for titulo, valor in zip(partes[1::2], partes[2::2]):
        if (clave := por_titulo.get(titulo.strip())) is None:
            continue
        valor = valor.replace(PROCESADO, "").split("\n---\n")[0].strip()
        resultado[clave] = "" if valor == SIN_RESPUESTA else valor
    return resultado


def _tildado(valor: str) -> bool:
    return bool(re.search(r"\[[xX]\]", valor))


_DIA = re.compile(r"^\D*?(\d{1,2})\s*[/.\-]\s*(\d{1,2})(?:\s*[/.\-]\s*(\d{2,4}))?\s*$")
_HORA = re.compile(r"^\s*(\d{1,2})(?:\s*[:.h]\s*(\d{2}))?\s*(?:h|hs|hrs)?\s*$", re.I)


def leer_dia(texto: str, ahora: datetime) -> date:
    """"5/12", "05-12", "sáb 5/12" o "5/12/2026". Sin año: el próximo 5/12 (o uno de hace poco)."""
    if not (m := _DIA.match(texto.strip())):
        raise ValueError(f"no entiendo el día «{texto}» (escribilo así: 5/12)")
    dia, mes = int(m.group(1)), int(m.group(2))
    if m.group(3):
        anio = int(m.group(3))
        return date(anio + 2000 if anio < 100 else anio, mes, dia)
    fecha = date(ahora.year, mes, dia)
    return fecha if (fecha - ahora.date()).days >= -60 else date(ahora.year + 1, mes, dia)


def leer_hora(texto: str) -> tuple[int, int] | None:
    """"21:30", "21.30", "21 h" o "21". Vacío o "sin hora": None."""
    texto = texto.strip()
    if not texto or sin_tildes(texto).lower().startswith("sin"):
        return None
    if not (m := _HORA.match(texto)) or int(m.group(1)) > 23 or int(m.group(2) or 0) > 59:
        raise ValueError(f"no entiendo la hora «{texto}» (escribila así: 21:30, o dejala vacía si no tiene hora)")
    return int(m.group(1)), int(m.group(2) or 0)


def leer_categoria(texto: str) -> str:
    clave = sin_tildes(texto).strip().lower()
    if clave not in CATEGORIAS:
        raise ValueError(f"la categoría «{texto}» no existe; son: {', '.join(CATEGORIAS)}")
    return clave


def _inicio(dia: date, hora: tuple[int, int] | None) -> datetime:
    return datetime(dia.year, dia.month, dia.day, *(hora or (0, 0)), tzinfo=MONTEVIDEO)


def _igual(a: str, b: str) -> bool:
    return re.sub(r"\s+", " ", sin_tildes(a or "").strip().lower()) == re.sub(r"\s+", " ", sin_tildes(b or "").strip().lower())


def cambios_pedidos(campos: dict[str, str], b: dict, ahora: datetime) -> dict:
    """Lo que el formulario cambia de un borrador: solo lo distinto de lo que ya iba a salir (así, si el evento tiene
    varias fechas y no se toca el día, siguen todas)."""
    if _tildado(campos.get("descartar", "")):
        return {"descartar": True}
    antes = valores_actuales(b, ahora)
    cambios: dict = {}
    if campos["titulo"] and not _igual(campos["titulo"], antes["titulo"]):
        cambios["titulo"] = campos["titulo"].strip()
    # Un campo vacío no cambia nada. La hora se saca escribiendo "sin hora".
    dia = campos["dia"] if campos["dia"] and not _igual(campos["dia"], antes["dia"]) else ""
    hora_nueva = campos["hora"] if campos["hora"] and not _igual(campos["hora"], antes["hora"]) else ""
    if dia or hora_nueva:
        hora = leer_hora(hora_nueva or antes["hora"])
        cambios["inicio"] = _inicio(leer_dia(dia or antes["dia"], ahora), hora).isoformat()
        cambios["sin_hora"] = hora is None
    if campos["lugar"] and not _igual(campos["lugar"], antes["lugar"]):
        cambios["lugar"] = campos["lugar"].strip()
        # Otro lugar: la dirección que quedó en el formulario es la que vale (la de antes se borra si se vació).
        if campos["direccion"]:
            cambios["direccion"] = campos["direccion"].strip()
    elif campos["direccion"] and not _igual(campos["direccion"], antes["direccion"]):
        cambios["direccion"] = campos["direccion"].strip()
    if campos["categoria"] and not _igual(campos["categoria"], antes["categoria"]):
        cambios["categoria"] = leer_categoria(campos["categoria"])
    if campos["hasta"] and not _igual(campos["hasta"], antes["hasta"]):
        cambios["hasta"] = leer_dia(campos["hasta"], ahora).isoformat()
        cambios["muestra"] = True
    return cambios


def guardar_correccion(id_: str, cambios: dict) -> None:
    todas = ig.correcciones_del_formulario()
    anterior = dict(todas.get(id_, {}))
    if not cambios.get("descartar"):
        anterior.pop("descartar", None)  # se vuelve a corregir: se quiere publicar
    if "inicio" in cambios and not cambios.get("sin_hora"):
        anterior.pop("sin_hora", None)
    if "lugar" in cambios and "direccion" not in cambios:
        anterior.pop("direccion", None)  # la dirección de otro lugar ya no sirve
    todas[id_] = {**anterior, **cambios}
    ig.CORRECCIONES_FORMULARIO.parent.mkdir(parents=True, exist_ok=True)
    ig.CORRECCIONES_FORMULARIO.write_text(json.dumps(todas, ensure_ascii=False, indent=1), encoding="utf-8")


# --- GitHub ----------------------------------------------------------------------------------------------------------


def gh(*argumentos: str, entrada: str | None = None) -> str:
    return subprocess.run(["gh", *argumentos], check=True, capture_output=True, text=True, input=entrada).stdout


def comentar(numero: int, texto: str) -> None:
    gh("issue", "comment", str(numero), "--body-file", "-", entrada=texto + "\n\n---\n_La Gestoría (automático)_")


def reemplazar_renglon(cuerpo: str, id_: str, nuevo: str) -> str:
    """Cambia el renglón de un borrador en el cuerpo de un aviso (el de la casilla y los de abajo, hasta el próximo)."""
    lineas, salida, dentro = cuerpo.splitlines(), [], False
    for linea in lineas:
        casilla = ig._RENGLON.match(linea)
        if casilla and casilla.group(3) == id_:
            dentro = True
            salida.extend(nuevo.rstrip("\n").splitlines())
            continue
        if dentro and (casilla or not linea.strip() or re.match(r"\s*[-*]\s", linea)):
            dentro = False
        if not dentro:
            salida.append(linea)
    return "\n".join(salida) + ("\n" if cuerpo.endswith("\n") else "")


def renglon(b: dict, ahora: datetime, tildado: bool) -> str:
    try:
        catalogo = ig.lugares_conocidos()
    except Exception:  # sin los lugares: como lo dice el post
        catalogo = None
    texto = ig.renglon_del_borrador(b, ahora, catalogo)
    if not tildado:
        return texto + "  🚫 no se publica (marcado en el formulario)\n"
    return texto.replace("- [ ]", "- [x]", 1)


# --- Corregir --------------------------------------------------------------------------------------------------------


def todos_los_borradores() -> dict[str, dict]:
    return {**ig.cargar_borradores(), **ig.cargar_sueltos()}


def corregir(numero: int, cuerpo: str, ahora: datetime) -> str:
    """Procesa un formulario de corrección. Devuelve el comentario para el formulario; ValueError si algo no se entiende."""
    campos = leer_formulario(cuerpo, CAMPOS_CORREGIR)
    id_ = campos["id"].strip()
    if not (b := todos_los_borradores().get(id_)):
        raise ValueError(f"no encuentro el borrador «{id_}» (¿ya pasó?). El campo «{CAMPOS_CORREGIR['id']}» no se cambia.")
    cambios = cambios_pedidos(campos, b, ahora)
    if not cambios:
        return "No cambiaste nada, así que queda como estaba."
    guardar_correccion(id_, cambios)
    publicar = not cambios.get("descartar")
    nuevo = renglon(b, ahora, publicar)
    # El renglón del aviso se actualiza (y queda tildado, salvo que se haya descartado).
    for aviso in ig.avisos_en_github() or []:
        if f"ig:{id_}" in (aviso.get("body") or ""):
            gh("issue", "edit", str(aviso["number"]), "--body-file", "-",
               entrada=reemplazar_renglon(aviso["body"], id_, nuevo))
            break
    if not publicar:
        return f"Listo: **{b['titulo']}** no se publica."
    return f"Listo ✅ Así queda:\n\n{nuevo}\n{CUANDO_SALE}"


# --- Sumar un post ---------------------------------------------------------------------------------------------------

_CODIGO = re.compile(r"instagram\.com/(?:([\w.]+)/)?(?:p|reel|reels|tv)/([\w-]+)")


def usuario_de(cuenta: str, link: str, pagina: dict | None = None) -> str | None:
    """La cuenta escrita ("@bar", "bar", "instagram.com/bar"), la del link (algunos la traen) o la de la página."""
    if cuenta := cuenta.strip():
        cuenta = re.sub(r"^(https?://)?(www\.)?instagram\.com/", "", cuenta).strip("@/ ").split("/")[0].split("?")[0]
        return cuenta.lower() or None
    if (m := _CODIGO.search(link)) and m.group(1):
        return m.group(1).lower()
    if pagina is None:
        pagina = pagina_del_post(m.group(2)) if m else {}
    return pagina.get("usuario")


# La página pública del post dice de quién es: <meta property="og:url" content="https://www.instagram.com/bar/p/…/">.
_DE_LA_PAGINA = re.compile(r'og:url"\s+content="https://www\.instagram\.com/([\w.]+)/(?:p|reel|tv)/')
# La versión "para insertar en otra página" (/embed/captioned/) trae además el texto y el afiche. Es la que Instagram
# muestra sin pedir sesión, porque está hecha para que otros sitios la muestren (15/12/2026: desde GitHub Actions, la
# página común del post pedía iniciar sesión y la cuenta llegaba vacía).
_EMBED_USUARIO = re.compile(r'class="UsernameText"[^>]*>([\w.]+)<')
_EMBED_TEXTO = re.compile(r'class="Caption">\s*<a class="CaptionUsername"[^>]*>[^<]*</a>(.*?)</div>', re.DOTALL)
_EMBED_IMAGEN = re.compile(r'<img class="EmbeddedMediaImage"[^>]*?src="([^"]+)"')
# Desde un celu o una compu Instagram la muestra sin pedir sesión; desde servidores, a veces no.
NAVEGADOR = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) "
             "Version/18.0 Safari/605.1.15")


def _texto_del_html(html_: str) -> str:
    html_ = re.sub(r"<br\s*/?>", "\n", html_)
    return html.unescape(re.sub(r"<[^>]+>", "", html_)).strip()


def pagina_del_post(codigo: str) -> dict[str, str]:
    """De quién es el post y, si se puede, su texto y su afiche (usuario, texto, imagen), de las páginas públicas."""
    datos: dict[str, str] = {}
    with httpx.Client(timeout=20, headers={"User-Agent": NAVEGADOR, "Accept-Language": "es"}, follow_redirects=True,
                      transport=ig.TRANSPORTE) as http:
        for direccion in (f"https://www.instagram.com/p/{codigo}/embed/captioned/", f"https://www.instagram.com/p/{codigo}/"):
            try:
                pagina = http.get(direccion).text
            except httpx.HTTPError as error:
                log.warning("formularios: no se pudo abrir %s (%s)", direccion, error)
                continue
            if m := _EMBED_USUARIO.search(pagina) or _DE_LA_PAGINA.search(pagina):
                datos.setdefault("usuario", m.group(1).lower())
            if (m := _EMBED_TEXTO.search(pagina)) and (texto := _texto_del_html(m.group(1))):
                datos.setdefault("texto", texto)
            if m := _EMBED_IMAGEN.search(pagina):
                datos.setdefault("imagen", html.unescape(m.group(1)))
            if "usuario" in datos:
                break
    if not datos:
        log.warning("formularios: Instagram no mostró el post %s", codigo)
    return datos


def cuenta_desde_la_pagina(link: str) -> str | None:
    return pagina_del_post(m.group(2)).get("usuario") if (m := _CODIGO.search(link)) else None


def leer_post(usuario: str, codigo: str) -> tuple[dict, dict] | None:
    """El post (y el perfil) por la API de Meta, buscándolo entre los últimos de la cuenta. None si no está."""
    token = os.environ.get("INSTAGRAM_TOKEN", "").strip()
    if not token:
        raise RuntimeError("falta la clave INSTAGRAM_TOKEN")
    with httpx.Client(timeout=30, headers={"User-Agent": USER_AGENT, "Authorization": f"Bearer {token}"},
                      transport=ig.TRANSPORTE) as http:
        ig_id = ig.cuenta_de_la_gestoria(http, token)
        campos = (f"business_discovery.username({usuario}){{name,"
                  f"media.limit(30){{id,caption,media_type,media_url,permalink,timestamp}}}}")
        datos = http.get(f"{ig.GRAPH}/{ig_id}", params={"fields": campos}).json()
    if "error" in datos:
        raise ValueError(f"no pude leer la cuenta @{usuario} ({datos['error'].get('message')}). Si es una cuenta "
                         "personal, la API de Meta no la deja leer: completá día, hora y lugar a mano.")
    perfil = datos.get("business_discovery") or {}
    for post in (perfil.get("media") or {}).get("data") or []:
        if f"/{codigo}/" in (post.get("permalink") or "") + "/":
            return post, perfil
    return None


def _cuenta(usuario: str) -> dict:
    """La de la lista, si está; si no, una cuenta suelta (con OCR, y que no es un bar)."""
    for c in ig.cuentas():
        if c["usuario"] == usuario:
            return {**c, "ocr": True}
    return {"usuario": usuario, "ocr": True, "bar": False}


# Las categorías de GG que en la cartelera se llaman distinto.
_CATEGORIA_DE_GG = {"infancias": "infantil"}


def leer_con_gg(post: dict, cuenta: dict, perfil: dict, ahora: datetime, de_nuevo: bool = False) -> list[tuple[dict, dict]]:
    """Los borradores del post según GG (Google Gemini, ver cartelera/lector_ia.py), cada uno con lo que GG leyó de
    lugar, dirección y categoría (va como una corrección). Vacío si no hay clave, si GG no lo pudo leer o si dice que no
    es un evento: ahí siguen las reglas. Lo leído no se guarda en datos/instagram/ia.json (eso es de la corrida grande)."""
    if not lector_ia.clave():
        return []
    with httpx.Client(timeout=30, headers={"User-Agent": USER_AGENT}, follow_redirects=True,
                      transport=ig.TRANSPORTE) as imagenes:
        lector = lector_ia.Lector(imagenes, transport=ig.TRANSPORTE)
        if de_nuevo:  # "releer": aunque esté en datos/instagram/ia.json, se lee otra vez
            lector.antes = {}
        try:
            del_bar = ig.letras_comunes(cuenta.get("nombre") or perfil.get("name") or cuenta["usuario"])
            lectura = lector.leer(post, cuenta, del_bar)
        finally:
            if lector.http:
                lector.http.close()
    if not lectura or not lectura.get("es_evento"):
        return []
    publicado = datetime.fromisoformat(post["timestamp"].replace("+0000", "+00:00"))
    texto = post.get("caption") or ""
    leidos: dict[str, tuple[dict, dict]] = {}
    for actividad in lectura.get("actividades") or []:
        funciones = []
        for funcion in actividad.get("funciones") or []:
            try:
                dia = date.fromisoformat(funcion.get("dia") or "")
                hora = leer_hora(funcion.get("hora") or "")
            except ValueError:
                continue
            funciones.append((_inicio(dia, hora), hora is None))
        if not funciones or not (titulo := (actividad.get("titulo") or "").strip()):
            continue
        b = ig._un_borrador(cuenta, perfil, post, publicado, funciones, titulo, texto or titulo)
        if not ig.vigente(b, ahora) or b["id"] in leidos:  # ya pasó, u otra actividad del mismo día (va la primera)
            continue
        categoria = _CATEGORIA_DE_GG.get(actividad.get("categoria") or "", actividad.get("categoria") or "")
        extra = {"lugar": actividad.get("lugar") or "", "direccion": actividad.get("direccion") or "",
                 "categoria": categoria if categoria in CATEGORIAS else ""}
        leidos[b["id"]] = (b, extra)
    return list(leidos.values())


def sumar(numero: int, cuerpo: str, ahora: datetime) -> tuple[str, str]:
    """Procesa un formulario "Sumar un post". Devuelve (renglones para el cuerpo, comentario); ValueError si no se puede.

    El post se lee por la API de Meta si la cuenta es profesional; si no (o si no está entre los últimos), de la página
    pública del post. Primero lo lee GG (texto y afiche); si no hay GG o no encuentra nada, las reglas (con OCR)."""
    campos = leer_formulario(cuerpo, CAMPOS_SUMAR)
    link = campos["link"].strip()
    if not (m := _CODIGO.search(link)):
        raise ValueError(f"no reconozco el link «{link}» (tiene que ser de un post: instagram.com/p/…)")
    codigo, link = m.group(2), f"https://www.instagram.com/p/{m.group(2)}/"
    pagina = None if campos["cuenta"].strip() or m.group(1) else pagina_del_post(codigo)
    if not (usuario := usuario_de(campos["cuenta"], campos["link"], pagina)):
        raise ValueError("no pude averiguar de qué cuenta es el post (Instagram no me mostró la página). Escribí la "
                         "cuenta en el formulario.")
    cuenta = _cuenta(usuario)
    a_mano = {k: campos[k] for k in ("titulo", "dia", "hora", "lugar", "direccion", "categoria")}
    try:
        leido = leer_post(usuario, codigo)
        no_se_pudo = None
    except ValueError as error:  # una cuenta personal: la API no la lee
        leido, no_se_pudo = None, error
    if leido:
        post, perfil = leido
    else:
        if pagina is None:
            pagina = pagina_del_post(codigo)
        if not pagina.get("texto") and not pagina.get("imagen") and not a_mano["dia"]:
            raise no_se_pudo or ValueError("no encontré el post entre los últimos de la cuenta, ni Instagram me mostró "
                                           "la página. Completá el día (y la hora) en el formulario.")
        post = {"permalink": link, "caption": (pagina or {}).get("texto", ""), "timestamp": ahora.isoformat()}
        if (pagina or {}).get("imagen"):
            post |= {"media_type": "IMAGE", "media_url": pagina["imagen"]}
        perfil = {}
    extras: dict[str, dict] = {}
    borradores: list[dict] = []
    leyo_gg = False
    if post.get("caption") or post.get("media_url"):
        if de_gg := leer_con_gg(post, cuenta, perfil, ahora):
            borradores, extras, leyo_gg = [b for b, _ in de_gg], {b["id"]: e for b, e in de_gg}, True
        else:
            if ig.necesita_ocr(post, cuenta, ahora):
                with httpx.Client(timeout=30, headers={"User-Agent": USER_AGENT}, follow_redirects=True,
                                  transport=ig.TRANSPORTE) as imagenes:
                    if (afiche := ig.leer_afiche(imagenes, post, {})) is not None:
                        post = {**post, "texto_del_afiche": afiche}
            borradores = ig.borradores_del_post(post, cuenta, perfil, ahora)
    if not borradores:
        if not a_mano["dia"]:
            raise ValueError("leí el post pero no encuentro la fecha (o ya pasó). Completá el día (y la hora) en el "
                             "formulario: editalo y se vuelve a procesar.")
        hora = leer_hora(a_mano["hora"])
        inicio = _inicio(leer_dia(a_mano["dia"], ahora), hora)
        texto = post.get("caption") or ""
        titulo = a_mano["titulo"] or (ig.titulo_de(texto, perfil.get("name") or usuario) if texto else "")
        if not titulo:
            raise ValueError("no pude leer el post: completá también el título.")
        publicado = datetime.fromisoformat(post["timestamp"].replace("+0000", "+00:00"))
        borradores = [ig._un_borrador(cuenta, perfil, post, publicado, [(inicio, hora is None)], titulo, texto or titulo)]
        if a_mano["titulo"]:  # el título escrito a mano va tal cual (sin "cuenta: " adelante)
            borradores[0]["titulo"] = a_mano["titulo"].strip()
        a_mano = {**a_mano, "titulo": "", "dia": "", "hora": ""}  # ya están en el borrador
    sueltos = {i: s for i, s in ig.cargar_sueltos().items() if ig.vigente(s, ahora)}  # los que ya pasaron se van
    for b in borradores:
        b["suelto"] = True
        sueltos[b["id"]] = b
    ig.guardar_sueltos(sueltos)
    # Lo que leyó GG (lugar, dirección, categoría) y lo que se completó a mano mandan sobre las reglas, como una
    # corrección; lo escrito a mano, sobre todo.
    for b in borradores:
        pedido = {k: v for k, v in extras.get(b["id"], {}).items() if v}
        if a_mano["lugar"]:  # otro lugar a mano: la dirección de GG era la del lugar que leyó GG
            pedido.pop("direccion", None)
        pedido |= {k: v for k, v in a_mano.items() if v}
        if pedido:
            campos_b = {**valores_actuales(b, ahora), **pedido, "descartar": ""}
            if cambios := cambios_pedidos(campos_b, b, ahora):
                guardar_correccion(b["id"], cambios)
    renglones = "\n".join(renglon(b, ahora, True) for b in borradores)
    cuantos = "un evento" if len(borradores) == 1 else f"{len(borradores)} eventos"
    comentario = (f"Listo ✅ Sumé {cuantos}, ya aprobado{'s' if len(borradores) > 1 else ''}"
                  f"{' (lo leyó GG)' if leyo_gg else ''}: quedó arriba, en el cuerpo de este issue. Si algo está mal, "
                  f"tocá ✏️ corregir; si no va, sacale el tilde.\n\n{CUANDO_SALE}")
    return renglones, comentario


# --- Releer un borrador con GG ---------------------------------------------------------------------------------------


def post_del_borrador(b: dict) -> dict:
    """El post de un borrador, como lo da la API de Meta, para que GG lo vuelva a leer (texto y afiche)."""
    post = {"permalink": b["url"], "caption": b.get("texto") or "", "timestamp": b.get("publicado") or ""}
    if b.get("imagen"):
        post |= {"media_type": "IMAGE", "media_url": b["imagen"]}
    return post


def lugar_de_gg(extra: dict, b: dict) -> dict:
    """El lugar que leyó GG, solo si es otro lugar que se puede ubicar. Si es el mismo del borrador o el de la cuenta
    con otras palabras ("Andorra" por "Bar Andorra"), no cambia: cambiarlo le sacaría la dirección. Y un lugar nuevo
    sin dirección, que no está en la lista, tampoco (quedaría sin ubicación)."""
    lugar = (extra.get("lugar") or "").strip()
    if not lugar:
        return {**extra, "lugar": "", "direccion": ""}  # una dirección sola suele ser la del mismo lugar
    clave, actual = sin_tildes(lugar).lower(), sin_tildes(b.get("lugar") or "").lower()
    propio = ig.cuenta_del_lugar(lugar)
    if actual and (clave in actual or actual in clave) or (propio and propio["usuario"] == b.get("usuario")):
        return {**extra, "lugar": "", "direccion": ""}
    if not extra.get("direccion") and not propio:
        return {**extra, "lugar": "", "direccion": ""}
    return extra


def releer(numero: int, cuerpo: str, ahora: datetime) -> str:
    """Procesa un formulario "Releer con GG": lo que GG lee del post queda como corrección del borrador. Devuelve el
    comentario para el formulario; ValueError si no se puede."""
    id_ = leer_formulario(cuerpo, CAMPOS_RELEER)["id"].strip()
    if not (b := todos_los_borradores().get(id_)):
        raise ValueError(f"no encuentro el borrador «{id_}» (¿ya pasó?). El campo «{CAMPOS_RELEER['id']}» no se cambia.")
    if not lector_ia.clave():
        raise ValueError("falta la clave de GG (el secreto GEMINI_API_KEY del repo).")
    if not b.get("publicado"):
        raise ValueError("este borrador no tiene la fecha del post: corregilo con ✏️.")
    cuenta = _cuenta(b["usuario"]) if b.get("usuario") else {"usuario": "", "bar": False}
    leidos = leer_con_gg(post_del_borrador(b), cuenta, {}, ahora, de_nuevo=True)
    if not leidos:
        raise ValueError("GG no encontró en el post un evento por venir (o no lo pudo leer). Si no va, sacale el tilde; "
                         "si va, corregilo con ✏️.")
    dia = ig._funciones(b)[0].inicio.date()
    # La actividad de ese día; si GG lee una sola, esa (aunque diga otro día: puede que las reglas le erraran al día).
    elegido = next(((n, e) for n, e in leidos if ig._funciones(n)[0].inicio.date() == dia), None)
    if not elegido and len(leidos) == 1:
        elegido = leidos[0]
    if not elegido:
        dias = ", ".join(f"{ig._funciones(n)[0].inicio:%d/%m}" for n, _ in leidos)
        raise ValueError(f"GG lee varias actividades en el post ({dias}) y ninguna el {dia:%d/%m}. Corregilo con ✏️.")
    nuevo, extra = elegido
    extra = lugar_de_gg(extra, b)
    # Lo que leyó GG, como si se hubiera escrito en ✏️ corregir (vacío = no cambia). No con valores_actuales(nuevo): ese
    # ya trae las correcciones anteriores del borrador (mismo id), y GG tiene que poder cambiarlas.
    funciones = ig._funciones(nuevo)
    inicio = funciones[0].inicio.astimezone(MONTEVIDEO)
    campos = {k: "" for k in CAMPOS_CORREGIR} | {k: v for k, v in extra.items() if v}
    campos |= {"titulo": nuevo["titulo"], "dia": f"{inicio.day}/{inicio.month}",
               "hora": "sin hora" if funciones[0].sin_hora else f"{inicio:%H:%M}"}
    # Varias funciones iguales a las del borrador: quedan todas (cambiar día u hora deja una sola).
    if [(f.inicio, f.sin_hora) for f in funciones] == [(f.inicio, f.sin_hora) for f in ig._funciones(b)]:
        campos["dia"] = campos["hora"] = ""
    cambios = cambios_pedidos(campos, b, ahora)
    if not cambios:
        return "GG leyó lo mismo que ya iba a salir, así que queda como estaba."
    guardar_correccion(id_, cambios)
    nuevo_renglon = renglon(b, ahora, True)
    for aviso in ig.avisos_en_github() or []:
        if f"ig:{id_}" in (aviso.get("body") or ""):
            gh("issue", "edit", str(aviso["number"]), "--body-file", "-",
               entrada=reemplazar_renglon(aviso["body"], id_, nuevo_renglon))
            break
    return f"Listo ✅ GG lo leyó así:\n\n{nuevo_renglon}\nSi algo quedó mal, tocá ✏️ corregir. {CUANDO_SALE}"


# --- El workflow -----------------------------------------------------------------------------------------------------


def tipo(issue: dict) -> str | None:
    etiquetas = {e.get("name") for e in issue.get("labels") or []}
    titulo = issue.get("title") or ""
    if ETIQUETA_CORREGIR in etiquetas or titulo.startswith(TITULO_CORREGIR):
        return "corregir"
    if ETIQUETA_SUMAR in etiquetas or titulo.startswith(TITULO_SUMAR):
        return "sumar"
    if ETIQUETA_RELEER in etiquetas or titulo.startswith(TITULO_RELEER):
        return "releer"
    return None


def crear_etiquetas() -> None:
    """Las etiquetas de los formularios (las plantillas las ponen solo si ya existen)."""
    for nombre, color, descripcion in ((ETIQUETA_CORREGIR, "C5DEF5", "Correcciones de borradores de Instagram"),
                                       (ETIQUETA_RELEER, "D4C5F9", "Borradores de Instagram para que GG los vuelva a leer"),
                                       (ETIQUETA_SUMAR, "E4A94A", "Posts de Instagram sueltos para sumar")):
        subprocess.run(["gh", "label", "create", nombre, "--color", color, "--force", "--description", descripcion],
                       check=False, capture_output=True)


def procesar(evento: dict, ahora: datetime | None = None) -> str | None:
    """Lo que hace el workflow con un issue abierto o editado. Devuelve qué se hizo (para el registro)."""
    ahora = ahora or datetime.now(MONTEVIDEO)
    issue = evento.get("issue") or {}
    numero, cuerpo = issue.get("number"), issue.get("body") or ""
    duena = (evento.get("repository") or {}).get("owner", {}).get("login")
    if PROCESADO in cuerpo or (issue.get("user") or {}).get("login") != duena or not (cual := tipo(issue)):
        return None
    crear_etiquetas()
    try:
        if cual in ("corregir", "releer"):
            comentario = (corregir if cual == "corregir" else releer)(numero, cuerpo, ahora)
            etiqueta = ETIQUETA_CORREGIR if cual == "corregir" else ETIQUETA_RELEER
            gh("issue", "edit", str(numero), "--add-label", etiqueta, "--body-file", "-", entrada=cuerpo + "\n" + PROCESADO)
            comentar(numero, comentario)
            gh("issue", "close", str(numero))
        else:
            renglones, comentario = sumar(numero, cuerpo, ahora)
            # El formulario pasa a ser un aviso más: con la etiqueta, sus casillas cuentan (ver leer_casillas).
            gh("issue", "edit", str(numero), "--add-label", f"{ETIQUETA_SUMAR},{ig.ETIQUETA}", "--body-file", "-",
               entrada=f"{cuerpo}\n\n---\n\n{renglones}\n{PROCESADO}")
            comentar(numero, comentario)
            gh("issue", "close", str(numero))
        return f"{cual} #{numero}: ok"
    except (ValueError, RuntimeError, tomllib.TOMLDecodeError) as error:
        comentar(numero, f"⚠️ No pude hacerlo: {error}\n\nEditá el formulario (el primer mensaje) y se vuelve a procesar.")
        return f"{cual} #{numero}: {error}"
