import json
from datetime import datetime, timezone

import httpx
import pytest

import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "estadisticas_instagram", Path(__file__).parent.parent / "scripts" / "estadisticas_instagram.py")
est = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(est)

AHORA = datetime(2026, 12, 5, 16, 0, tzinfo=timezone.utc)  # 13 h de Uruguay


def meta(permisos=("instagram_basic", "instagram_manage_insights", "pages_read_engagement"), pedidos=None):
    """Una API de Meta de mentira: responde según la ruta y la métrica pedida."""
    def responder(pedido: httpx.Request) -> httpx.Response:
        ruta, q = pedido.url.path.split("/v27.0/")[-1], dict(pedido.url.params)
        if pedidos is not None:
            pedidos.append((ruta, q))
        if ruta == "debug_token":
            return httpx.Response(200, json={"data": {"scopes": list(permisos)}})
        if ruta == "me":
            return httpx.Response(200, json={"instagram_business_account": {"id": "17841"}})
        if ruta == "17841":
            return httpx.Response(200, json={"followers_count": 1234, "follows_count": 50, "media_count": 80})
        if ruta == "17841/insights" and q["metric"] == "follower_count":
            return httpx.Response(200, json={"data": [{"name": "follower_count", "period": "day", "values": [
                {"value": 41, "end_time": "2026-11-26T08:00:00+0000"},
                {"value": 7, "end_time": "2026-11-27T08:00:00+0000"}]}]})
        if ruta == "17841/insights" and q["metric"] == "follows_and_unfollows":
            return httpx.Response(200, json={"data": [{"name": "follows_and_unfollows", "total_value": {"breakdowns": [
                {"dimension_keys": ["follow_type"], "results": [
                    {"dimension_values": ["FOLLOWER"], "value": 9}, {"dimension_values": ["NON_FOLLOWER"], "value": 2}]}]}}]})
        if ruta == "17841/insights":
            return httpx.Response(200, json={"data": [
                {"name": m, "period": "day", "total_value": {"value": 100}} for m in q["metric"].split(",")]})
        if ruta == "17841/media":
            return httpx.Response(200, json={"data": [
                {"id": "1", "caption": "Bares\nNotables", "media_type": "CAROUSEL_ALBUM", "media_product_type": "FEED",
                 "permalink": "https://instagram.com/p/1", "timestamp": "2026-11-25T22:00:00+0000"},
                {"id": "2", "caption": "reel", "media_type": "VIDEO", "media_product_type": "REELS",
                 "permalink": "https://instagram.com/reel/2", "timestamp": "2026-11-10T22:00:00+0000"}]})
        if ruta == "17841/stories":
            return httpx.Response(200, json={"data": [
                {"id": "9", "media_type": "IMAGE", "permalink": "https://instagram.com/s/9", "timestamp": "2026-12-05T14:00:00+0000"}]})
        if ruta == "9/insights":
            return httpx.Response(400, json={"error": {"code": 10, "message": "(#10) Not enough viewers for the media to show insights"}})
        if ruta.endswith("/insights"):
            return httpx.Response(200, json={"data": [
                {"name": m, "period": "lifetime", "values": [{"value": 5}]} for m in q["metric"].split(",")]})
        return httpx.Response(404, json={"error": {"code": 100, "message": f"ruta rara {ruta}"}})
    return httpx.MockTransport(responder)


@pytest.fixture
def en_tmp(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("INSTAGRAM_TOKEN", "clave")
    return tmp_path


def test_guarda_dias_publicaciones_e_historias(en_tmp, monkeypatch):
    pedidos = []
    monkeypatch.setattr(est, "TRANSPORTE", meta(pedidos=pedidos))
    resumen = est.actualizar(AHORA)
    assert "1234 seguidores" in resumen
    dias = json.loads((est.CARPETA / "dias.json").read_text())
    assert dias["2026-11-26"]["follower_count"] == 41  # con la fecha de end_time, como follows_and_unfollows
    assert dias["2026-12-05"]["seguidores_total"] == 1234
    assert dias["2026-12-04"]["reach"] == 100 and dias["2026-12-04"]["follows"] == 9 and dias["2026-12-04"]["unfollows"] == 2
    posts = json.loads((est.CARPETA / "publicaciones.json").read_text())
    assert posts["1"]["tipo"] == "carrusel" and posts["1"]["follows"] == 5 and posts["1"]["texto"] == "Bares Notables"
    assert posts["2"]["tipo"] == "reel" and "follows" not in posts["2"]  # los reels no tienen esa métrica
    historias = json.loads((est.CARPETA / "historias.json").read_text())
    assert historias["9"]["hora"] == "11:00" and "reach" not in historias["9"]  # pocas vistas: sin números, sin fallar
    assert (est.CARPETA / "dias.csv").read_text().startswith("fecha,seguidores_total,seguidores_nuevos,dejaron_de_seguir,")
    filas = (est.CARPETA / "historias.csv").read_text().splitlines()
    assert filas[1].startswith("9,2026-12-05,11:00,")  # id, y después la fecha de verdad
    # No pide más días de los que corresponde: 15 que faltan + ayer y anteayer, 2 pedidos cada uno.
    por_dia = [q for r, q in pedidos if r == "17841/insights" and q.get("metric_type") == "total_value"]
    assert len(por_dia) == 2 * (est.DIAS_POR_CORRIDA + 2)


def test_la_segunda_corrida_completa_lo_que_falta_y_no_borra(en_tmp, monkeypatch):
    monkeypatch.setattr(est, "TRANSPORTE", meta())
    est.actualizar(AHORA)
    pedidos = []
    monkeypatch.setattr(est, "TRANSPORTE", meta(pedidos=pedidos))
    est.actualizar(AHORA)
    dias = json.loads((est.CARPETA / "dias.json").read_text())
    assert sum("reach" in fila for fila in dias.values()) == est.DIAS_ATRAS
    assert dias["2026-11-26"]["follower_count"] == 41


def test_sin_permiso_lo_dice_claro(en_tmp, monkeypatch):
    monkeypatch.setattr(est, "TRANSPORTE", meta(permisos=("instagram_basic", "pages_show_list")))
    with pytest.raises(est.SinPermiso, match="instagram_manage_insights"):
        est.actualizar(AHORA)
    assert not est.CARPETA.exists()
