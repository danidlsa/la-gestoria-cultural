"""La grilla de una feria publicada en placas de Instagram (Ideas+: "Semana 1", "Semana 2"…), leída con OCR.

Las placas de Ideas+ son una columna de cajas naranjas, una por noche, con el nombre en blanco y el día al costado
("Fernando Cabrera  MAR 08"). Acá se busca cada caja, se pasa a blanco y negro y se lee con tesseract (sin IA, como
el resto del sitio). El OCR se equivoca con los números chicos, así que la fecha de cada caja sale del orden: las cajas
son noches seguidas, y el número de la primera se decide por mayoría entre los que se leyeron bien.

Lo leído nunca se publica solo: `diferencias` lo compara con la grilla cargada (config/ferias_navidenas.toml) y lo
que cambia (un nombre distinto, una noche nueva, una que ya no está) va a un aviso de GitHub con casillas, como los
borradores de Instagram. Lo tildado se suma en la corrida siguiente.
"""

import io
import logging
import re
import shutil
import subprocess
import tempfile
from collections import Counter
from datetime import date, timedelta

from PIL import Image, ImageChops
from rapidfuzz import fuzz

from cartelera.geo import sin_tildes

log = logging.getLogger(__name__)

DIAS = ("LUN", "MAR", "MIE", "JUE", "VIE", "SAB", "DOM")
PARECIDO = 85  # de 100: por debajo, el nombre leído es otro (y no un error de lectura del mismo)
_HORA = re.compile(r"[-–·:.]?\s*\b(\d{1,2})[:.](\d{2})\s*(?:h|hs)?\b")
_NUMERO = str.maketrans("UOolIi|", "0001111")


def hay_ocr() -> bool:
    return shutil.which("tesseract") is not None


# --- Las cajas ----------------------------------------------------------------------------------------------------


def _mascara_naranja(img: Image.Image) -> Image.Image:
    r, g, b = img.split()
    rojo = r.point(lambda v: 255 if v > 190 else 0)
    verde = g.point(lambda v: 255 if 100 < v < 185 else 0)
    azul = b.point(lambda v: 255 if v < 120 else 0)
    return ImageChops.multiply(ImageChops.multiply(rojo, verde), azul)


def _tramos(valores: list[float], umbral: float, minimo: int) -> list[tuple[int, int]]:
    tramos, inicio = [], None
    for i, v in enumerate([*valores, 0]):
        if v > umbral and inicio is None:
            inicio = i
        elif v <= umbral and inicio is not None:
            if i - inicio >= minimo:
                tramos.append((inicio, i))
            inicio = None
    return tramos


def cajas(img: Image.Image) -> list[tuple[int, int, int, int]]:
    """Las cajas naranjas llenas, de arriba abajo (x0, y0, x1, y1). El texto naranja suelto no cuenta."""
    img = img.convert("RGB")
    mascara = _mascara_naranja(img)
    ancho, alto = mascara.size
    filas = list(mascara.resize((1, alto), Image.BOX).tobytes())  # promedio de cada renglón: 0 a 255
    encontradas = []
    for y0, y1 in _tramos(filas, 255 * 0.08, max(12, alto // 80)):
        columnas = list(mascara.crop((0, y0, ancho, y1)).resize((ancho, 1), Image.BOX).tobytes())
        tramos = _tramos(columnas, 255 * 0.3, ancho // 20)
        if not tramos:
            continue
        x0, x1 = tramos[0][0], tramos[-1][1]
        relleno = sum(mascara.crop((x0, y0, x1, y1)).resize((1, 1), Image.BOX).tobytes()) / 255
        if relleno > 0.55:  # una caja llena; las letras naranjas sueltas ("Nos vemos de nochecita") dan mucho menos
            encontradas.append((x0, y0, x1, y1))
    return encontradas


def _texto_de_la_caja(img: Image.Image, caja: tuple[int, int, int, int]) -> str:
    x0, y0, x1, y1 = caja
    recorte = img.convert("RGB").crop(caja)
    r, g, b = recorte.split()
    minimo = ImageChops.darker(ImageChops.darker(r, g), b)
    letras = minimo.point(lambda v: 0 if v > 185 else 255)  # lo blanco (el texto) en negro sobre blanco
    # Las esquinas redondeadas dejan blanco en el borde: se tapa un margen.
    margen = max(6, (y1 - y0) // 6)
    limpio = Image.new("L", letras.size, 255)
    limpio.paste(letras.crop((margen, margen, letras.width - margen, letras.height - margen)), (margen, margen))
    limpio = limpio.resize((limpio.width * 3, limpio.height * 3), Image.LANCZOS)
    with tempfile.NamedTemporaryFile(suffix=".png") as archivo:
        limpio.save(archivo.name)
        salida = subprocess.run(["tesseract", archivo.name, "-", "-l", "spa", "--psm", "6"],
                                capture_output=True, text=True, timeout=60)
    return salida.stdout


# --- El texto de cada caja ----------------------------------------------------------------------------------------


def _es_numero(token: str) -> int | None:
    limpio = token.strip(".,;:|/!'\"“”*()").translate(_NUMERO)
    return int(limpio) if re.fullmatch(r"\d{1,2}", limpio) and 1 <= int(limpio) <= 31 else None


_UNION = {"y", "a", "e", "o", "u", "de", "del", "la", "las", "el", "los", "en", "su", "sus", "con", "por", "al"}
_ES_HORA = re.compile(r"^[-–·:.]?\d{1,2}[:.]\d{2}(h|hs)?$")


def _es_basura(token: str, al_principio: bool = False, siguiente: str = "") -> bool:
    """Lo que el OCR saca del día de la semana o del borde: "MAR", "ms", "von", "U6", "**"."""
    if _ES_HORA.match(token) or token.startswith("("):
        return False
    pelado = token.strip(".,;:|/!'\"“”*()-–")
    if not pelado or sin_tildes(pelado).upper() in DIAS:
        return True
    if not pelado.isalpha():
        return True
    if len(pelado) > 3 or not pelado.islower():
        return False
    # Al principio, una palabra chica en minúscula puede ser la que sigue el nombre ("y Popo Romano"): es basura solo
    # si no es una de esas y lo que sigue arranca con mayúscula ("pom Juli Taramasso").
    if al_principio:
        return pelado not in _UNION and siguiente[:1].isupper()
    return True


def renglones(texto: str) -> tuple[list[tuple[str, str | None]], int | None]:
    """De lo que leyó el OCR en una caja: los espectáculos (título y hora, si la dice) y el número del día."""
    numero, shows = None, []
    for renglon in texto.splitlines():
        tokens = renglon.split()
        # El número y el día van a un costado: se pelan las puntas.
        while tokens and (_es_numero(tokens[0]) is not None
                          or _es_basura(tokens[0], True, tokens[1] if len(tokens) > 1 else "")):
            numero = _es_numero(tokens.pop(0)) or numero
        while tokens and (_es_numero(tokens[-1]) is not None or _es_basura(tokens[-1])):
            numero = _es_numero(tokens.pop()) or numero
        # El número pegado al final ("Avispa01").
        if tokens and (pegado := re.fullmatch(r"(.*[a-záéíóúñ])(\d{2})", tokens[-1])):
            tokens[-1], numero = pegado.group(1), int(pegado.group(2))
        linea = " ".join(tokens).strip(" -–·:")
        if len(re.sub(r"[^A-Za-zÁÉÍÓÚÑáéíóúñ]", "", linea)) < 3:
            continue
        # "PRESENTA LBR": lo chico de abajo de algunos nombres, que el OCR lee mal ("PRESESTA A. TER EDICIONES").
        if shows and linea.isupper() and len(re.sub(r"\W", "", linea)) >= 5:
            continue
        hora = _HORA.search(linea)
        if hora:
            titulo = linea[:hora.start()].strip(" -–·:")
            shows.append((titulo, f"{int(hora.group(1)):02d}:{hora.group(2)}"))
        elif shows and shows[-1][1] is None and (linea.split()[0].lower() in _UNION or linea[:1] == "("):
            shows[-1] = (f"{shows[-1][0]} {linea}", None)  # sigue el nombre ("Pedro Dalton / y Nacho Echeverría")
        else:
            shows.append((linea, None))
    return [(t, h) for t, h in shows if t], numero


def leer_placa(contenido: bytes) -> list[dict]:
    """Las cajas de una placa, en orden: [{"indice", "numero", "shows": [(titulo, hora)]}]."""
    img = Image.open(io.BytesIO(contenido))
    leidas = []
    for i, caja in enumerate(cajas(img)):
        shows, numero = renglones(_texto_de_la_caja(img, caja))
        if shows:
            leidas.append({"indice": i, "numero": numero, "shows": shows})
    return leidas


def con_fechas(leidas: list[dict], desde: date, hasta: date) -> list[dict]:
    """Cada caja con su fecha. Son noches seguidas: el día de la primera sale por mayoría de los números leídos."""
    votos = Counter(c["numero"] - posicion for posicion, c in enumerate(leidas) if c["numero"])
    if not votos:
        return []
    primero, apoyo = votos.most_common(1)[0]
    if apoyo < min(2, len(leidas)):
        return []
    dia = next((desde + timedelta(days=n) for n in range((hasta - desde).days + 1)
                if (desde + timedelta(days=n)).day == primero), None)
    if dia is None:
        return []
    resultado = []
    for posicion, caja in enumerate(leidas):
        fecha = dia + timedelta(days=posicion)
        if fecha > hasta:
            break
        for titulo, hora in caja["shows"]:
            resultado.append({"fecha": fecha, "titulo": titulo, "hora": hora})
    return resultado


# --- Qué cambió ---------------------------------------------------------------------------------------------------


def _clave(texto: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", sin_tildes(texto).lower()).strip()


def diferencias(leidos: list[dict], cargados: list[dict]) -> list[dict]:
    """Lo leído que no coincide con la grilla cargada, por fecha.

    Devuelve cambios {"tipo": "nuevo" | "cambia" | "sale", "fecha", "titulo", "antes"}. Un nombre parecido al cargado
    (un error de lectura: "Romeo Taddeli") no es un cambio. Solo se miran las fechas que trae la placa: una placa de
    la semana 1 no dice nada de la semana 2.
    """
    cambios = []
    fechas = sorted({s["fecha"] for s in leidos})
    for fecha in fechas:
        del_dia = [s for s in cargados if s["fecha"] == fecha and not s.get("quitar")]
        leidos_dia = [s for s in leidos if s["fecha"] == fecha]
        usados = set()
        for leido in leidos_dia:
            parecido = max(((fuzz.token_set_ratio(_clave(leido["titulo"]), _clave(c["titulo"])), i)
                            for i, c in enumerate(del_dia) if i not in usados), default=(0, None))
            if parecido[0] >= PARECIDO:
                usados.add(parecido[1])
                continue
            libres = [i for i in range(len(del_dia)) if i not in usados]
            if libres and len(leidos_dia) == len(del_dia):
                # La misma cantidad de shows esa noche: es el mismo lugar en la grilla con otro nombre.
                usados.add(libres[0])
                cambios.append({"tipo": "cambia", "fecha": fecha, "titulo": leido["titulo"], "hora": leido.get("hora"),
                                "antes": del_dia[libres[0]]["titulo"]})
            else:
                cambios.append({"tipo": "nuevo", "fecha": fecha, "titulo": leido["titulo"], "hora": leido.get("hora")})
        for i, cargado in enumerate(del_dia):
            if i not in usados:
                cambios.append({"tipo": "sale", "fecha": fecha, "titulo": cargado["titulo"], "hora": cargado.get("hora")})
    # Una noche que ya no está en la placa (la semana pasó a ser del 1 al 6 y el 7 quedó afuera): si la placa cubre
    # las noches de antes y de después pero no esa, se avisa que sale.
    if fechas:
        for cargado in cargados:
            if (not cargado.get("quitar") and fechas[0] < cargado["fecha"] < fechas[-1]
                    and cargado["fecha"] not in fechas):
                cambios.append({"tipo": "sale", "fecha": cargado["fecha"], "titulo": cargado["titulo"],
                                "hora": cargado.get("hora")})
    return cambios


def id_del_cambio(feria: str, cambio: dict) -> str:
    """Un id estable para la casilla del aviso: la feria, la fecha, el tipo y el nombre."""
    nombre = _clave(cambio["titulo"]).replace(" ", "-")[:40]
    return f"{feria}-{cambio['fecha']:%m%d}-{cambio['tipo']}-{nombre}"
