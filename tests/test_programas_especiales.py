"""El programa de un especial pasado a mano (Museos en la Noche): el archivo, los ids y las actividades."""

from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from cartelera import especiales
from cartelera.scrapers import programas_especiales as programas

MONTEVIDEO = ZoneInfo("America/Montevideo")
ESPECIAL = {"id": "museos-en-la-noche", "nombre": "Museos en la Noche", "desde": date(2026, 12, 11),
            "pagina": "https://example.org/programa"}
PROGRAMA = """
[[lugar]]
clave = "mnav"
nombre = "Museo Nacional de Artes Visuales"
direccion = "Tomás Giribaldi 2283"
lat = -34.91
lon = -56.16
zona = "Parque Rodó y Punta Carretas"
abre = "19:00"
cierra = "00:00"
tipo = "exposicion"
titulo = "Exposiciones abiertas"

[[lugar.actividad]]
clave = "concierto"
hora = "21:00"
fin = "22:00"
tipo = "musica"
titulo = "Concierto en el hall"

[[lugar.actividad]]
clave = "trasnoche"
hora = "00:30"
tipo = "cine"
titulo = "Cine de trasnoche"
"""


def cargar(tmp_path, texto=PROGRAMA):
    ruta = tmp_path / "programa.toml"
    ruta.write_text(texto, encoding="utf-8")
    return programas.cargar_programa(ruta)


def test_lo_abierto_toda_la_noche_y_cada_actividad_con_hora(tmp_path):
    eventos = programas.eventos_del_programa(cargar(tmp_path), ESPECIAL, datetime(2026, 12, 5, tzinfo=MONTEVIDEO))
    assert [e.titulo for e in eventos] == ["Exposiciones abiertas", "Concierto en el hall", "Cine de trasnoche"]
    abierto, concierto, trasnoche = eventos
    assert abierto.funciones[0].inicio == datetime(2026, 12, 11, 19, 0, tzinfo=MONTEVIDEO)
    assert abierto.funciones[0].fin == datetime(2026, 12, 12, 0, 0, tzinfo=MONTEVIDEO)  # a medianoche: el sábado
    assert concierto.funciones[0].fin == datetime(2026, 12, 11, 22, 0, tzinfo=MONTEVIDEO)
    assert trasnoche.funciones[0].inicio == datetime(2026, 12, 12, 0, 30, tzinfo=MONTEVIDEO)  # de madrugada
    assert {e.ciclo for e in eventos} == {"Museos en la Noche 2026"}
    assert all(e.precio.gratis and e.categoria_segura and e.url == ESPECIAL["pagina"] for e in eventos)
    assert abierto.lugar.lat == -34.91 and abierto.categoria == "exposicion" and concierto.categoria == "musica"


def test_los_ids_salen_de_las_claves_no_del_titulo(tmp_path):
    eventos = programas.eventos_del_programa(cargar(tmp_path), ESPECIAL, datetime(2026, 12, 5, tzinfo=MONTEVIDEO))
    assert [e.id_externo for e in eventos] == [
        "museos-en-la-noche-2026-mnav", "museos-en-la-noche-2026-mnav-concierto", "museos-en-la-noche-2026-mnav-trasnoche"]
    otro = cargar(tmp_path, PROGRAMA.replace("Concierto en el hall", "Concierto en el patio"))
    corregido = programas.eventos_del_programa(otro, ESPECIAL, datetime(2026, 12, 5, tzinfo=MONTEVIDEO))
    assert corregido[1].id_externo == eventos[1].id_externo


@pytest.mark.parametrize("cambio, error", [
    (("zona = \"Parque Rodó y Punta Carretas\"\n", ""), "falta `zona`"),
    (("tipo = \"musica\"", "tipo = \"recital\""), "tipo desconocido"),
    (("clave = \"trasnoche\"", "clave = \"concierto\""), "clave repetida"),
])
def test_el_archivo_se_revisa(tmp_path, cambio, error):
    with pytest.raises(ValueError, match=error):
        cargar(tmp_path, PROGRAMA.replace(*cambio))


def test_el_programa_de_verdad_se_lee():
    museos = next(e for e in especiales.cargar() if e["id"] == "museos-en-la-noche")
    lugares = programas.cargar_programa(museos["programa"])
    assert len(lugares) >= 50
    assert {l["zona"] for l in lugares} <= set(museos["zonas"])  # cada zona del programa está en el orden de la pestaña


def test_sin_repetir_lo_que_ya_esta_en_el_programa():
    del_programa = {"lugar_id": "mnav", "fuentes": [{"fuente": "programas_especiales"}]}
    repetido = {"lugar_id": "mnav", "fuentes": [{"fuente": "portal_im"}]}
    otro_lugar = {"lugar_id": "villa-dolores", "fuentes": [{"fuente": "portal_im"}]}
    assert especiales.sin_repetir_programa([del_programa, repetido, otro_lugar]) == [del_programa, otro_lugar]
