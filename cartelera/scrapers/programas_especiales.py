"""Programas de los eventos especiales pasados a mano a un archivo (cuando el programa oficial es un PDF).

Museos en la Noche publica su programa como un PDF del MEC, por departamento, barrio y museo. Ese PDF no se puede
leer bien solo (viene en dos columnas, con horarios escritos de muchas formas), así que se pasa a mano a un archivo
TOML en config/programas/ y se revisa. Esta fuente lo lee: cada museo es una sala, con

- lo que está abierto toda la noche (una actividad de `abre` a `cierra`: las exposiciones, las visitas libres), y
- cada actividad con hora (`[[lugar.actividad]]`: un concierto, una visita guiada, un taller).

Todas llevan el especial como ciclo, así aparecen en su pestaña, en la agenda, en el mapa y en Mi plan. Qué archivo
leer está en config/eventos_especiales.toml: el especial lleva `programa` (la ruta del archivo), `desde` (el día) y
`pagina` (la página oficial, que es el enlace de cada actividad). Se leen solo los que todavía no pasaron.
"""

import re
import tomllib
from datetime import date, datetime, time, timedelta
from pathlib import Path

from cartelera import especiales
from cartelera.categorias import esta_cancelado
from cartelera.extraer import recortar
from cartelera.http import Cliente
from cartelera.modelo import Entrada, EventoCrudo, Funcion, LugarCrudo, Precio

NOMBRE = "programas_especiales"
PUEDE_ESTAR_VACIA = True  # fuera de temporada no hay ningún especial con programa a mano
TIPOS = {"musica", "teatro", "danza", "cine", "exposicion", "infantil", "fiesta", "tour", "charla", "taller", "feria", "otros"}
# Una actividad que arranca antes de esta hora es de la madrugada siguiente ("00:30").
_MADRUGADA = 6


def _hora(texto: str) -> time:
    horas, _, minutos = texto.partition(":")
    return time(int(horas), int(minutos or 0))


def _a_fecha(dia: date, hora: time, zona) -> datetime:
    return datetime.combine(dia + timedelta(days=1 if hora.hour < _MADRUGADA else 0), hora, tzinfo=zona)


def _fin(dia: date, inicio: datetime, hora: str | None, zona) -> datetime | None:
    """El fin, del mismo día o de la madrugada siguiente ("19:00" a "00:00" termina el sábado a las 0)."""
    if not hora:
        return None
    fin = datetime.combine(dia, _hora(hora), tzinfo=zona)
    while fin <= inicio:
        fin += timedelta(days=1)
    return fin


def _id(*partes: str) -> str:
    return "-".join(re.sub(r"[^a-z0-9]+", "-", p.lower()).strip("-")[:40] for p in partes)


def cargar_programa(ruta: str | Path) -> list[dict]:
    """Los lugares del archivo, revisados: que tengan lo mínimo y que las claves no se repitan."""
    lugares = tomllib.loads(Path(ruta).read_text(encoding="utf-8")).get("lugar", [])
    claves = set()
    for lugar in lugares:
        for campo in ("clave", "nombre", "abre", "cierra", "titulo", "zona"):
            if not lugar.get(campo):
                raise ValueError(f"{lugar.get('clave') or lugar.get('nombre')}: falta `{campo}`")
        for actividad in [lugar, *lugar.get("actividad", [])]:
            if actividad.get("tipo", "otros") not in TIPOS:
                raise ValueError(f"{lugar['clave']}: tipo desconocido {actividad['tipo']!r}")
        for clave in [lugar["clave"], *(f"{lugar['clave']}/{a['clave']}" for a in lugar.get("actividad", []))]:
            if clave in claves:
                raise ValueError(f"clave repetida: {clave}")
            claves.add(clave)
    return lugares


def id_externo(especial: dict, anio: int, lugar: str, actividad: str | None = None) -> str:
    """El id de una actividad: con las claves del archivo, así sobrevive si se corrige un título o una hora (y no se
    pierde de Mi plan ni de los recorridos que ya se compartieron). Lo de toda la noche lleva solo la del lugar."""
    return _id(especial["id"], str(anio), lugar, *([actividad] if actividad else []))


def eventos_del_programa(lugares: list[dict], especial: dict, ahora: datetime) -> list[EventoCrudo]:
    dia: date = especial["desde"]
    ciclo = f"{especial['nombre']} {dia.year}"
    pagina = especial["pagina"]
    gratis = Precio(gratis=True) if especial.get("gratis", True) else None
    eventos = []
    for lugar in lugares:
        sala = LugarCrudo(nombre=lugar["nombre"], direccion=lugar.get("direccion"), lat=lugar.get("lat"),
                          lon=lugar.get("lon"), barrio=lugar.get("barrio"))
        abierto = {**lugar, "hora": lugar["abre"], "fin": lugar["cierra"]}
        for actividad, clave in [(abierto, None), *((a, a["clave"]) for a in lugar.get("actividad", []))]:
            if esta_cancelado(actividad["titulo"]):
                continue
            inicio = _a_fecha(dia, _hora(actividad["hora"]), ahora.tzinfo)
            eventos.append(EventoCrudo(
                fuente=NOMBRE,
                id_externo=id_externo(especial, dia.year, lugar["clave"], clave),
                url=pagina,
                titulo=actividad["titulo"],
                categoria=actividad.get("tipo", "otros"),
                categoria_segura=True,
                descripcion_corta=recortar(actividad["detalle"], 400) if actividad.get("detalle") else None,
                lugar=sala,
                funciones=[Funcion(inicio=inicio, fin=_fin(dia, inicio, actividad.get("fin"), ahora.tzinfo))],
                precio=gratis,
                entradas=[Entrada(url=pagina, via=NOMBRE)],
                ciclo=ciclo,
            ))
    return eventos


def scrapear(cliente: Cliente, ahora: datetime) -> tuple[list[EventoCrudo], list[str]]:
    if not especiales.activo():
        return [], []
    eventos, errores = [], []
    for especial in especiales.cargar():
        dia = especial.get("desde")
        if not especial.get("programa") or not dia or especial.get("hasta", dia) < ahora.date():
            continue
        try:
            eventos += eventos_del_programa(cargar_programa(especial["programa"]), especial, ahora)
        except Exception as error:  # noqa: BLE001 - un programa roto no frena los demás
            errores.append(f"{especial['id']}: {type(error).__name__}: {error}")
    return eventos, errores
