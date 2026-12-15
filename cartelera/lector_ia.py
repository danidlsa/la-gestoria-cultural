"""Una segunda lectura de los posts de Instagram, con IA (Gemini, plan gratis): EN PRUEBA.

Solo lee: del texto del post y su afiche saca el nombre de lo que pasa, el día, la hora y el lugar, como un OCR que
entiende la oración. No elige ni ordena nada: qué entra en la cartelera lo sigue decidiendo Daniela con las casillas
del aviso, y lo que sale en el sitio sigue saliendo de las reglas (cartelera/scrapers/instagram_bares.py).

Durante la prueba, lo leído solo se muestra en el aviso, debajo de cada borrador ("GG: …", por Google Gemini; el aviso
no dice "IA"), con ⚠️ cuando no coincide con las reglas en el día o la hora. Así se puede comparar antes de decidir si se usa para armar los
borradores.

- Sin la clave GEMINI_API_KEY no hace nada (y no frena la corrida).
- Cada post se lee una sola vez: lo leído queda en datos/instagram/ia.json, por id del post.
- Como mucho MAXIMO_POR_CORRIDA posts por corrida, para no pasarse del límite gratis; si Google corta (429), lo que
  falta se lee en la corrida siguiente.
- El modelo se puede elegir con la variable GEMINI_MODELO; si no, el primer "flash-lite" que ofrezca la API.
"""

import base64
import json
import logging
import os
from datetime import datetime
from pathlib import Path

import httpx

log = logging.getLogger(__name__)

API = "https://generativelanguage.googleapis.com/v1beta"
LEIDOS = Path("datos/instagram/ia.json")
MAXIMO_POR_CORRIDA = 40
CATEGORIAS = ["musica", "teatro", "danza", "cine", "exposicion", "charla", "taller", "feria", "fiesta", "tour",
              "infancias", "festival", "otros"]

INSTRUCCIONES = """Sos un lector de posts de Instagram de bares, librerías, salas y espacios culturales de Montevideo.
Tu única tarea es copiar datos del post a un formulario: no opines, no recomiendes, no resumas ni inventes nada.

Del texto (y del afiche, si hay imagen), sacá cada actividad abierta al público que anuncia el post:
- titulo: el nombre de la actividad o de quien se presenta, corto (hasta 70 caracteres), con las palabras del post.
  Sin la fecha, la hora, el precio ni el nombre del lugar. No uses frases como "Los esperamos" o "Este viernes".
- funciones: cada día (AAAA-MM-DD) con su hora de inicio (HH:MM, 24 h) o null si el post no la dice.
  Las fechas sin año son las próximas a la fecha de publicación. "De 9 a 18 h" empieza a las 09:00.
- lugar: el nombre del lugar donde pasa, si el post lo dice; si no, null (se asume el de la cuenta).
- direccion: calle y número o esquina, si el post la dice; si no, null.
- categoria: una de la lista.
Si el post no anuncia ninguna actividad con fecha (horarios de atención, cierres por fiestas, sorteos, trámites,
promociones, menús, avisos de la institución), devolvé es_evento = false, actividades vacía y el motivo en pocas
palabras."""

ESQUEMA = {
    "type": "OBJECT",
    "properties": {
        "es_evento": {"type": "BOOLEAN"},
        "motivo": {"type": "STRING", "nullable": True},
        "actividades": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "titulo": {"type": "STRING"},
                    "funciones": {
                        "type": "ARRAY",
                        "items": {
                            "type": "OBJECT",
                            "properties": {"dia": {"type": "STRING"}, "hora": {"type": "STRING", "nullable": True}},
                            "required": ["dia"],
                        },
                    },
                    "lugar": {"type": "STRING", "nullable": True},
                    "direccion": {"type": "STRING", "nullable": True},
                    "categoria": {"type": "STRING", "enum": CATEGORIAS},
                },
                "required": ["titulo", "funciones", "categoria"],
            },
        },
    },
    "required": ["es_evento", "actividades"],
}


def clave() -> str:
    return os.environ.get("GEMINI_API_KEY", "").strip()


def cargar() -> dict[str, dict]:
    try:
        return json.loads(LEIDOS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def guardar(leidos: dict[str, dict]) -> None:
    LEIDOS.parent.mkdir(parents=True, exist_ok=True)
    LEIDOS.write_text(json.dumps(leidos, ensure_ascii=False, indent=1), encoding="utf-8")


def elegir_modelo(http: httpx.Client) -> str | None:
    """El modelo de la variable GEMINI_MODELO o, si no hay, el primer "flash-lite" estable que ofrezca la API."""
    if elegido := os.environ.get("GEMINI_MODELO", "").strip():
        return elegido
    respuesta = http.get(f"{API}/models", params={"pageSize": 200})
    respuesta.raise_for_status()
    nombres = [m["name"].removeprefix("models/") for m in respuesta.json().get("models", [])
               if "generateContent" in m.get("supportedGenerationMethods", [])]
    for preferido in (n for n in nombres if "flash-lite" in n and "preview" not in n and "exp" not in n):
        return preferido
    return next((n for n in nombres if "flash" in n), None)


class Lector:
    """Lee posts con Gemini mientras haya clave, cupo en la corrida y Google no corte."""

    def __init__(self, imagenes: httpx.Client, transport: httpx.BaseTransport | None = None):
        self.imagenes = imagenes
        self.antes = cargar()
        self.ahora: dict[str, dict] = {}
        self.leidos_en_la_corrida = 0
        self.cortado = not clave()
        self.http = httpx.Client(timeout=60, headers={"x-goog-api-key": clave()}, transport=transport) if clave() else None
        self.modelo = None
        if self.http:
            try:
                self.modelo = elegir_modelo(self.http)
            except httpx.HTTPError as error:
                log.warning("lector IA: no se pudo elegir el modelo (%s)", error)
            if not self.modelo:
                self.cortado = True
            else:
                log.info("lector IA: modelo %s", self.modelo)

    def leer(self, post: dict, cuenta: dict, del_bar: str) -> dict | None:
        """Lo que la IA lee en el post (de lo ya leído, si estaba), o None si no se pudo leer en esta corrida."""
        clave_post = post.get("id") or post.get("permalink") or ""
        if clave_post in self.antes:
            self.ahora[clave_post] = self.antes[clave_post]
            return self.antes[clave_post]
        if self.cortado or self.leidos_en_la_corrida >= MAXIMO_POR_CORRIDA:
            return None
        self.leidos_en_la_corrida += 1
        try:
            lectura = self._pedir(post, cuenta, del_bar)
        except httpx.HTTPStatusError as error:
            if error.response.status_code in (429, 403):
                log.warning("lector IA: Google cortó (%s); lo que falta va en la corrida siguiente",
                            error.response.status_code)
                self.cortado = True
            else:
                log.warning("lector IA: %s no se pudo leer (%s)", post.get("permalink"), error)
            return None
        except (httpx.HTTPError, ValueError, KeyError, IndexError) as error:
            log.warning("lector IA: %s no se pudo leer (%s)", post.get("permalink"), error)
            return None
        lectura["modelo"] = self.modelo
        self.ahora[clave_post] = lectura
        return lectura

    def _pedir(self, post: dict, cuenta: dict, del_bar: str) -> dict:
        publicado = datetime.fromisoformat(post["timestamp"].replace("+0000", "+00:00"))
        datos = (f"Cuenta: {del_bar} (@{cuenta['usuario']})"
                 + (f", dirección de la cuenta: {cuenta['direccion']}" if cuenta.get("direccion") else "")
                 + f"\nPublicado: {publicado:%Y-%m-%d}\n\nTexto del post:\n{post.get('caption') or ''}")
        partes: list[dict] = [{"text": datos}]
        if post.get("media_url") and post.get("media_type") in ("IMAGE", "CAROUSEL_ALBUM"):
            try:
                imagen = self.imagenes.get(post["media_url"]).raise_for_status()
                partes.append({"inline_data": {"mime_type": imagen.headers.get("content-type", "image/jpeg").split(";")[0],
                                               "data": base64.b64encode(imagen.content).decode()}})
            except httpx.HTTPError:
                pass  # sin afiche, con el texto solo
        cuerpo = {
            "system_instruction": {"parts": [{"text": INSTRUCCIONES}]},
            "contents": [{"role": "user", "parts": partes}],
            "generationConfig": {"temperature": 0, "responseMimeType": "application/json", "responseSchema": ESQUEMA},
        }
        respuesta = self.http.post(f"{API}/models/{self.modelo}:generateContent", json=cuerpo)
        respuesta.raise_for_status()
        texto = respuesta.json()["candidates"][0]["content"]["parts"][0]["text"]
        return json.loads(texto)

    def cerrar(self) -> None:
        """Guarda lo leído (solo de los posts que siguen en los últimos de cada cuenta) y cierra la conexión."""
        if self.http:
            guardar(self.ahora)
            self.http.close()
        if self.leidos_en_la_corrida:
            log.info("lector IA: %s posts leídos en esta corrida", self.leidos_en_la_corrida)


def para_el_borrador(lectura: dict | None, dia: str) -> dict | None:
    """Lo que la IA leyó para el día de un borrador (AAAA-MM-DD): la actividad de ese día, o que no la encontró."""
    if not lectura:
        return None
    if not lectura.get("es_evento"):
        return {"es_evento": False, "motivo": lectura.get("motivo")}
    for actividad in lectura.get("actividades") or []:
        if any(f.get("dia") == dia for f in actividad.get("funciones") or []):
            return {"es_evento": True, **actividad}
    return {"es_evento": True, "sin_ese_dia": True,
            "dias": sorted({f.get("dia") for a in lectura.get("actividades") or [] for f in a.get("funciones") or []})}
