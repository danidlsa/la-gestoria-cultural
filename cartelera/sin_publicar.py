"""Los eventos de "Agregá tu evento" que ya están aprobados pero no salen en el sitio, y el aviso en GitHub.

Pedido de Daniela (18/12/2026): un evento aprobado en la planilla que no se publica tiene que avisar, no quedar
escondido en el log. Pasa por dos lados:
- la fuente `propuestos` lo deja afuera porque le falta algo (la sala, un link que sea link, una fecha que se entienda):
  queda en los errores de datos/fuentes/propuestos.json, con el motivo;
- la fuente lo lee bien, pero `unificar` no lo publica (sin ubicación, fuera de Montevideo): está en
  datos/fuentes/propuestos.json y no en datos/eventos.json.

Igual que el aviso de eventos sin ubicación: un solo issue que se va actualizando; cuando aparece un evento nuevo, se
comenta (y GitHub manda el correo); cuando no queda ninguno, se cierra.
"""

import json
import logging
import os
import re
import subprocess
from datetime import datetime
from pathlib import Path

from cartelera.geo import sin_tildes
from cartelera.scrapers.propuestos import SIN_PUBLICAR

FUENTE = Path("datos/fuentes/propuestos.json")
EVENTOS = Path("datos/eventos.json")
ETIQUETA = "agrega-tu-evento"
MARGEN = 3  # horas: lo que empezó hace un rato todavía cuenta
log = logging.getLogger(__name__)


def _leer(ruta: Path) -> dict:
    try:
        return json.loads(ruta.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {}


def sin_publicar(fuente: dict, eventos: dict, ahora: datetime) -> list[dict]:
    """[{titulo, motivo}] de los aprobados que no están en el sitio."""
    items = []
    for error in fuente.get("errores", []):
        if SIN_PUBLICAR in error:
            titulo, motivo = error.split(SIN_PUBLICAR, 1)
            items.append({"titulo": titulo.strip(), "motivo": motivo})
    publicados = {f.get("id_externo") for e in eventos.get("eventos", []) for f in e.get("fuentes", [])
                  if f.get("fuente") == "propuestos"}
    for e in fuente.get("eventos", []):
        proximas = [f for f in e.get("funciones", [])
                    if (datetime.fromisoformat(f["inicio"]) - ahora).total_seconds() > -MARGEN * 3600]
        if e.get("id_externo") in publicados or not proximas or not eventos:
            continue
        lugar = (e.get("lugar") or {}).get("nombre") or "?"
        items.append({"titulo": e.get("titulo", "?"),
                      "motivo": f"la cartelera no lo publicó al unificar (¿no encuentra «{lugar}» en el mapa o queda fuera "
                                f"de Montevideo?)"})
    return items


def _clave(titulo: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", sin_tildes(titulo).lower()).strip("-")[:60]


def cuerpo(items: list[dict]) -> str:
    renglones = [
        ("Eventos aprobados en la planilla de **Agregá tu evento** que no salen en el sitio. Se arreglan en la planilla "
         "(o en el formulario) y entran en la corrida siguiente; este aviso se cierra solo cuando no queda ninguno."),
        "",
    ]
    renglones += [f"- **{i['titulo']}**: {i['motivo']} <!-- evento:{_clave(i['titulo'])} -->" for i in items]
    return "\n".join(renglones) + "\n"


def _gh(*args: str) -> str:
    return subprocess.run(["gh", *args], check=True, capture_output=True, text=True).stdout


def avisar(en_github: bool = False, ahora: datetime | None = None) -> list[dict]:
    """Abre, actualiza o cierra el aviso de eventos aprobados que no se publican."""
    fuente = _leer(FUENTE)
    if not fuente:
        return []
    ahora = ahora or datetime.now().astimezone()
    items = sin_publicar(fuente, _leer(EVENTOS), ahora)
    for i in items:
        log.info("aprobado sin publicar: %s (%s)", i["titulo"], i["motivo"])
    if not en_github or not os.environ.get("GH_TOKEN"):
        return items
    try:
        abiertos = json.loads(_gh("issue", "list", "--label", ETIQUETA, "--state", "open", "--json", "number,body") or "[]")
    except (OSError, subprocess.CalledProcessError, ValueError) as error:
        log.warning("aprobados sin publicar: no se pudieron leer los avisos de GitHub (%s)", error)
        return items
    abierto = abiertos[0] if abiertos else None
    if not items:
        if abierto:
            _gh("issue", "close", str(abierto["number"]), "--comment", "Ya se publican todos los eventos aprobados.")
        return items
    nuevo = cuerpo(items)
    claves = set(re.findall(r"<!-- evento:([\w-]+) -->", nuevo))
    if abierto:
        antes = set(re.findall(r"<!-- evento:([\w-]+) -->", abierto.get("body") or ""))
        if nuevo != abierto.get("body"):
            _gh("issue", "edit", str(abierto["number"]), "--body", nuevo)
        if claves - antes:  # un comentario, para que llegue el correo
            n = len(claves - antes)
            _gh("issue", "comment", str(abierto["number"]), "--body",
                f"{n} {'evento aprobado nuevo' if n == 1 else 'eventos aprobados nuevos'} sin publicar (arriba, en la lista).")
        return items
    subprocess.run(["gh", "label", "create", ETIQUETA, "--color", "1D76DB", "--force",
                    "--description", "Eventos aprobados en Agregá tu evento que no salen en el sitio"],
                   check=False, capture_output=True)
    comando = ["issue", "create", "--title", "Agregá tu evento: aprobados que no se publican", "--body", nuevo,
               "--label", ETIQUETA]
    repo = os.environ.get("GH_REPO", "")
    if "/" in repo:
        comando += ["--assignee", repo.split("/")[0]]  # asignado a la dueña del repo: le llega el correo
    _gh(*comando)
    return items
