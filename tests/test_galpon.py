from datetime import date, datetime, timedelta

import pytest

from cartelera.scrapers.base import MONTEVIDEO
from cartelera.scrapers.galpon import dias_del_texto, parsear_ficha

KINKY = ("Funciones: Estreno: miércoles 31 de marzo hora 20.00. Desde el 1 al 30 de abril: miércoles, jueves y viernes "
         "hora 20.00. Domingo 2 de mayo hora 19.30. Miércoles 5 y jueves 6 de mayo hora 20")


def _dias(texto, desde, hasta):
    nombrado = dias_del_texto(texto)
    return [d for d in (desde + timedelta(days=n) for n in range((hasta - desde).days + 1)) if nombrado(d)]


def test_texto_con_estreno_periodo_y_dias_sueltos():
    dias = _dias(KINKY, date(2026, 12, 8), date(2027, 5, 6))
    assert len(dias) == 18
    assert dias[:3] == [date(2027, 3, 31), date(2027, 4, 1), date(2027, 4, 2)]
    assert date(2027, 4, 4) not in dias  # los domingos de abril no hay
    assert dias[-3:] == [date(2027, 5, 2), date(2027, 5, 5), date(2027, 5, 6)]


@pytest.mark.parametrize("texto, esperado", [
    ("Febrero: 4, 11, 18 y 25. Marzo: 18 y 25. Abril: 1 y 8 - jueves 20.30 h",
     [(2, 4), (2, 11), (2, 18), (2, 25), (3, 18), (3, 25), (4, 1), (4, 8)]),
    ("miércoles 10, jueves 11 y viernes 12 de febrero 2027 hora 21.00", [(2, 10), (2, 11), (2, 12)]),
    ("sábado 23 y 30 de enero hora 21.00 domingo 24 y 31 de enero hora 19.30", [(1, 23), (1, 24), (1, 30), (1, 31)]),
])
def test_textos_reales(texto, esperado):
    assert [(d.month, d.day) for d in _dias(texto, date(2027, 1, 1), date(2027, 12, 31))] == esperado


@pytest.mark.parametrize("texto", [
    "Desde el 16 de enero: sábado 20.30 h - domingo 19.00 h (excepto 30 y 31 de enero). Hasta el 21 de febrero.",
    "Sábados y domingos hora 20.00",
    "",
])
def test_si_no_se_entiende_no_filtra(texto):
    assert dias_del_texto(texto) is None


def _ficha(texto, dias):
    calendario = "".join(
        f'<li data-day="{d}" class="per_day"><ul><li>20:00</li></ul></li>' for d in dias
    )
    return (f'<title>Obra - Teatro El Galpón</title><ul><li class="Funciones"><span>Funciones: </span>{texto}</li></ul>'
            f"<ol>{calendario}</ol>")


def test_el_calendario_se_cruza_con_el_texto():
    ahora = datetime(2026, 12, 22, 12, tzinfo=MONTEVIDEO)
    dias = ["2026-12-23", "2026-12-24", "2027-03-31", "2027-04-01", "2027-04-04"]
    url = "https://www.teatroelgalpon.org.uy/espectaculos/obra/"

    def fechas(texto):
        return [f.inicio.date().isoformat() for f in parsear_ficha(_ficha(texto, dias), url, ahora).funciones]

    assert fechas(KINKY.removeprefix("Funciones: ")) == ["2027-03-31", "2027-04-01"]
    assert fechas("Miércoles a domingo hora 20.00") == dias  # no se entiende: queda el calendario
    assert fechas("Viernes 10 de setiembre hora 20.00") == dias  # no coincide en nada: también
