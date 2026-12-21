from datetime import date
from pathlib import Path

import pytest

from cartelera import grillas
from cartelera.scrapers import ferias_navidenas
from cartelera.sitio.generar import _avisos_feria, _cuando_feria, pestana_de_la_barra, separar_ferias

FIXTURES = Path(__file__).parent / "fixtures"

IDEAS = {"id": "ideas", "nombre": "Feria Ideas+", "desde": date(2026, 12, 1), "hasta": date(2026, 12, 24),
         "horario": ["19:00", "24:00"], "hora_shows": "20:45", "direccion": "21 de Setiembre y Gonzalo Ramírez"}


# --- Las ferias -----------------------------------------------------------------------------------------------------

def test_la_config_se_lee_y_las_sin_fechas_no_salen():
    ferias = ferias_navidenas.cargar()
    ids = {f["id"] for f in ferias_navidenas.confirmadas(ferias)}
    assert {"ideas", "nocturna-parque-rodo", "nocturna-del-buceo", "nocturna-parque-batlle"} <= ids
    assert "pasearte" not in ids
    for feria in ferias:
        assert feria["desde"] <= feria["hasta"], feria["id"]


def test_una_funcion_por_noche_desde_hoy_y_la_medianoche_es_del_dia_siguiente():
    funciones = ferias_navidenas.funciones_de_la_feria(IDEAS, hoy=date(2026, 12, 20))
    assert [f.inicio.day for f in funciones] == [20, 21, 22, 23, 24]
    assert funciones[0].inicio.hour == 19
    assert (funciones[0].fin.day, funciones[0].fin.hour) == (21, 0)


def test_los_dias_de_la_semana_limitan_las_funciones():
    mypes = {**IDEAS, "desde": date(2026, 12, 7), "hasta": date(2026, 12, 13), "horario": ["10:00", "19:00"],
             "dias": ["lunes", "martes", "miercoles", "jueves", "viernes"]}
    funciones = ferias_navidenas.funciones_de_la_feria(mypes, hoy=date(2026, 12, 1))
    assert [f.inicio.day for f in funciones] == [7, 8, 9, 10, 11]
    assert funciones[0].fin.day == 7


def test_un_cambio_de_un_dia_cambia_el_horario_o_la_cierra():
    nocturna = {**IDEAS, "hasta": date(2026, 12, 26), "horario": ["18:00", "24:00"],
                "cambio": [{"fecha": date(2026, 12, 24), "horario": ["18:00", "21:00"]},
                           {"fecha": date(2026, 12, 25), "cerrada": True}]}
    funciones = ferias_navidenas.funciones_de_la_feria(nocturna, hoy=date(2026, 12, 23))
    assert [f.inicio.day for f in funciones] == [23, 24, 26]
    assert (funciones[1].fin.day, funciones[1].fin.hour) == (24, 21)
    assert (funciones[0].fin.day, funciones[0].fin.hour) == (24, 0)


def test_los_avisos_del_24_y_el_31(monkeypatch):
    monkeypatch.setattr(ferias_navidenas, "sin_fechas", lambda ruta=None: set())
    nocturna = {**IDEAS, "desde": date(2026, 12, 4), "hasta": date(2027, 1, 5), "horario": ["18:00", "24:00"]}
    assert _avisos_feria(nocturna) == [{"texto": "El 24 y el 31 puede que no abra o que cambie el horario: confirmalo antes de ir",
                                        "fechas": ["2026-12-24", "2026-12-31"]}]
    con_dato = {**nocturna, "cambio": [{"fecha": date(2026, 12, 24), "horario": ["18:00", "21:00"]},
                                       {"fecha": date(2027, 1, 1), "cerrada": True}]}
    assert [a["texto"] for a in _avisos_feria(con_dato)] == [
        "El 24, de 18 a 21 h", "El 1 de enero no abre", "El 31 puede que no abra o que cambie el horario: confirmalo antes de ir"]
    corta = {**nocturna, "desde": date(2026, 12, 21), "hasta": date(2026, 12, 23)}
    assert _avisos_feria(corta) == []


def test_que_hay_va_en_el_orden_del_filtro_y_las_de_shows_tienen_musica():
    assert ferias_navidenas.que_hay({"hay": ["comida", "libros"]}) == ["libros", "ropa", "comida"]
    assert ferias_navidenas.que_hay({"hay": ["comida"], "programa": True}) == ["ropa", "comida", "musica"]
    for feria in ferias_navidenas.cargar():
        assert set(feria.get("hay", [])) <= ferias_navidenas.QUE_HAY.keys(), feria["id"]
    assert set(ferias_navidenas.hay_ess()) <= ferias_navidenas.QUE_HAY.keys()


def test_todas_tienen_ropa_y_regalos_y_las_ess_tambien_artesanias(tmp_path):
    for feria in ferias_navidenas.cargar():
        assert "ropa" in ferias_navidenas.que_hay(feria), feria["id"]
    sin_nada = tmp_path / "ferias.toml"
    sin_nada.write_text('hay_ess = ["comida"]\n', encoding="utf-8")
    assert ferias_navidenas.hay_ess(sin_nada) == ["artesanias", "ropa", "comida"]


def test_una_feria_que_ya_termino_no_es_evento():
    assert ferias_navidenas.evento_de_la_feria(IDEAS, hoy=date(2026, 12, 25)) is None


def test_los_shows_van_a_la_hora_de_siempre_salvo_que_digan_otra():
    shows = [{"fecha": date(2026, 12, 17), "titulo": "Premios Onetti", "hora": "20:00"},
             {"fecha": date(2026, 12, 17), "titulo": "Kuropa"},
             {"fecha": date(2026, 12, 20), "titulo": "Ladyjones", "nota": "presenta LBR"},
             {"fecha": date(2026, 12, 2), "titulo": "Ya pasó"}]
    eventos = ferias_navidenas.eventos_de_la_grilla(IDEAS, shows, hoy=date(2026, 12, 10))
    assert [(e.titulo, e.funciones[0].inicio.strftime("%d %H:%M")) for e in eventos] == [
        ("Premios Onetti", "17 20:00"), ("Kuropa", "17 20:45"), ("Ladyjones", "20 20:45")]
    assert eventos[2].descripcion_corta == "Presenta LBR"
    assert eventos[1].id_externo == "ideas-20261217-kuropa"


def test_los_cambios_aprobados_se_aplican_a_la_grilla():
    cargados = [{"fecha": date(2026, 12, 1), "titulo": "Pedro Dalton y El Hombre Avispa"},
                {"fecha": date(2026, 12, 7), "titulo": "Nina Suárez", "quitar": True},
                {"fecha": date(2026, 12, 8), "titulo": "Fernando Cabrera"}]
    aprobados = [
        {"tipo": "cambia", "fecha": "2026-12-01", "titulo": "Pedro Dalton y Nacho Echeverria",
         "antes": "Pedro Dalton y El Hombre Avispa", "titulo_aprobado": "Pedro Dalton y Nacho Echeverría"},
        {"tipo": "nuevo", "fecha": "2026-12-09", "titulo": "Majo Hernández", "hora": None},
        {"tipo": "sale", "fecha": "2026-12-08", "titulo": "Fernando Cabrera"},
    ]
    shows = ferias_navidenas.con_cambios(cargados, aprobados)
    assert [(s["fecha"].day, s["titulo"]) for s in shows] == [
        (1, "Pedro Dalton y Nacho Echeverría"), (9, "Majo Hernández")]



def test_un_nuevo_aprobado_que_ya_esta_cargado_no_se_repite():
    cargados = [{"fecha": date(2026, 12, 7), "titulo": "Nina Suárez"}]
    aprobados = [{"tipo": "nuevo", "fecha": "2026-12-07", "titulo": "Nina Suárez (a", "titulo_aprobado": "Nina Suárez (a"}]
    shows = ferias_navidenas.con_cambios(cargados, aprobados)
    assert [(s["fecha"].day, s["titulo"]) for s in shows] == [(7, "Nina Suárez")]


def test_las_casillas_tildadas_del_aviso_son_las_aprobadas():
    cuerpo = ("Cambios en la grilla\n"
              "- [x] 1/12: **Pedro Dalton y Nacho Echeverría** (antes: …) <!-- grilla:ideas-1201-cambia-pedro -->\n"
              "- [ ] 7/12: **Nina Suárez** <!-- grilla:ideas-1207-nuevo-nina-suarez -->\n"
              "- [X] 9/12: Majo <!-- grilla:ideas-1209-nuevo-majo -->\n")
    aprobados, avisados = ferias_navidenas.leer_casillas([cuerpo])
    assert aprobados == {"ideas-1201-cambia-pedro": "Pedro Dalton y Nacho Echeverría", "ideas-1209-nuevo-majo": None}
    assert len(avisados) == 3


# --- La lectura de las placas -------------------------------------------------------------------------------------

def test_renglones_une_los_nombres_cortados_y_saca_el_presenta():
    texto = "MAR\n1\nPedro Dalton\ny Nacho Echeverría\n"
    assert grillas.renglones(texto) == ([("Pedro Dalton y Nacho Echeverría", None)], 1)
    shows, numero = grillas.renglones("SAB\n20\nLadyjones\nPRESENTA LBR\n")
    assert (shows, numero) == ([("Ladyjones", None)], 20)
    shows, _ = grillas.renglones("JUE 17\nPremios Onetti · 20:00\nKuropa · 20:45\n")
    assert shows == [("Premios Onetti", "20:00"), ("Kuropa", "20:45")]


def test_las_fechas_salen_del_orden_y_de_los_numeros_que_se_leen():
    leidas = [{"numero": None, "shows": [("A", None)]}, {"numero": 9, "shows": [("B", None)]},
              {"numero": 3, "shows": [("C", None)]}, {"numero": 4, "shows": [("D", None)]}]
    fechas = grillas.con_fechas(leidas, IDEAS["desde"], IDEAS["hasta"])
    assert [(s["fecha"].day, s["titulo"]) for s in fechas] == [(1, "A"), (2, "B"), (3, "C"), (4, "D")]


def test_un_error_de_lectura_no_es_un_cambio_pero_otro_nombre_si():
    cargados = [{"fecha": date(2026, 12, 1), "titulo": "Pedro Dalton y Nacho Echeverría"},
                {"fecha": date(2026, 12, 2), "titulo": "Romeo Taddei"},
                {"fecha": date(2026, 12, 3), "titulo": "Angela Alves"}]
    leidos = [{"fecha": date(2026, 12, 1), "titulo": "Pedro Dalton y El Hombre"},
              {"fecha": date(2026, 12, 2), "titulo": "Romeo Taddeli"},
              {"fecha": date(2026, 12, 4), "titulo": "Calequi y Las Panteras"}]
    cambios = grillas.diferencias(leidos, cargados)
    resumen = [(c["tipo"], c["fecha"].day, c["titulo"]) for c in cambios]
    assert ("cambia", 1, "Pedro Dalton y El Hombre") in resumen
    assert ("nuevo", 4, "Calequi y Las Panteras") in resumen
    assert ("sale", 3, "Angela Alves") in resumen  # entre la primera y la última noche de la placa, y no está
    assert not any(c["fecha"].day == 2 for c in cambios)
    assert grillas.id_del_cambio("ideas", cambios[0]) == "ideas-1201-cambia-pedro-dalton-y-el-hombre"


@pytest.mark.skipif(not grillas.hay_ocr(), reason="sin tesseract")
def test_la_placa_de_la_semana_1_se_lee_entera():
    leidas = grillas.leer_placa((FIXTURES / "grilla_ideas_semana1.png").read_bytes())
    shows = grillas.con_fechas(leidas, IDEAS["desde"], IDEAS["hasta"])
    por_dia = {s["fecha"].day: s["titulo"] for s in shows}
    assert sorted(por_dia) == [1, 2, 3, 4, 5, 6, 7]
    assert por_dia[1].startswith("Pedro Dalton y El Hombre")
    assert por_dia[5] == "Fede Graña"
    assert por_dia[7] == "Nina Suárez"


# --- La pestaña -----------------------------------------------------------------------------------------------------

def test_las_ferias_van_a_la_barra_salvo_que_haya_otro_especial_cerca():
    ferias = {"id": "ferias-navidenas", "vista": "ferias"}
    lejos = {"id": "sabados", "en_curso": False, "dias_para": 12}
    cerca = {"id": "sabados", "en_curso": False, "dias_para": 5}
    en_curso = {"id": "museos", "en_curso": True, "dias_para": 0}
    assert separar_ferias([lejos, ferias]) == ([lejos], ferias)
    assert pestana_de_la_barra([], ferias) == "ferias"
    assert pestana_de_la_barra([lejos], ferias) == "ferias"
    assert pestana_de_la_barra([cerca], ferias) == "especiales"
    assert pestana_de_la_barra([en_curso], ferias) == "especiales"
    assert pestana_de_la_barra([lejos], None) == "especiales"
    assert pestana_de_la_barra([], None) is None


def test_cuando_de_cada_feria():
    assert _cuando_feria(IDEAS) == "Del 1 al 24 de diciembre · de 19 a 24 h"
    nocturna = {"desde": date(2026, 11, 25), "hasta": date(2027, 1, 5), "horario": ["18:00", "24:00"]}
    assert _cuando_feria(nocturna) == "Del 25 de noviembre al 5 de enero · de 18 a 24 h"
    mypes = {"desde": date(2026, 12, 8), "hasta": date(2026, 12, 23), "horario": ["10:00", "19:00"],
             "dias": ["lunes", "martes", "miercoles", "jueves", "viernes"]}
    assert _cuando_feria(mypes).endswith("de lunes a viernes")


def test_las_de_economia_social_y_solidaria_son_un_evento_por_feria_y_horario():
    ess = ferias_navidenas.cargar_ess()
    assert {f["nombre"] for f in ess} >= {"Feria Plaza de la Bandera", "Feria Peatonal Sarandí"}
    assert sum(f["nombre"] == "Feria Parque Batlle" for f in ess) == 1
    eventos = ferias_navidenas.eventos_ess(ess, hoy=date(2026, 12, 10))
    plaza33 = [e for e in eventos if e.titulo == "Feria Plaza de los 33"]
    assert len(plaza33) == 1  # las dos tandas (9 al 11 y 21 al 24) van juntas; el 9 ya pasó
    assert [f.inicio.day for f in plaza33[0].funciones] == [10, 11, 21, 22, 23, 24]
    assert (plaza33[0].funciones[0].inicio.hour, plaza33[0].funciones[0].fin.hour) == (10, 19)
    assert plaza33[0].descripcion_corta == "Organiza Colectivo Bonita."
    assert plaza33[0].ciclo == "Ferias de Economía Social y Solidaria 2026"
    assert all(e.id_externo.startswith("ess-") for e in eventos)
    assert not any(e.titulo == "Feria Plaza Huelga General" for e in eventos)  # fue el 4


def test_sin_fechas_saca_esos_dias_y_vuelve_despues(tmp_path):
    feria = {"id": "x", "nombre": "X", "desde": date(2026, 12, 20), "hasta": date(2026, 12, 27),
             "lat": -34.9, "lon": -56.16, "direccion": "Algún lado", "horario": ["18:00", "24:00"]}
    navidad = {date(2026, 12, 24), date(2026, 12, 25)}
    evento = ferias_navidenas.evento_de_la_feria(feria, date(2026, 12, 21))
    solo_navidad = ferias_navidenas.evento_de_la_feria({**feria, "desde": date(2026, 12, 24), "hasta": date(2026, 12, 25)},
                                                       date(2026, 12, 21))
    quedan = ferias_navidenas.sin_esos_dias([evento, solo_navidad], navidad)
    assert [f.inicio.day for f in quedan[0].funciones] == [21, 22, 23, 26, 27]
    assert len(quedan) == 1
    config = tmp_path / "ferias.toml"
    config.write_text("sin_fechas = [2026-12-24, 2026-12-25]\n", encoding="utf-8")
    assert ferias_navidenas.sin_fechas(config) == navidad
    nocturna = {**IDEAS, "desde": date(2026, 12, 4), "hasta": date(2027, 1, 5), "horario": ["18:00", "24:00"]}
    with pytest.MonkeyPatch.context() as m:
        m.setattr(ferias_navidenas, "sin_fechas", lambda ruta=None: navidad)
        assert _avisos_feria(nocturna) == [{"texto": "El 31 puede que no abra o que cambie el horario: confirmalo antes de ir",
                                            "fechas": ["2026-12-31"]}]
