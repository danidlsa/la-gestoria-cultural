import json
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx

from cartelera import lector_ia
from cartelera.modelo import Funcion
from cartelera.scrapers import instagram_bares as ig

MVD = ZoneInfo("America/Montevideo")
POST = {"id": "1", "caption": "Viernes 18 de diciembre, 20 h: Los Nadie", "permalink": "https://www.instagram.com/p/a/",
        "timestamp": "2026-12-14T15:00:00+0000", "media_type": "IMAGE", "media_url": "https://cdn.example/a.jpg"}
LECTURA = {"es_evento": True, "actividades": [{"titulo": "Los Nadie", "funciones": [{"dia": "2026-12-18", "hora": "21:00"}],
                                               "lugar": None, "direccion": None, "categoria": "musica"}]}


def _gemini(pedidos):
    def responder(pedido: httpx.Request) -> httpx.Response:
        pedidos.append(pedido)
        if pedido.url.path.endswith("/models"):
            return httpx.Response(200, json={"models": [
                {"name": "models/gemini-x-flash", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/gemini-x-flash-lite-preview", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/gemini-x-flash-lite", "supportedGenerationMethods": ["generateContent"]}]})
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(LECTURA)}]}}]})
    return httpx.MockTransport(responder)


def _imagenes():
    return httpx.Client(transport=httpx.MockTransport(lambda p: httpx.Response(200, content=b"jpg", headers={"content-type": "image/jpeg"})))


def test_sin_clave_no_hace_nada(monkeypatch, tmp_path):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(lector_ia, "LEIDOS", tmp_path / "ia.json")
    lector = lector_ia.Lector(_imagenes())
    assert lector.leer(POST, {"usuario": "theshannonuy"}, "The Shannon") is None
    lector.cerrar()
    assert not (tmp_path / "ia.json").exists()


def test_lee_cada_post_una_sola_vez(monkeypatch, tmp_path):
    monkeypatch.setenv("GEMINI_API_KEY", "clave")
    monkeypatch.delenv("GEMINI_MODELO", raising=False)
    monkeypatch.setattr(lector_ia, "LEIDOS", tmp_path / "ia.json")
    pedidos = []
    lector = lector_ia.Lector(_imagenes(), transport=_gemini(pedidos))
    assert lector.modelo == "gemini-x-flash-lite"  # el estable, no el de prueba
    lectura = lector.leer(POST, {"usuario": "theshannonuy"}, "The Shannon")
    assert lectura["actividades"][0]["titulo"] == "Los Nadie"
    cuerpo = json.loads(pedidos[-1].content)
    assert cuerpo["contents"][0]["parts"][1]["inline_data"]["mime_type"] == "image/jpeg"  # con el afiche
    lector.cerrar()
    otra = lector_ia.Lector(_imagenes(), transport=_gemini(pedidos))
    antes = len(pedidos)
    assert otra.leer(POST, {"usuario": "theshannonuy"}, "The Shannon") == lectura
    assert len(pedidos) == antes  # ya estaba leído


def test_si_google_corta_frena_la_corrida(monkeypatch, tmp_path):
    monkeypatch.setenv("GEMINI_API_KEY", "clave")
    monkeypatch.setenv("GEMINI_MODELO", "modelo")
    monkeypatch.setattr(lector_ia, "LEIDOS", tmp_path / "ia.json")
    pedidos = []
    transporte = httpx.MockTransport(lambda p: pedidos.append(p) or httpx.Response(429, json={}))
    lector = lector_ia.Lector(_imagenes(), transport=transporte)
    assert lector.leer(POST, {"usuario": "a"}, "A") is None
    assert lector.leer({**POST, "id": "2"}, {"usuario": "a"}, "A") is None
    assert len(pedidos) == 1


def test_lo_que_la_ia_lee_va_al_aviso():
    funcion = [Funcion(inicio=datetime(2026, 12, 18, 20, 0, tzinfo=MVD))]
    ia = lector_ia.para_el_borrador(LECTURA, "2026-12-18")
    assert ig.lectura_de_la_ia(ia, funcion) == "  GG: **Los Nadie** · 21:00 · musica · ⚠️ otra hora\n"
    funcion = [Funcion(inicio=datetime(2026, 12, 18, 21, 0, tzinfo=MVD))]
    assert "⚠️" not in ig.lectura_de_la_ia(ia, funcion)
    assert "no encuentra este día" in ig.lectura_de_la_ia(lector_ia.para_el_borrador(LECTURA, "2026-12-19"), funcion)
    no_es = lector_ia.para_el_borrador({"es_evento": False, "motivo": "horario de fiestas", "actividades": []}, "2026-12-24")
    assert ig.lectura_de_la_ia(no_es, funcion) == "  GG ⚠️ no es un evento: horario de fiestas\n"
    assert ig.lectura_de_la_ia(None, funcion) == ""


def test_el_renglon_de_la_ia_no_cambia_lo_aprobado():
    cuerpo = ("- [x] **The Shannon: LOS NADIE** <!-- ig:theshannonuy-20261218 -->\n"
              "  GG: **Otro título** · 21:00 · musica · ⚠️ otra hora\n")
    aprobados, _ = ig.leer_casillas([cuerpo])
    assert aprobados == {"theshannonuy-20261218": "The Shannon: LOS NADIE"}
