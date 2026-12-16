"""Corre un scraper y guarda su resultado sin pisar el último resultado bueno."""

import logging
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from cartelera.http import Cliente
from cartelera.modelo import ResultadoFuente

MONTEVIDEO = ZoneInfo("America/Montevideo")
DIR_FUENTES = Path("datos/fuentes")
# Si una corrida trae menos de esta fracción de lo que trajo la anterior, se asume que algo se rompió.
CAIDA_SOSPECHOSA = 0.5
log = logging.getLogger(__name__)


def ruta(fuente: str) -> Path:
    return DIR_FUENTES / f"{fuente}.json"


def cargar(fuente: str) -> ResultadoFuente | None:
    archivo = ruta(fuente)
    if not archivo.exists():
        return None
    return ResultadoFuente.model_validate_json(archivo.read_text(encoding="utf-8"))


def vigentes_de(resultado: ResultadoFuente, ahora: datetime) -> int:
    """Cuántos eventos de un resultado tienen alguna función que todavía no terminó (o no tienen funciones)."""
    def vigente(evento) -> bool:
        if not evento.funciones:
            return True
        return any((f.fin or f.inicio) >= ahora - timedelta(days=1) for f in evento.funciones)
    return sum(1 for e in resultado.eventos if vigente(e))


def guardar(resultado: ResultadoFuente) -> bool:
    """Escribe el resultado si es bueno. Devuelve False si se conservó el anterior."""
    anterior = cargar(resultado.fuente)
    if not resultado.ok:
        log.error("%s: corrida fallida, se conserva el resultado anterior", resultado.fuente)
        return False
    # Se compara contra lo de la corrida anterior que todavía no pasó: si no, una fuente de eventos de un día (los
    # especiales con mapa: la Noche de las Librerías, después Sábados en Ciudad Vieja) quedaba trabada en el anterior.
    vigentes = vigentes_de(anterior, resultado.corrida) if anterior else 0
    if vigentes >= 10 and resultado.cantidad < vigentes * CAIDA_SOSPECHOSA:
        log.error(
            "%s: trajo %s eventos contra %s vigentes de la corrida anterior; se conserva el anterior",
            resultado.fuente, resultado.cantidad, vigentes,
        )
        return False
    archivo = ruta(resultado.fuente)
    archivo.parent.mkdir(parents=True, exist_ok=True)
    archivo.write_text(resultado.model_dump_json(indent=1), encoding="utf-8")
    return True


def correr(modulo, cliente: Cliente | None = None, ahora: datetime | None = None) -> ResultadoFuente:
    ahora = ahora or datetime.now(MONTEVIDEO)
    # Una fuente que solo acepta visitas en cierto horario (su robots.txt lo pide) se saltea fuera de él:
    # queda su último resultado bueno, sin contarlo como falla.
    puede_correr = getattr(modulo, "puede_correr", None)
    if puede_correr and not puede_correr(ahora):
        log.info("%s: fuera de su horario de visitas, queda el último resultado", modulo.NOMBRE)
        return cargar(modulo.NOMBRE) or ResultadoFuente(
            fuente=modulo.NOMBRE, corrida=ahora, ok=True, cantidad=0, eventos=[],
        )
    errores: list[str] = []
    try:
        with cliente or Cliente() as http:
            eventos, errores = modulo.scrapear(http, ahora)
        # Una corrida es buena si trajo algo y la mayoría de las páginas se pudieron leer.
        # Algunas fuentes pueden estar vacías sin que sea una falla (por ejemplo, sin eventos propuestos aprobados).
        ok = (bool(eventos) or getattr(modulo, "PUEDE_ESTAR_VACIA", False)) and len(errores) <= max(5, len(eventos))
    except Exception as error:  # noqa: BLE001 - cualquier falla deja la corrida como fallida
        log.exception("%s: error general", modulo.NOMBRE)
        eventos, errores, ok = [], [f"{type(error).__name__}: {error}"], False
    resultado = ResultadoFuente(
        fuente=modulo.NOMBRE, corrida=ahora, ok=ok, cantidad=len(eventos), errores=errores[:50], eventos=eventos,
    )
    guardar(resultado)
    return resultado
