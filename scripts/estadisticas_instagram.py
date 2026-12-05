"""Estadísticas de la cuenta de Instagram de La Gestoría, guardadas día a día en el repo privado del histórico.

No es parte de la página: no la usa el sitio ni la cartelera. Vive en este repo solo porque acá está la clave de Meta
(el secreto INSTAGRAM_TOKEN, la misma que lee los bares). Lo corre el workflow instagram.yml, que clona el repo privado
(con la misma llave que el histórico), corre esto y sube el resultado allá. En el repo público no queda ninguna cifra.

    uv run python scripts/estadisticas_instagram.py --dir CLON_DEL_REPO_PRIVADO

Meta solo deja ver los seguidores diarios de los últimos 30 días y las métricas de las historias durante 24 horas, así
que corre dos veces por día y va sumando a lo que ya había, sin borrar nada. En `instagram/` del repo privado:

- `dias.json` (y `dias.csv`): por día, seguidores nuevos, seguidores que se fueron, alcance, vistas, interacciones,
  toques en el link del perfil y el total de seguidores (este último solo desde que corre: Meta no da el de días pasados).
- `publicaciones.json` (y `.csv`): cada post y reel con su alcance, vistas, me gusta, comentarios, guardados,
  compartidos, visitas al perfil y seguidores que trajo. Los de los últimos DIAS_PUBLICACIONES días se vuelven a leer
  en cada corrida (siguen sumando); los más viejos quedan con su última lectura.
- `historias.json` (y `.csv`): cada historia con su alcance, vistas, respuestas y seguidores que trajo, con la última
  lectura antes de que venza.

Necesita que la clave tenga el permiso instagram_manage_insights. Si no lo tiene, falla con un mensaje que lo dice.

Días: los seguidores nuevos (follower_count) vienen por día de California (Meta corta a medianoche del Pacífico, las
5 de la mañana de Uruguay); el resto se pide por día de Uruguay.
"""

import argparse
import csv
import json
import logging
import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import httpx

GRAPH = "https://graph.facebook.com/v27.0"
CODIGOS_DE_LIMITE = {4, 17, 32, 613}  # Meta cortó por cantidad de pedidos
USER_AGENT = "CarteleraMVD/0.1 (+https://github.com/danidlsa/la-gestoria-cultural)"
CARPETA = Path("instagram")  # dentro del clon del repo privado (main la cambia según --dir)
UY = timezone(timedelta(hours=-3))
DIAS_ATRAS = 29  # Meta da hasta 30 días hacia atrás; uno de margen
DIAS_POR_CORRIDA = 15  # días a rellenar por corrida (2 pedidos por día): no gastar el límite que usan los bares
DIAS_PUBLICACIONES = 45  # posts más nuevos que esto se releen en cada corrida
PERMISO = "instagram_manage_insights"

# Por día (total_value). follows_and_unfollows va aparte porque lleva desglose.
METRICAS_DIA = ["reach", "views", "accounts_engaged", "total_interactions", "likes", "comments", "saves", "shares",
                "profile_links_taps"]
METRICAS_POST = ["reach", "views", "likes", "comments", "saved", "shares", "total_interactions"]
METRICAS_SOLO_FEED = ["profile_visits", "follows"]  # no las tienen los reels
METRICAS_HISTORIA = ["reach", "views", "replies", "shares", "total_interactions", "profile_visits", "follows"]

NOMBRES = {  # en los CSV, en castellano
    "follower_count": "seguidores_nuevos", "follows": "seguidores_que_trajo", "unfollows": "dejaron_de_seguir",
    "reach": "alcance", "views": "vistas", "accounts_engaged": "cuentas_que_interactuaron",
    "total_interactions": "interacciones", "likes": "me_gusta", "comments": "comentarios", "saves": "guardados",
    "saved": "guardados", "shares": "compartidos", "profile_links_taps": "toques_link_perfil",
    "profile_visits": "visitas_al_perfil", "replies": "respuestas", "seguidores_total": "seguidores_total",
}

TRANSPORTE = None  # en los tests, respuestas simuladas
log = logging.getLogger(__name__)


class SinPermiso(RuntimeError):
    pass


class Cliente:
    """GET a la API de Meta, con la clave en un encabezado (no en la dirección, para que no quede en ningún registro)."""

    def __init__(self, token: str):
        self.http = httpx.Client(timeout=30, transport=TRANSPORTE,
                                 headers={"User-Agent": USER_AGENT, "Authorization": f"Bearer {token}"})
        self.pedidos = 0

    def get(self, ruta: str, **params) -> dict:
        self.pedidos += 1
        datos = self.http.get(f"{GRAPH}/{ruta}", params=params).json()
        if error := datos.get("error"):
            if error.get("code") in CODIGOS_DE_LIMITE:
                raise RuntimeError(f"Meta cortó por límite de pedidos: {error.get('message')}")
            mensaje = str(error.get("message", "")).lower()
            if "not enough viewers" not in mensaje and (error.get("code") in (10, 200) or "permission" in mensaje):
                raise SinPermiso(error.get("message", "sin permiso"))
            raise ValueError(f"{error.get('message', 'error')} (código {error.get('code', '?')})")
        return datos


def revisar_permiso(cli: Cliente, token: str) -> None:
    """Falla con un mensaje claro si la clave no tiene el permiso de estadísticas."""
    datos = cli.get("debug_token", input_token=token).get("data") or {}
    permisos = set(datos.get("scopes") or [])
    log.info("instagram: permisos de la clave: %s", ", ".join(sorted(permisos)) or "?")
    if permisos and PERMISO not in permisos:
        raise SinPermiso(f"a la clave le falta el permiso {PERMISO}: hay que generar una nueva que lo incluya "
                         f"(y pegarla de nuevo en el secreto INSTAGRAM_TOKEN)")


def cuenta_de_la_gestoria(cli: Cliente, token: str) -> str:
    """El número de la cuenta de Instagram de La Gestoría (como en el scraper de bares)."""
    if ig_id := (cli.get("me", fields="instagram_business_account").get("instagram_business_account") or {}).get("id"):
        return ig_id
    for permiso in (cli.get("debug_token", input_token=token).get("data") or {}).get("granular_scopes") or []:
        if permiso.get("scope") == "instagram_basic" and permiso.get("target_ids"):
            return permiso["target_ids"][0]
    raise RuntimeError("la clave no da la cuenta de Instagram de La Gestoría")


def cargar(nombre: str) -> dict:
    try:
        return json.loads((CARPETA / nombre).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def guardar(nombre: str, datos: dict, columnas: list[str]) -> None:
    CARPETA.mkdir(parents=True, exist_ok=True)
    (CARPETA / f"{nombre}.json").write_text(json.dumps(datos, ensure_ascii=False, indent=1, sort_keys=True) + "\n",
                                            encoding="utf-8")
    with (CARPETA / f"{nombre}.csv").open("w", encoding="utf-8", newline="") as archivo:
        escritor = csv.writer(archivo)
        escritor.writerow([NOMBRES.get(c, c) for c in columnas])
        for clave in sorted(datos, key=lambda k: (datos[k].get("fecha", k), k)):
            fila = datos[clave]
            escritor.writerow([clave] + [fila.get(c, "") for c in columnas[1:]])


def valores(respuesta: dict) -> dict[str, int]:
    """{métrica: valor} de una respuesta con metric_type=total_value (o de las métricas de un post)."""
    salida = {}
    for item in respuesta.get("data") or []:
        if "total_value" in item:
            total = item["total_value"]
            desglose = (total.get("breakdowns") or [{}])[0].get("results")
            if desglose:  # follows_and_unfollows: FOLLOWER / NON_FOLLOWER
                for parte in desglose:
                    tipo = (parte.get("dimension_values") or [""])[0]
                    salida[{"FOLLOWER": "follows", "NON_FOLLOWER": "unfollows"}.get(tipo, tipo)] = parte.get("value", 0)
            else:
                salida[item["name"]] = total.get("value", 0)
        elif item.get("values"):
            salida[item["name"]] = item["values"][-1].get("value", 0)
    return salida


def inicio_del_dia(dia: date) -> int:
    return int(datetime(dia.year, dia.month, dia.day, tzinfo=UY).timestamp())


def leer_dias(cli: Cliente, ig: str, dias: dict, hoy: date) -> None:
    # Seguidores nuevos por día: una serie de 30 días en un solo pedido. end_time es el final del día que cuenta.
    serie = cli.get(f"{ig}/insights", metric="follower_count", period="day",
                    since=inicio_del_dia(hoy - timedelta(days=DIAS_ATRAS)), until=inicio_del_dia(hoy))
    # Cada valor va con la fecha de su end_time: así coincide con follows_and_unfollows pedido por día de Uruguay
    # (comprobado con la primera corrida, 5/12/2026).
    for item in serie.get("data") or []:
        for punto in item.get("values") or []:
            dia = punto["end_time"][:10]
            dias.setdefault(dia, {})["follower_count"] = punto.get("value", 0)

    # El resto, día por día de Uruguay: primero los que faltan, de los más viejos (vencen antes) a los más nuevos.
    # Se relee siempre ayer y anteayer, porque Meta puede tardar hasta 48 horas en completar los números.
    faltan = [hoy - timedelta(days=n) for n in range(DIAS_ATRAS, 2, -1)
              if "reach" not in dias.get((hoy - timedelta(days=n)).isoformat(), {})]
    for dia in faltan[:DIAS_POR_CORRIDA] + [hoy - timedelta(days=2), hoy - timedelta(days=1)]:
        rango = {"period": "day", "metric_type": "total_value",
                 "since": inicio_del_dia(dia), "until": inicio_del_dia(dia + timedelta(days=1))}
        fila = dias.setdefault(dia.isoformat(), {})
        fila.update(valores(cli.get(f"{ig}/insights", metric=",".join(METRICAS_DIA), **rango)))
        try:
            fila.update(valores(cli.get(f"{ig}/insights", metric="follows_and_unfollows", breakdown="follow_type", **rango)))
        except ValueError as error:  # Meta no la da con menos de 100 seguidores
            log.info("instagram: sin follows_and_unfollows para %s: %s", dia, error)


def leer_publicaciones(cli: Cliente, ig: str, publicaciones: dict, ahora: datetime) -> None:
    campos = "id,caption,media_type,media_product_type,permalink,timestamp,like_count,comments_count"
    pagina = cli.get(f"{ig}/media", fields=campos, limit=50)
    posts = list(pagina.get("data") or [])
    # Una página más si la primera es toda nueva (para no perder posts al principio).
    siguiente = (pagina.get("paging") or {}).get("cursors", {}).get("after")
    if siguiente and posts and _edad(posts[-1], ahora) < DIAS_PUBLICACIONES:
        posts += cli.get(f"{ig}/media", fields=campos, limit=50, after=siguiente).get("data") or []
    for post in posts:
        viejo = _edad(post, ahora) > DIAS_PUBLICACIONES
        if viejo and post["id"] in publicaciones:
            continue
        fila = publicaciones.setdefault(post["id"], {})
        fila.update(fecha=post.get("timestamp", "")[:10], tipo=_tipo(post), link=post.get("permalink"),
                    texto=" ".join((post.get("caption") or "").split())[:140])
        metricas = METRICAS_POST + ([] if post.get("media_product_type") == "REELS" else METRICAS_SOLO_FEED)
        try:
            fila.update(valores(cli.get(f"{post['id']}/insights", metric=",".join(metricas))))
        except ValueError as error:
            log.info("instagram: sin métricas para %s: %s", post.get("permalink"), error)
            fila.update(likes=post.get("like_count"), comments=post.get("comments_count"))
        fila["leido"] = ahora.astimezone(UY).strftime("%Y-%m-%d %H:%M")


def leer_historias(cli: Cliente, ig: str, historias: dict, ahora: datetime) -> None:
    for historia in cli.get(f"{ig}/stories", fields="id,media_type,permalink,timestamp,caption").get("data") or []:
        fila = historias.setdefault(historia["id"], {})
        fila.update(fecha=historia.get("timestamp", "")[:10], hora=_hora_uy(historia.get("timestamp")),
                    tipo=historia.get("media_type"), link=historia.get("permalink"))
        try:
            fila.update(valores(cli.get(f"{historia['id']}/insights", metric=",".join(METRICAS_HISTORIA))))
        except ValueError as error:  # con menos de 5 vistas Meta no da números (#10)
            log.info("instagram: sin métricas para la historia %s: %s", historia["id"], error)
        fila["leido"] = ahora.astimezone(UY).strftime("%Y-%m-%d %H:%M")


def _edad(post: dict, ahora: datetime) -> int:
    try:
        return (ahora - datetime.fromisoformat(post["timestamp"].replace("+0000", "+00:00"))).days
    except (KeyError, ValueError):
        return 0


def _hora_uy(marca: str | None) -> str:
    try:
        return datetime.fromisoformat(marca.replace("+0000", "+00:00")).astimezone(UY).strftime("%H:%M")
    except (AttributeError, ValueError):
        return ""


def _tipo(post: dict) -> str:
    if post.get("media_product_type") == "REELS":
        return "reel"
    return {"CAROUSEL_ALBUM": "carrusel", "IMAGE": "foto", "VIDEO": "video"}.get(post.get("media_type"), "post")


def actualizar(ahora: datetime | None = None) -> str:
    token = os.environ.get("INSTAGRAM_TOKEN", "").strip()
    if not token:
        raise RuntimeError("falta la clave INSTAGRAM_TOKEN")
    ahora = ahora or datetime.now(timezone.utc)
    hoy = ahora.astimezone(UY).date()
    cli = Cliente(token)
    revisar_permiso(cli, token)
    ig = cuenta_de_la_gestoria(cli, token)

    dias, publicaciones, historias = cargar("dias.json"), cargar("publicaciones.json"), cargar("historias.json")
    if not (CARPETA / "dias_v2").exists():
        # La primera corrida (5/12/2026) guardó los seguidores nuevos un día antes: se borran y se vuelven a pedir.
        for fila in dias.values():
            fila.pop("follower_count", None)
    perfil = cli.get(ig, fields="followers_count,follows_count,media_count")
    dias.setdefault(hoy.isoformat(), {})["seguidores_total"] = perfil.get("followers_count")
    errores = []
    for paso, args in ((leer_dias, (dias, hoy)), (leer_publicaciones, (publicaciones, ahora)),
                       (leer_historias, (historias, ahora))):
        try:
            paso(cli, ig, *args)
        except (ValueError, httpx.HTTPError) as error:  # un paso que falla no frena a los otros
            errores.append(f"{paso.__name__}: {error}")
            log.warning("instagram: %s falló: %s", paso.__name__, error)

    guardar("dias", dias, ["fecha", "seguidores_total", "follower_count", "unfollows", "reach", "views",
                           "accounts_engaged", "total_interactions", "likes", "comments", "saves", "shares",
                           "profile_links_taps"])
    guardar("publicaciones", publicaciones, ["id", "fecha", "tipo", "reach", "views", "likes", "comments", "saved",
                                             "shares", "total_interactions", "profile_visits", "follows", "link",
                                             "texto", "leido"])
    guardar("historias", historias, ["id", "fecha", "hora", "tipo", "reach", "views", "replies", "shares",
                                     "total_interactions", "profile_visits", "follows", "link", "leido"])
    (CARPETA / "dias_v2").write_text("seguidores nuevos con la fecha de end_time\n", encoding="utf-8")
    resumen = (f"{perfil.get('followers_count')} seguidores; {len(dias)} días, {len(publicaciones)} publicaciones y "
               f"{len(historias)} historias guardadas; {cli.pedidos} pedidos a Meta")
    if errores:
        raise RuntimeError(f"{resumen}. Fallaron: {'; '.join(errores)}")
    return resumen


def main() -> None:
    global CARPETA
    parser = argparse.ArgumentParser(description="Guarda las estadísticas de Instagram en el repo privado.")
    parser.add_argument("--dir", required=True, type=Path, help="el clon del repo privado del histórico")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    CARPETA = args.dir / "instagram"
    log.info("instagram: %s", actualizar())


if __name__ == "__main__":
    main()
