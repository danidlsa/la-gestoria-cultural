import json
import re
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

import httpx
import pytest

from cartelera import formularios as f
from cartelera.scrapers import instagram_bares as ig

MVD = ZoneInfo("America/Montevideo")
AHORA = datetime(2026, 12, 3, 17, 0, tzinfo=MVD)


def cuerpo_de_formulario(campos: dict[str, str], valores: dict[str, str]) -> str:
    """Como arma GitHub el cuerpo del issue: un "### label" por campo, y "_No response_" si quedó vacío."""
    partes = []
    for clave, titulo in campos.items():
        valor = valores.get(clave, "")
        if clave == "descartar":
            valor = f"- [{'X' if valor else ' '}] No va en la cartelera"
        partes.append(f"### {titulo}\n\n{valor or '_No response_'}")
    return "\n\n".join(partes)


def desde_el_link(link: str) -> dict[str, str]:
    return {k: v[0] for k, v in parse_qs(urlparse(link).query).items()}


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "bares.toml").write_text('[[bar]]\nusuario = "elbar"\nnombre = "El Bar"\ndireccion = "Ejido 1234"\n')
    monkeypatch.setattr(ig, "CONFIG", tmp_path / "bares.toml")
    monkeypatch.setattr(ig, "lugares_conocidos", lambda: None)
    llamados = []

    def gh(*argumentos, entrada=None):
        llamados.append((argumentos, entrada))
        return ""
    monkeypatch.setattr(f, "gh", gh)
    monkeypatch.setattr(f.subprocess, "run", lambda *a, **k: None)
    monkeypatch.setenv("GH_REPO", "duena/repo")
    return llamados


def borrador(**cambios):
    b = {"id": "elbar-20261205", "usuario": "elbar", "titulo": "El Bar: Jazz", "lugar": "El Bar", "direccion": "Ejido 1234",
         "texto": "Sábado 5, 21 h: jazz", "url": "https://www.instagram.com/p/abc/", "categoria": None,
         "funciones": [{"inicio": "2026-12-05T21:00:00-03:00", "sin_hora": False},
                       {"inicio": "2026-12-12T21:00:00-03:00", "sin_hora": False}]}
    return {**b, **cambios}


def test_el_renglon_trae_un_link_con_lo_que_va_a_salir(repo):
    renglon_links = next(l for l in ig.renglon_del_borrador(borrador(), AHORA).splitlines() if "✏️" in l)
    corregir, releer = re.findall(r"\]\((https://[^)]+)\)", renglon_links)
    link = desde_el_link(corregir)
    # Los campos van vacíos (GitHub pisa lo que se edita en un campo completado por el link): lo actual, en el título.
    assert link == {"template": "corregir-borrador.yml", "id": "elbar-20261205",
                    "title": "Corregir: El Bar: Jazz · 5/12 21:00 · El Bar · musica"}
    # Al lado, el de releer con GG.
    assert "🔁 [releer con GG](" in renglon_links
    assert desde_el_link(releer) == {"template": "releer-borrador.yml", "id": "elbar-20261205",
                                     "title": "Releer con GG: El Bar: Jazz · 5/12 21:00"}


def test_corregir_solo_lo_que_cambio(repo, monkeypatch):
    ig.guardar_borradores({"elbar-20261205": borrador()})
    aviso = ig.renglon_del_borrador(borrador(), AHORA) + "\n" + ig.renglon_del_borrador(borrador(id="elbar-20261219"), AHORA)
    monkeypatch.setattr(ig, "avisos_en_github", lambda: [{"number": 7, "state": "OPEN", "body": aviso}])
    valores = desde_el_link(f.link_para_corregir(borrador(), AHORA))

    # Sin cambios: no se guarda nada (y las dos fechas siguen).
    assert "No cambiaste nada" in f.corregir(9, cuerpo_de_formulario(f.CAMPOS_CORREGIR, valores), AHORA)
    assert ig.correcciones_del_formulario() == {}

    # Otro título y otra hora.
    nuevos = {**valores, "titulo": "El Bar: Trío de jazz", "hora": "22.30"}
    respuesta = f.corregir(9, cuerpo_de_formulario(f.CAMPOS_CORREGIR, nuevos), AHORA)
    assert "Listo" in respuesta
    assert ig.correcciones_del_formulario() == {"elbar-20261205": {
        "titulo": "El Bar: Trío de jazz", "inicio": "2026-12-05T22:30:00-03:00", "sin_hora": False}}
    evento = ig.evento_de(borrador(), AHORA)
    assert evento.titulo == "El Bar: Trío de jazz" and [x.inicio.hour for x in evento.funciones] == [22]
    # El renglón del aviso se actualiza y queda tildado; el otro borrador no se toca.
    ((args, cuerpo),) = [(a, e) for a, e in repo if a[:2] == ("issue", "edit")]
    assert args[2] == "7"
    aprobados, avisados = ig.leer_casillas([cuerpo])
    assert aprobados == {"elbar-20261205": "El Bar: Trío de jazz"} and avisados == {"elbar-20261205", "elbar-20261219"}
    assert cuerpo.count("✏️") == 2

    # Las correcciones del formulario mandan sobre las del toml.
    with open(ig.CONFIG, "a") as archivo:
        archivo.write('\n[[correccion]]\nid = "elbar-20261205"\ntitulo = "Del toml"\ncategoria = "fiesta"\n')
    assert ig.correcciones()["elbar-20261205"]["titulo"] == "El Bar: Trío de jazz"
    assert ig.correcciones()["elbar-20261205"]["categoria"] == "fiesta"


def test_corregir_el_lugar_el_dia_sin_hora_y_descartar(repo, monkeypatch):
    ig.guardar_borradores({"elbar-20261205": borrador()})
    monkeypatch.setattr(ig, "avisos_en_github", lambda: [])
    valores = desde_el_link(f.link_para_corregir(borrador(), AHORA))
    f.corregir(9, cuerpo_de_formulario(f.CAMPOS_CORREGIR, {
        **valores, "dia": "6/12", "hora": "sin hora", "lugar": "Plaza Fabini", "direccion": "", "categoria": "Fiesta"}), AHORA)
    evento = ig.evento_de(borrador(), AHORA)
    assert evento.lugar.nombre == "Plaza Fabini" and evento.lugar.direccion is None and evento.categoria == "fiesta"
    ((funcion,),) = [evento.funciones]
    assert funcion.sin_hora and funcion.inicio.day == 6

    ig.CORRECCIONES_FORMULARIO.unlink()
    f.corregir(9, cuerpo_de_formulario(f.CAMPOS_CORREGIR, {**valores, "dia": "7/12"}), AHORA)
    assert [(x.inicio.day, x.inicio.hour) for x in ig.evento_de(borrador(), AHORA).funciones] == [(7, 21)]

    with pytest.raises(ValueError, match="categoría"):
        f.corregir(9, cuerpo_de_formulario(f.CAMPOS_CORREGIR, {**valores, "categoria": "rock"}), AHORA)
    with pytest.raises(ValueError, match="hora"):
        f.corregir(9, cuerpo_de_formulario(f.CAMPOS_CORREGIR, {**valores, "hora": "a la noche"}), AHORA)

    assert "no se publica" in f.corregir(9, cuerpo_de_formulario(f.CAMPOS_CORREGIR, {**valores, "descartar": "x"}), AHORA)
    assert ig.evento_de(borrador(), AHORA) is None


def test_los_avisos_viejos_reciben_el_link(repo):
    viejo = "\n".join(l for l in ig.renglon_del_borrador(borrador(), AHORA).splitlines() if "✏️" not in l) + "\n"
    nuevo = f.agregar_links(viejo, {"elbar-20261205": borrador()}, AHORA)
    assert nuevo.count("✏️ [corregir](https://github.com/duena/repo/issues/new?") == 1
    assert f.agregar_links(nuevo, {"elbar-20261205": borrador()}, AHORA) == nuevo
    # Un link de la primera versión (con los campos completados) se rehace.
    viejo_link = nuevo.replace("&id=elbar-20261205", "&id=elbar-20261205&titulo=El%20Bar%3A%20Jazz")
    assert f.agregar_links(viejo_link, {"elbar-20261205": borrador()}, AHORA) == nuevo
    # Y uno que quedó entre comillas de código (no se puede tocar), también; el pie que se coló, se va.
    links = next(l for l in nuevo.splitlines() if "✏️" in l)
    roto = nuevo.replace(links, f"  ✏️ `` [corregir]({f.link_para_corregir(borrador(), AHORA)}) ``")
    roto += "\n\n---\n_Generated by [Claude Code](https://claude.ai/code)_"
    assert f.agregar_links(roto, {"elbar-20261205": borrador()}, AHORA) == nuevo


POST = {"id": "55", "caption": "FIESTA DE FIN DE AÑO 🎉\nSábado 12 de diciembre, 23 h\n📍 Club Atlético Goes",
        "media_type": "VIDEO", "permalink": "https://www.instagram.com/reel/XyZ_1/", "timestamp": "2026-12-01T15:00:00+0000"}


def con_meta(monkeypatch, respuesta):
    monkeypatch.setenv("INSTAGRAM_TOKEN", "clave")

    def responder(pedido: httpx.Request) -> httpx.Response:
        if pedido.url.path.endswith("/me"):
            return httpx.Response(200, json={"instagram_business_account": {"id": "999"}})
        return httpx.Response(200, json=respuesta)
    monkeypatch.setattr(ig, "TRANSPORTE", httpx.MockTransport(responder))


def test_sumar_un_post_suelto(repo, monkeypatch):
    con_meta(monkeypatch, {"business_discovery": {"name": "Colectivo Fiesta", "media": {"data": [POST]}}})
    cuerpo = cuerpo_de_formulario(f.CAMPOS_SUMAR, {"link": "https://www.instagram.com/reel/XyZ_1/?igsh=abc",
                                                   "cuenta": "@ColectivoFiesta"})
    renglones, comentario = f.sumar(11, cuerpo, AHORA)
    assert "Listo" in comentario
    ((id_, suelto),) = ig.cargar_sueltos().items()
    assert id_ == "colectivofiesta-20261212" and suelto["lugar"] == "Club Atlético Goes" and suelto["suelto"]
    # El renglón va tildado: con el formulario como aviso, la corrida siguiente lo publica.
    assert ig.leer_casillas([renglones])[0] == {id_: "Colectivo Fiesta: FIESTA DE FIN DE AÑO"}

    monkeypatch.setattr(ig, "avisos_en_github", lambda: [{"number": 11, "state": "CLOSED", "body": f"{cuerpo}\n\n---\n\n{renglones}"}])
    con_meta(monkeypatch, {"business_discovery": {"name": "El Bar", "media": {"data": []}}})
    eventos, _ = ig.scrapear(None, AHORA)
    assert [e.id_externo for e in eventos] == [id_]


def test_sumar_sin_fecha_en_el_post_o_de_una_cuenta_personal(repo, monkeypatch):
    sin_fecha = {**POST, "caption": "Se viene la fiesta 🎉"}
    con_meta(monkeypatch, {"business_discovery": {"name": "Colectivo", "media": {"data": [sin_fecha]}}})
    base = {"link": "https://www.instagram.com/p/XyZ_1/", "cuenta": "colectivo"}
    with pytest.raises(ValueError, match="fecha"):
        f.sumar(11, cuerpo_de_formulario(f.CAMPOS_SUMAR, base), AHORA)
    f.sumar(11, cuerpo_de_formulario(f.CAMPOS_SUMAR, {**base, "dia": "12/12", "hora": "23", "lugar": "Club Goes"}), AHORA)
    evento = ig.evento_de(ig.cargar_sueltos()["colectivo-20261212"], AHORA)
    assert evento.lugar.nombre == "Club Goes" and evento.funciones[0].inicio.hour == 23

    con_meta(monkeypatch, {"error": {"message": "Invalid user id", "code": 110}})
    with pytest.raises(ValueError, match="personal"):
        f.sumar(12, cuerpo_de_formulario(f.CAMPOS_SUMAR, {**base, "cuenta": "persona"}), AHORA)
    f.sumar(12, cuerpo_de_formulario(f.CAMPOS_SUMAR, {**base, "cuenta": "persona", "titulo": "Fiesta en lo de Ana",
                                                      "dia": "13/12", "lugar": "Casa Ana", "direccion": "Gaboto 1500"}), AHORA)
    evento = ig.evento_de(ig.cargar_sueltos()["persona-20261213"], AHORA)
    assert evento.titulo == "Fiesta en lo de Ana" and evento.funciones[0].sin_hora
    assert evento.lugar.direccion == "Gaboto 1500"

    with pytest.raises(ValueError, match="cuenta"):
        f.sumar(13, cuerpo_de_formulario(f.CAMPOS_SUMAR, {"link": "https://www.instagram.com/p/XyZ_1/"}), AHORA)


def test_procesar_solo_lo_de_la_duena(repo, monkeypatch):
    monkeypatch.setattr(ig, "avisos_en_github", lambda: [])
    issue = {"number": 3, "title": "Corregir: algo", "body": "### Borrador (no lo cambies)\n\nnada", "labels": [],
             "user": {"login": "otra"}}
    evento = {"issue": issue, "repository": {"owner": {"login": "duena"}}}
    assert f.procesar(evento, AHORA) is None
    evento["issue"] = {**issue, "user": {"login": "duena"}}
    assert "no encuentro" in f.procesar(evento, AHORA)  # contesta con el error y deja el formulario abierto
    ((args, texto),) = [(a, e) for a, e in repo if a[:2] == ("issue", "comment")]
    assert "No pude" in texto and not [a for a, _ in repo if a[:2] == ("issue", "close")]
    evento["issue"] = {**issue, "user": {"login": "duena"}, "body": issue["body"] + "\n" + f.PROCESADO}
    assert f.procesar(evento, AHORA) is None


def test_la_cuenta_sale_de_la_pagina_del_post(repo, monkeypatch):
    pagina = '<meta property="og:url" content="https://www.instagram.com/colectivo.fiesta/p/XyZ_1/" />'

    def responder(pedido: httpx.Request) -> httpx.Response:
        if pedido.url.host == "www.instagram.com":
            return httpx.Response(200, text=pagina)
        if pedido.url.path.endswith("/me"):
            return httpx.Response(200, json={"instagram_business_account": {"id": "999"}})
        assert "username(colectivo.fiesta)" in pedido.url.params["fields"]
        return httpx.Response(200, json={"business_discovery": {"name": "Colectivo", "media": {"data": [POST]}}})
    monkeypatch.setenv("INSTAGRAM_TOKEN", "clave")
    monkeypatch.setattr(ig, "TRANSPORTE", httpx.MockTransport(responder))
    f.sumar(11, cuerpo_de_formulario(f.CAMPOS_SUMAR, {"link": "https://www.instagram.com/reel/XyZ_1/?igsh=abc"}), AHORA)
    assert list(ig.cargar_sueltos()) == ["colectivo.fiesta-20261212"]

    pagina = "<html>Iniciá sesión</html>"
    with pytest.raises(ValueError, match="cuenta"):
        f.sumar(12, cuerpo_de_formulario(f.CAMPOS_SUMAR, {"link": "https://www.instagram.com/p/XyZ_1/"}), AHORA)


EMBED = ('<div class="Header"><a class="UsernameLink"><span class="UsernameText">espacio.x</span></a></div>'
         '<img class="EmbeddedMediaImage" alt="Publicación" src="https://cdn.example/afiche.jpg?a=1&amp;b=2">'
         '<div class="Caption"><a class="CaptionUsername" href="https://www.instagram.com/espacio.x/">espacio.x</a>'
         '<br><br>Muestra de fin de año<br>Sábado 12 de diciembre, 19 h &amp; brindis <a href="/otra/">@otra</a></div>'
         '<div class="Footer">Agrega un comentario...</div>')


def test_la_pagina_para_insertar_trae_cuenta_texto_y_afiche(repo, monkeypatch):
    pedidos = []

    def responder(pedido: httpx.Request) -> httpx.Response:
        pedidos.append(str(pedido.url))
        if pedido.url.path.endswith("/embed/captioned/"):
            return httpx.Response(200, text=EMBED)
        return httpx.Response(200, text="<html>Iniciá sesión</html>")
    monkeypatch.setattr(ig, "TRANSPORTE", httpx.MockTransport(responder))
    assert f.pagina_del_post("XyZ_1") == {"usuario": "espacio.x", "imagen": "https://cdn.example/afiche.jpg?a=1&b=2",
                                          "texto": "Muestra de fin de año\nSábado 12 de diciembre, 19 h & brindis @otra"}
    assert pedidos == ["https://www.instagram.com/p/XyZ_1/embed/captioned/"]  # con la cuenta ya alcanza


def test_sumar_de_una_cuenta_personal_sin_escribir_nada(repo, monkeypatch):
    """Ni la cuenta ni el día: la cuenta y el texto salen de la página para insertar, y el post se lee con las reglas."""
    monkeypatch.setenv("INSTAGRAM_TOKEN", "clave")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    def responder(pedido: httpx.Request) -> httpx.Response:
        if pedido.url.host == "www.instagram.com":
            return httpx.Response(200, text=EMBED if pedido.url.path.endswith("/embed/captioned/") else "")
        if pedido.url.path.endswith("/me"):
            return httpx.Response(200, json={"instagram_business_account": {"id": "999"}})
        return httpx.Response(200, json={"error": {"message": "Invalid user id", "code": 110}})
    monkeypatch.setattr(ig, "TRANSPORTE", httpx.MockTransport(responder))
    _, comentario = f.sumar(14, cuerpo_de_formulario(f.CAMPOS_SUMAR, {"link": "https://www.instagram.com/p/XyZ_1/?igsh=x"}), AHORA)
    assert "Listo" in comentario and "GG" not in comentario
    ((id_, suelto),) = ig.cargar_sueltos().items()
    assert id_ == "espacio.x-20261212" and suelto["funciones"][0]["inicio"] == "2026-12-12T19:00:00-03:00"


def test_sumar_con_gg(repo, monkeypatch):
    """Con la clave, el post lo lee GG: el título, los días y el lugar que dice el afiche, aunque el texto no los traiga."""
    monkeypatch.setenv("GEMINI_API_KEY", "clave")
    monkeypatch.setenv("GEMINI_MODELO", "gemini-x-flash-lite")
    monkeypatch.setattr(f.lector_ia, "LEIDOS", ia_json := Path("ia.json"))
    lectura = {"es_evento": True, "actividades": [
        {"titulo": "Hiedra se mueve", "funciones": [{"dia": "2026-12-08", "hora": "19:30"}, {"dia": "2026-12-09", "hora": None}],
         "lugar": "Espacio Hiedra", "direccion": "Juan Ramón Gómez 3171", "categoria": "exposicion"},
        {"titulo": "Algo que ya pasó", "funciones": [{"dia": "2026-11-20", "hora": "20:00"}], "categoria": "teatro"}]}
    pedidos = []

    def responder(pedido: httpx.Request) -> httpx.Response:
        pedidos.append(pedido)
        if pedido.url.host == "generativelanguage.googleapis.com":
            return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(lectura)}]}}]})
        if pedido.url.host == "cdn.example":
            return httpx.Response(200, content=b"jpg", headers={"content-type": "image/jpeg"})
        if pedido.url.path.endswith("/me"):
            return httpx.Response(200, json={"instagram_business_account": {"id": "999"}})
        post = {**POST, "caption": "Se viene 🌿 Les esperamos", "media_type": "IMAGE", "media_url": "https://cdn.example/a.jpg"}
        return httpx.Response(200, json={"business_discovery": {"name": "Colectivo", "media": {"data": [post]}}})
    monkeypatch.setenv("INSTAGRAM_TOKEN", "clave")
    monkeypatch.setattr(ig, "TRANSPORTE", httpx.MockTransport(responder))
    _, comentario = f.sumar(15, cuerpo_de_formulario(f.CAMPOS_SUMAR, {"link": "https://www.instagram.com/p/XyZ_1/",
                                                                             "cuenta": "colectivo"}), AHORA.replace(day=7))
    assert "(lo leyó GG)" in comentario and "IA" not in comentario
    ((id_, suelto),) = ig.cargar_sueltos().items()
    assert id_ == "colectivo-20261208" and len(suelto["funciones"]) == 2
    evento = ig.evento_de(suelto, AHORA.replace(day=7))
    assert evento.lugar.nombre == "Espacio Hiedra" and evento.lugar.direccion == "Juan Ramón Gómez 3171"
    assert evento.categoria == "exposicion" and "Hiedra se mueve" in evento.titulo
    assert not ia_json.exists()  # lo leído no se guarda: ia.json es de la corrida grande
    # El afiche fue con el pedido a GG.
    gg = next(p for p in pedidos if p.url.host == "generativelanguage.googleapis.com")
    assert "inline_data" in gg.content.decode()


# --- Releer con GG ---------------------------------------------------------------------------------------------------


def con_gg(monkeypatch, lectura, pedidos=None):
    monkeypatch.setenv("GEMINI_API_KEY", "clave")
    monkeypatch.setenv("GEMINI_MODELO", "gemini-x-flash-lite")
    monkeypatch.setattr(f.lector_ia, "LEIDOS", Path("ia.json"))

    def responder(pedido: httpx.Request) -> httpx.Response:
        if pedidos is not None:
            pedidos.append(pedido)
        if pedido.url.host == "generativelanguage.googleapis.com":
            return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(lectura)}]}}]})
        return httpx.Response(200, content=b"jpg", headers={"content-type": "image/jpeg"})
    monkeypatch.setattr(ig, "TRANSPORTE", httpx.MockTransport(responder))


def para_releer(b=None):
    return cuerpo_de_formulario(f.CAMPOS_RELEER, desde_el_link(f.link_para_releer(b or borrador(), AHORA)))


def test_releer_con_gg(repo, monkeypatch):
    b = borrador(titulo="El Bar: Sábado 5", publicado="2026-12-01T12:00:00-03:00", imagen="https://cdn.example/a.jpg",
                 funciones=[{"inicio": "2026-12-05T00:00:00-03:00", "sin_hora": True}])
    ig.guardar_borradores({b["id"]: b})
    aviso = ig.renglon_del_borrador(b, AHORA)
    monkeypatch.setattr(ig, "avisos_en_github", lambda: [{"number": 7, "state": "OPEN", "body": aviso}])
    # Una corrección vieja (a mano) de la hora: GG la puede cambiar.
    f.guardar_correccion(b["id"], {"inicio": "2026-12-05T20:00:00-03:00", "sin_hora": False})
    pedidos = []
    con_gg(monkeypatch, {"es_evento": True, "actividades": [
        {"titulo": "Noche de jazz con el Trío Ejido", "funciones": [{"dia": "2026-12-05", "hora": "21:30"}],
         "lugar": "El Bar", "direccion": None, "categoria": "musica"}]}, pedidos)
    respuesta = f.releer(9, para_releer(b), AHORA)
    assert respuesta.startswith("Listo ✅ GG lo leyó así")
    assert ig.correcciones_del_formulario()[b["id"]] == {
        "titulo": "El Bar: Noche de jazz con el Trío Ejido", "inicio": "2026-12-05T21:30:00-03:00", "sin_hora": False}
    evento = ig.evento_de(b, AHORA)
    assert evento.lugar.nombre == "El Bar" and evento.lugar.direccion == "Ejido 1234"  # el mismo lugar: no se toca
    assert any(p.url.host == "cdn.example" for p in pedidos)  # con el afiche
    ((args, cuerpo),) = [(a, e) for a, e in repo if a[:2] == ("issue", "edit")]
    assert args[2] == "7"
    assert ig.leer_casillas([cuerpo])[0] == {b["id"]: "El Bar: Noche de jazz con el Trío Ejido"}
    assert "IA" not in respuesta + cuerpo


def test_releer_otro_lugar_y_lo_que_no_se_puede(repo, monkeypatch):
    b = borrador(publicado="2026-12-01T12:00:00-03:00")
    ig.guardar_borradores({b["id"]: b})
    monkeypatch.setattr(ig, "avisos_en_github", lambda: [])
    con_gg(monkeypatch, {"es_evento": True, "actividades": [
        {"titulo": "Jazz", "funciones": [{"dia": "2026-12-05", "hora": "21:00"}, {"dia": "2026-12-12", "hora": "21:00"}],
         "lugar": "Plaza Fabini", "direccion": "Av. 18 de Julio y Río Negro", "categoria": "musica"}]})
    f.releer(9, para_releer(b), AHORA)
    # Las dos funciones son las mismas: quedan las dos; el lugar con dirección, sí.
    evento = ig.evento_de(b, AHORA)
    assert len(evento.funciones) == 2
    assert evento.lugar.nombre == "Plaza Fabini" and evento.lugar.direccion == "Av. 18 de Julio y Río Negro"

    con_gg(monkeypatch, {"es_evento": False, "motivo": "horario de fiestas", "actividades": []})
    with pytest.raises(ValueError, match="GG no encontró"):
        f.releer(9, para_releer(b), AHORA)
    monkeypatch.delenv("GEMINI_API_KEY")
    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        f.releer(9, para_releer(b), AHORA)


def test_releer_se_procesa_desde_el_workflow(repo, monkeypatch):
    b = borrador(publicado="2026-12-01T12:00:00-03:00")
    ig.guardar_borradores({b["id"]: b})
    monkeypatch.setattr(ig, "avisos_en_github", lambda: [])
    con_gg(monkeypatch, {"es_evento": True, "actividades": [
        {"titulo": "Jazz en vivo", "funciones": [{"dia": "2026-12-05", "hora": "21:00"}], "categoria": "musica"}]})
    titulo = desde_el_link(f.link_para_releer(b, AHORA))["title"]
    evento = {"issue": {"number": 9, "title": titulo, "body": para_releer(b), "user": {"login": "duena"}, "labels": []},
              "repository": {"owner": {"login": "duena"}}}
    assert f.procesar(evento, AHORA) == "releer #9: ok"
    assert ("issue", "close", "9") in [a for a, _ in repo]
    assert any("--add-label" in a and "releer-borrador" in a for a, _ in repo)
