"""Especiales con programa en un mapa de Google (la Noche de las Librerías 2026) y lo que vino con eso."""

from datetime import date, datetime

from cartelera import especiales
from cartelera.geocodificar import desabreviar
from cartelera.http import Robots
from cartelera.scrapers import mapas_especiales

from tests.conftest import MONTEVIDEO

NOCHE = {
    "id": "noche-de-las-librerias", "nombre": "La Noche de las Librerías", "desde": date(2026, 11, 13),
    "horario": ["19:00", "01:00"], "pagina": "https://eventos.montevideo.gub.uy/nochelibrerias",
    "regla": "meses", "meses": [11], "palabras": ["noche de (las )?librerias"],
}
AHORA = datetime(2026, 11, 7, 12, 0, tzinfo=MONTEVIDEO)


def _eventos(pagina):
    eventos, errores = mapas_especiales.eventos_del_mapa(pagina("noche_librerias_mapa.kml"), NOCHE, 2026, AHORA)
    assert errores == []
    return eventos


def test_cada_actividad_es_un_evento_con_su_libreria(pagina):
    eventos = _eventos(pagina)
    amazonia = [e for e in eventos if e.lugar.nombre == "Amazonia"]
    # Al campo suelto "Actividades" le falta la de las 19:00; la de "descripción" la trae: se juntan sin repetir.
    assert [e.funciones[0].inicio.strftime("%H:%M") for e in amazonia] == ["19:00", "19:45", "20:30", "21:15", "22:00", "23:00"]
    narrativas = amazonia[0]
    assert narrativas.titulo == "Narrativas del miedo"
    assert narrativas.descripcion_corta.startswith("Terror y suspenso")  # en mayúscula, aunque venía después de ":"
    assert (narrativas.lugar.direccion, narrativas.lugar.barrio) == ("Maldonado 1775", "Palermo")
    assert narrativas.ciclo == "La Noche de las Librerías 2026"
    assert narrativas.url == NOCHE["pagina"] and narrativas.entradas[0].via == "mapas_especiales"


def test_horarios_rangos_y_madrugada(pagina):
    adagio = next(e for e in _eventos(pagina) if e.lugar.nombre == "Adagio Librería Café")
    funcion = adagio.funciones[0]
    # "18:30 a 01:00 h": termina el sábado a la 1.
    assert (funcion.inicio.isoformat(), funcion.fin.isoformat()) == ("2026-11-13T18:30:00-03:00", "2026-11-14T01:00:00-03:00")


def test_lo_de_toda_la_noche_y_los_titulos_genericos(pagina):
    eventos = _eventos(pagina)
    charco = [e for e in eventos if e.lugar.nombre == "Club Cultural Charco"]
    # "Durante la noche: propuesta gastronómica…" es una actividad de toda la noche, no parte de la anterior.
    gastronomia = charco[-1]
    assert gastronomia.titulo.startswith("Propuesta gastronómica")
    assert (gastronomia.funciones[0].inicio.hour, gastronomia.funciones[0].fin.hour) == (19, 1)
    assert "Durante la noche" not in (charco[-2].descripcion_corta or "")
    # Sin ninguna hora: también queda, como algo de toda la noche.
    linardi = next(e for e in eventos if e.lugar.nombre == "Librería Linardi y Risso")
    assert linardi.titulo.startswith("La exposición de primeras ediciones")
    # "Charla. El libro de terror en Uruguay…": el título solo no dice nada.
    assert any(e.titulo == "Charla: El libro de terror en Uruguay" for e in eventos)


def test_tipos_de_actividad():
    assert mapas_especiales.tipo_de_actividad("Noche de jazz", "Presentación musical en vivo de un dúo") == "musica"
    assert mapas_especiales.tipo_de_actividad("Parque hotel", "Carlos Rehermann presenta su novela") == "charla"
    assert mapas_especiales.tipo_de_actividad("Taller de cosplay", "") == "taller"
    assert mapas_especiales.tipo_de_actividad("Cuentos con Grace", "Historias para disfrutar en familia") == "infantil"


def test_titulo_hasta_el_signo_de_pregunta():
    titulo, detalle = mapas_especiales.titulo_y_detalle("¿Cuántas mujeres caben en una misma mujer? Elisa Lieber conversa.")
    assert (titulo, detalle) == ("¿Cuántas mujeres caben en una misma mujer?", "Elisa Lieber conversa.")


def test_fecha_fija_y_actividades_de_madrugada():
    edicion = especiales.proxima_edicion(NOCHE | {"desde": date(2026, 11, 13)}, date(2026, 11, 7))
    assert (edicion["desde"], edicion["estimada"], edicion["a_confirmar"]) == (date(2026, 11, 13), False, False)
    assert edicion["ventana"] == (date(2026, 11, 13), date(2026, 11, 14))  # la 1 del sábado es de la noche del viernes
    evento = {"titulo": "Cierre musical", "ciclo_nombre": "La Noche de las Librerías 2026",
              "funciones": [{"inicio": "2026-11-14T00:30:00-03:00"}]}
    assert especiales.actividades(NOCHE, edicion["ventana"], [evento], {}) == [evento]


def test_se_muestran_solo_los_elegidos(tmp_path):
    config = tmp_path / "especiales.toml"
    config.write_text(
        'mostrar = ["b"]\n[[especial]]\nid = "a"\n[[especial]]\nid = "b"\n', encoding="utf-8",
    )
    assert [e["id"] for e in especiales.elegidos(config)] == ["b"]
    config.write_text('[[especial]]\nid = "a"\n[[especial]]\nid = "b"\n', encoding="utf-8")
    assert [e["id"] for e in especiales.elegidos(config)] == ["a", "b"]  # sin `mostrar`, todos


def test_robots_la_regla_mas_especifica_gana():
    robots = Robots()
    robots.parse([
        "User-agent: *", "Disallow: /maps/", "Allow: /maps/d/", "Disallow: /maps?", "Allow: /maps?*file=",
        "Disallow: /*.pdf$",
    ])
    assert robots.can_fetch("X", "https://www.google.com/maps/d/kml?mid=abc&forcekml=1")  # así lo lee Google
    assert not robots.can_fetch("X", "https://www.google.com/maps/place/x")
    assert robots.can_fetch("X", "https://www.google.com/maps?a=1&file=2")
    assert not robots.can_fetch("X", "https://www.google.com/maps?a=1")
    assert not robots.can_fetch("X", "https://x.com/doc.pdf") and robots.can_fetch("X", "https://x.com/doc.pdf?v=2")


def test_direcciones_sin_abreviaturas_para_openstreetmap():
    assert desabreviar("Av. Gral. Rivera 2298") == "Avenida General Rivera 2298"
    assert desabreviar("Dr. Tristán Narvaja 1528") == "Doctor Tristán Narvaja 1528"
    assert desabreviar("Maldonado 1775") == "Maldonado 1775"


def test_caminatas_una_sola_tabla_y_cache(tmp_path):
    from cartelera.caminatas import caminatas

    pedidos = []

    def pedir(coordenadas):
        pedidos.append(coordenadas)
        # a, b, c (en orden de id): a pie, b->a da un poco distinto que a->b
        return {"distances": [[0, 1000, 2000], [1010, 0, 1500], [2000, 1500, 0]],
                "durations": [[0, 720, 1440], [740, 0, 1080], [1440, 1080, 0]]}

    cache = tmp_path / "caminatas.json"
    lugares = {"b": (-34.90, -56.16), "a": (-34.91, -56.17), "c": (-34.92, -56.18)}
    tabla = caminatas(lugares, cache=cache, pedir=pedir)
    assert tabla["a|b"] == [1005, 12] and tabla["a|c"] == [2000, 24] and tabla["b|c"] == [1500, 18]
    assert len(pedidos) == 1
    assert caminatas(lugares, cache=cache, pedir=pedir) == tabla and len(pedidos) == 1  # de la caché
    # Un lugar que se mueve se vuelve a pedir.
    caminatas({**lugares, "c": (-34.93, -56.18)}, cache=cache, pedir=pedir)
    assert len(pedidos) == 2


def test_caminatas_sin_servicio_no_rompe(tmp_path):
    from cartelera.caminatas import caminatas

    def falla(_):
        raise ConnectionError("sin red")

    assert caminatas({"a": (-34.9, -56.1), "b": (-34.91, -56.1)}, cache=tmp_path / "c.json", pedir=falla) == {}


def test_cuando_termina_un_especial():
    noche = {"hasta": date(2026, 11, 13), "horario": ["19:00", "01:00"], "estimada": False, "a_confirmar": False}
    assert especiales.termina(noche).isoformat() == "2026-11-14T01:00:00-03:00"  # el sábado a la 1
    assert especiales.termina({**noche, "horario": ["10:00", "18:00"]}).isoformat() == "2026-11-13T18:00:00-03:00"
    assert especiales.termina({**noche, "horario": None}).isoformat() == "2026-11-14T00:00:00-03:00"
    assert especiales.termina({**noche, "a_confirmar": True}) is None


def test_direcciones_con_titulo_se_prueban_tambien_sin_el(tmp_path, monkeypatch):
    from cartelera import geocodificar

    assert geocodificar.sin_titulo("Dr. Tristán Narvaja 1528") == "Tristán Narvaja 1528"
    assert geocodificar.sin_titulo("Av. Gral. Rivera 2298") is None  # "General" sí está en el mapa
    monkeypatch.setattr(geocodificar, "CACHE", tmp_path / "geo.json")
    pedidas = []

    class Respuesta:
        def __init__(self, q):
            self.q = q

        def raise_for_status(self):
            pass

        def json(self):
            return [{"lat": "-34.9018", "lon": "-56.1775"}] if self.q.startswith("Tristán") else []

    class Cliente:
        def get(self, url, params):
            pedidas.append(params["q"])
            return Respuesta(params["q"])

    monkeypatch.setattr(geocodificar.time, "sleep", lambda _: None)
    geo = geocodificar.Geocodificador()
    geo._http = Cliente()
    assert geo("Dr. Tristán Narvaja 1528") == (-34.9018, -56.1775)
    assert pedidas == ["Doctor Tristán Narvaja 1528, Montevideo, Uruguay", "Tristán Narvaja 1528, Montevideo, Uruguay"]
    assert geo("Dr. Tristán Narvaja 1528") == (-34.9018, -56.1775) and len(pedidas) == 2  # de la caché


# --- Sábados en Ciudad Vieja: fichas en texto corrido -------------------------------------------------------------

SABADOS = {
    "id": "sabados-en-ciudad-vieja", "nombre": "Sábados en Ciudad Vieja", "desde": date(2026, 12, 19),
    "horario": ["12:00", "20:00"], "pagina": "https://eventos.montevideo.gub.uy/sabadosenciudadvieja",
    "palabras": ["sabados en ciudad vieja"], "mapa": "1m7xsMYL39htu_ZGVf7ENYyiMmH2clMc", "mapa_suma": True,
}


def _sabados(pagina):
    ubicados = mapas_especiales.coordenadas_del_embed(pagina("sabados_ciudad_vieja_embed.html"))
    eventos, errores = mapas_especiales.eventos_del_mapa(
        pagina("sabados_ciudad_vieja_mapa.kml"), SABADOS, 2026, datetime(2026, 12, 16, 14, 0, tzinfo=MONTEVIDEO), ubicados)
    assert errores == []
    return eventos


def _hora(e):
    f = e.funciones[0]
    return f.inicio.strftime("%H:%M") + (f.fin.strftime("-%H:%M") if f.fin else "")


def test_fichas_horario_en_el_texto_y_sin_comercio(pagina):
    eventos = _sabados(pagina)
    por_lugar = {e.lugar.nombre: e for e in eventos}
    samba = por_lugar["Montevideo Indoor Coffee Shop"]
    assert (samba.titulo, _hora(samba), samba.categoria) == ("Roda de samba", "11:00-20:00", "musica")
    assert samba.funciones[0].inicio.date() == date(2026, 12, 19)
    museo = por_lugar["Casa Montero del Museo Histórico Nacional"]
    assert (museo.titulo, _hora(museo), museo.categoria) == ("Recorrido por las salas y el patio del museo", "12:00-18:00", "exposicion")
    # Solo comercio (el local abierto, promociones) o solo un anuncio ("Escenario IM. Actividades desde las 18:00 h."):
    # afuera, sin quejarse.
    assert not {"Local MORA", "Kerop Café & Tattoo", "Intendencia de Montevideo – Escenario IM"} & set(por_lugar)
    # Las coordenadas vienen de la página del mapa (el KML de este mapa no las trae).
    assert all(e.lugar.lat and e.lugar.lon for e in eventos)


def test_fichas_cada_artista_con_su_hora(pagina):
    eventos = _sabados(pagina)
    escenario = [e for e in eventos if e.lugar.nombre == "Sarandí y Pérez Castellano"]
    assert [(e.titulo, _hora(e)) for e in escenario] == [("DOSTRESCINCO", "18:00-19:00"), ("Cuatro Pesos de Propina", "19:00-20:00")]
    rodala = [e for e in eventos if e.lugar.nombre.startswith("Rodala")]
    assert [(e.titulo, _hora(e), e.categoria) for e in rodala] == [
        ("Los Bosques", "15:20", "musica"), ("Amour", "16:20", "musica"), ("Irrintzi", "17:20", "musica")]


def test_fichas_sin_hora_el_lugar_y_las_notas_de_quien_lo_cargo(pagina):
    por_lugar = {e.lugar.nombre: e for e in _sabados(pagina)}
    libro = por_lugar["Casa Natal de Artigas"]
    assert libro.titulo == 'Presentación del libro "Independencia o unión. La formación del Uruguay"'
    assert (_hora(libro), libro.categoria) == ("12:00-20:00", "charla")  # sin hora: toda la jornada
    assert libro.descripcion_corta.startswith("Modera: Ana Frega.")
    # Un punto a nombre de quien organiza: el lugar es el que nombra el texto o la dirección.
    assert por_lugar["Museo Romántico"].categoria == "danza"
    caminata = por_lugar["Explanada del Teatro Solís"]
    assert caminata.categoria == "tour" and "confirmar" not in caminata.descripcion_corta
    assert "no está indicado" not in por_lugar["NIDO en Movimiento"].descripcion_corta


def test_actividades_de_ficha():
    from datetime import time
    abre, cierra = time(12), time(20)
    assert mapas_especiales.actividades_de_ficha("Promoción 2x1 en flash tattoos. DJ de 15:00 a 20:00 h.", abre, cierra) == []
    assert mapas_especiales.actividades_de_ficha("El local permanecerá abierto de 12:00 a 20:00 h.", abre, cierra) == []
    [bilu] = mapas_especiales.actividades_de_ficha(
        "Presentación en vivo de Carlos Trelles, de 18:00 a 20:00 h. Entrada gratuita.", abre, cierra)
    assert (bilu["inicio"], bilu["fin"], bilu["texto"]) == (time(18), time(20), "Presentación en vivo de Carlos Trelles. Entrada gratuita.")
    [desde] = mapas_especiales.actividades_de_ficha("Recorrido de la comparsa. Desde las 18:00 h.", abre, cierra)
    assert (desde["inicio"], desde["fin"]) == (time(18), None)


def _ev(id_, titulo, lugar, hora, fuente):
    return {"id": id_, "titulo": titulo, "lugar_id": lugar, "ciclo_id": None, "ciclo_nombre": "Sábados en Ciudad Vieja",
            "descripcion_corta": "", "fuentes": [{"fuente": fuente}],
            "funciones": [{"inicio": f"2026-12-19T{hora}:00-03:00"}]}


def test_el_mapa_no_repite_lo_que_trae_el_portal():
    lugares = {
        "catarte": {"lat": -34.9067462, "lon": -56.2015536},
        "catarte-mapa": {"lat": -34.9067479, "lon": -56.2015462},  # el mismo, ubicado por el mapa
        "punto-cero": {"lat": -34.9031, "lon": -56.2011},  # el mapa y el portal ubican la esquina a 200 m
        "juan-carlos-gomez-y-piedras": {"lat": -34.9035643, "lon": -56.2044973},
        "plaza-zabala": {"lat": -34.9060, "lon": -56.2080},
        "escenario": {"lat": -34.9091504, "lon": -56.2098223},
    }
    eventos = [
        _ev("p1", "Música de los 80, 90 y electrónica", "catarte", "12:00", "portal_im"),
        _ev("m1", "DJ en vivo con música de las décadas de 1980 y 1990", "catarte-mapa", "12:00", "mapas_especiales"),
        _ev("p2", "Agarrate Catalina y bandas en vivo en El Bajo", "juan-carlos-gomez-y-piedras", "19:00", "portal_im"),
        _ev("m2", "La murga Agarrate Catalina celebra sus 25 años", "punto-cero", "19:00", "mapas_especiales"),
        _ev("p3", "Música en vivo con Carlos Trelles", "plaza-zabala", "18:00", "portal_im"),
        _ev("m3", "Música en vivo y muestra de productos", "escenario", "18:00", "mapas_especiales"),  # no es lo mismo
        _ev("m4", "DOSTRESCINCO", "escenario", "18:00", "mapas_especiales"),
    ]
    quedan = especiales.sin_repetir_del_mapa(eventos, [], lugares, date(2026, 12, 16), [SABADOS])
    assert [e["id"] for e in quedan] == ["p1", "p2", "p3", "m3", "m4"]
    # Sin `mapa_suma`, no toca nada.
    assert especiales.sin_repetir_del_mapa(eventos, [], lugares, date(2026, 12, 16), [{**SABADOS, "mapa_suma": False}]) == eventos
