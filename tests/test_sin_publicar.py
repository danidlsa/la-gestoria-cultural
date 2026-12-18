"""El aviso de eventos aprobados en "Agregá tu evento" que no salen en el sitio."""

import json

from cartelera import sin_publicar

FUENTE = {
    "errores": [
        "Despedimos el año en La Cuarenta: aprobado pero no se publica: falta el link (dice «x@hotmail.com»)",
        "Taller: no se pudo bajar el afiche (ReadTimeout)",  # este entra igual, sin afiche
    ],
    "eventos": [
        {"id_externo": "aaa", "titulo": "Publicado", "lugar": {"nombre": "Sala A"},
         "funciones": [{"inicio": "2026-11-12T20:00:00-03:00"}]},
        {"id_externo": "bbb", "titulo": "Sin ubicar", "lugar": {"nombre": "Bar Nuevo"},
         "funciones": [{"inicio": "2026-11-12T20:00:00-03:00"}]},
        {"id_externo": "ccc", "titulo": "Ya pasó", "lugar": {"nombre": "Sala C"},
         "funciones": [{"inicio": "2026-10-01T20:00:00-03:00"}]},
    ],
}
EVENTOS = {"eventos": [{"fuentes": [{"fuente": "propuestos", "id_externo": "aaa"}]}]}


def test_los_que_faltan_y_por_que(ahora):
    items = sin_publicar.sin_publicar(FUENTE, EVENTOS, ahora)
    assert [i["titulo"] for i in items] == ["Despedimos el año en La Cuarenta", "Sin ubicar"]
    assert items[0]["motivo"] == "falta el link (dice «x@hotmail.com»)"
    assert "Bar Nuevo" in items[1]["motivo"]


def test_sin_eventos_json_no_acusa_a_todos(ahora):
    assert [i["titulo"] for i in sin_publicar.sin_publicar(FUENTE, {}, ahora)] == ["Despedimos el año en La Cuarenta"]


def test_issue_nuevo_y_comentario_cuando_se_suma_uno(monkeypatch, tmp_path, ahora):
    fuente, eventos = tmp_path / "propuestos.json", tmp_path / "eventos.json"
    fuente.write_text(json.dumps(FUENTE), encoding="utf-8")
    eventos.write_text(json.dumps(EVENTOS), encoding="utf-8")
    monkeypatch.setattr(sin_publicar, "FUENTE", fuente)
    monkeypatch.setattr(sin_publicar, "EVENTOS", eventos)
    monkeypatch.setenv("GH_TOKEN", "x")
    monkeypatch.setenv("GH_REPO", "danidlsa/la-gestoria-cultural")
    monkeypatch.setattr(sin_publicar.subprocess, "run", lambda *a, **k: None)
    llamadas, abiertos = [], []
    monkeypatch.setattr(sin_publicar, "_gh", lambda *a: llamadas.append(a) or json.dumps(abiertos))

    sin_publicar.avisar(en_github=True, ahora=ahora)
    creado = llamadas[-1]
    assert creado[:2] == ("issue", "create") and "--assignee" in creado and "danidlsa" in creado

    # Ya abierto con uno solo: se actualiza y se comenta el nuevo.
    abiertos.append({"number": 9, "body": sin_publicar.cuerpo(sin_publicar.sin_publicar(FUENTE, EVENTOS, ahora)[:1])})
    llamadas.clear()
    sin_publicar.avisar(en_github=True, ahora=ahora)
    assert [c[:2] for c in llamadas[1:]] == [("issue", "edit"), ("issue", "comment")]

    # Sin ninguno: se cierra.
    fuente.write_text('{"corrida": "x", "errores": [], "eventos": []}', encoding="utf-8")
    llamadas.clear()
    sin_publicar.avisar(en_github=True, ahora=ahora)
    assert llamadas[-1][:2] == ("issue", "close")
