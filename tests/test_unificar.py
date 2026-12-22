from datetime import datetime, timedelta

from cartelera.modelo import Beneficio, Entrada, EventoCrudo, Funcion, LugarCrudo, Precio, ResultadoFuente
from cartelera.unificar import Catalogo, armar_cartelera, clave_de_url, separar_sala, titulo_comparable, titulos_parecidos

ALIAS = [{"id": "teatro-el-galpon", "nombre": "Teatro El Galpón", "alias": ["Teatro Galpón"]}]


def crudo(fuente, id_externo, titulo, lugar, inicio, **extra):
    datos = dict(
        fuente=fuente, id_externo=id_externo, url=f"https://{fuente}/{id_externo}", titulo=titulo,
        lugar=LugarCrudo(nombre=lugar, lat=-34.90403, lon=-56.181082),
        funciones=[Funcion(inicio=inicio)],
    )
    datos.update(extra)
    return EventoCrudo(**datos)


def resultado(fuente, eventos, ahora):
    return ResultadoFuente(fuente=fuente, corrida=ahora, ok=True, cantidad=len(eventos), eventos=eventos)


def test_une_el_mismo_evento_de_dos_ticketeras(ahora):
    funcion = ahora + timedelta(days=2)
    eventos, lugares, _ = armar_cartelera([
        resultado("redtickets", [crudo("redtickets", "1", "LA REBELIÓN DE LA CARNE (Sala Cero)", "Teatro El Galpón", funcion,
                                       categoria="teatro", categoria_segura=True,
                                       beneficios=[Beneficio(programa="la diaria", tipo="2x1", url="https://x")],
                                       precio=Precio(desde=650, hasta=650))], ahora),
        resultado("tickantel", [crudo("tickantel", "9", "La rebelión de la carne", "Teatro Galpón", funcion,
                                      precio=Precio(desde=600, hasta=600))], ahora),
    ], ALIAS, ahora)

    assert len(eventos) == 1
    evento = eventos[0]
    assert evento.lugar_id == "teatro-el-galpon"
    assert evento.categoria == "teatro"
    assert evento.precio.desde == 600 and evento.precio.hasta == 650
    assert [b.programa for b in evento.beneficios] == ["la diaria"]
    assert {p.fuente for p in evento.fuentes} == {"redtickets", "tickantel"}
    assert [l.id for l in lugares] == ["teatro-el-galpon"]


def test_une_por_enlace_aunque_el_titulo_sea_distinto(ahora):
    funcion = ahora + timedelta(days=1)
    eventos, _, _ = armar_cartelera([
        resultado("redtickets", [crudo("redtickets", "34406", "Obra A", "Sala X", funcion)], ahora),
        resultado("ladiaria", [crudo("ladiaria", "obra-a", "Un título totalmente distinto", "Sala X", funcion,
                                     enlaces=["https://redtickets.uy/evento/OBRA-A/34406/"])], ahora),
    ], [], ahora)
    assert len(eventos) == 1


def test_no_une_eventos_distintos_en_la_misma_sala(ahora):
    funcion = ahora + timedelta(days=1)
    eventos, _, _ = armar_cartelera([
        resultado("redtickets", [crudo("redtickets", "1", "Hamlet", "Teatro El Galpón", funcion)], ahora),
        resultado("tickantel", [crudo("tickantel", "2", "Las troyanas", "Teatro El Galpón", funcion)], ahora),
    ], ALIAS, ahora)
    assert len(eventos) == 2


def test_descarta_lo_vencido(ahora):
    vencida = ahora - timedelta(days=1)
    futura = ahora + timedelta(days=1)
    evento_mixto = crudo("redtickets", "1", "Obra", "Sala", vencida)
    evento_mixto.funciones.append(Funcion(inicio=futura))
    eventos, _, _ = armar_cartelera([
        resultado("redtickets", [evento_mixto, crudo("redtickets", "2", "Otra", "Sala", vencida)], ahora),
    ], [], ahora)
    assert len(eventos) == 1
    assert [f.inicio for f in eventos[0].funciones] == [futura]


def test_agotada_solo_si_todas_las_fuentes_lo_dicen(ahora):
    inicio = ahora + timedelta(days=1)
    a = crudo("redtickets", "1", "Concierto", "Sala", inicio, funciones=[Funcion(inicio=inicio, agotada=True)])
    b = crudo("tickantel", "2", "Concierto", "Sala", inicio, funciones=[Funcion(inicio=inicio, agotada=False)])
    eventos, _, _ = armar_cartelera([resultado("redtickets", [a], ahora), resultado("tickantel", [b], ahora)], [], ahora)
    assert not eventos[0].funciones[0].agotada


def test_el_id_es_estable(ahora):
    inicio = ahora + timedelta(days=1)
    entrada = [resultado("redtickets", [crudo("redtickets", "1", "Obra", "Sala", inicio)], ahora)]
    primero, _, _ = armar_cartelera(entrada, [], ahora)
    segundo, _, _ = armar_cartelera(entrada, [], ahora + timedelta(hours=3))
    assert primero[0].id == segundo[0].id


def test_clave_de_url():
    assert clave_de_url("https://redtickets.uy/evento/COTI/32964/") == "redtickets:32964"
    assert clave_de_url("https://tickantel.com.uy/ng/espectaculo/alta-demanda/40021784/la-trampa") == "tickantel:40021784"
    assert clave_de_url("https://tickantel.com.uy/inicio/espectaculo/40021761/x") == "tickantel:40021761"
    assert clave_de_url("https://tickantel.com.uy/inicio/alta_demanda/40020997") == "tickantel:40020997"
    assert clave_de_url("https://tickantel.com.uy/inicio/espectaculo/40020784") == "tickantel:40020784"
    assert clave_de_url("https://otro.uy/x") is None


def test_titulo_comparable():
    assert titulo_comparable("LA REBELIÓN DE LA CARNE (Sala Cero)") == titulo_comparable("La rebelión de la carne")


def test_sin_coordenadas_entra_solo_si_la_sala_es_conocida(ahora):
    funcion = ahora + timedelta(days=1)
    conocida = crudo("redtickets", "1", "Obra", "Teatro El Galpón", funcion)
    sin_coordenadas = crudo("tickantel", "2", "Otra obra", "Teatro Galpón", funcion)
    sin_coordenadas.lugar = LugarCrudo(nombre="Teatro Galpón")
    del_interior = crudo("tickantel", "3", "Recital", "Liga de Fomento Atlántida", funcion)
    del_interior.lugar = LugarCrudo(nombre="Liga de Fomento Atlántida")
    eventos, _, _ = armar_cartelera([
        resultado("redtickets", [conocida], ahora), resultado("tickantel", [sin_coordenadas, del_interior], ahora),
    ], ALIAS, ahora)
    assert sorted(e.titulo for e in eventos) == ["Obra", "Otra obra"]


def test_lo_de_fuera_de_montevideo_no_sale(ahora):
    # Una excursión a Colonia o un recital en Las Piedras, aunque la fuente no lo filtre.
    funcion = ahora + timedelta(days=1)
    aca = crudo("portal_im", "1", "Obra", "Teatro El Galpón", funcion)
    colonia = crudo("portal_im", "2", "Paseo a Colonia", "Colonia del Sacramento", funcion)
    colonia.lugar = LugarCrudo(nombre="Colonia del Sacramento", lat=-34.4675, lon=-57.8437)
    roosevelt = crudo("piano_piano", "3", "Recital", "Las Piedras", funcion)
    roosevelt.lugar = LugarCrudo(nombre="Las Piedras", lat=-34.727, lon=-56.219)
    eventos, _, _ = armar_cartelera([
        resultado("portal_im", [aca, colonia], ahora), resultado("piano_piano", [roosevelt], ahora),
    ], ALIAS, ahora)
    assert [e.titulo for e in eventos] == ["Obra"]


def test_titulos_parecidos():
    assert titulos_parecidos("LA REBELIÓN DE LA CARNE (Sala Cero)", "La rebelión de la carne")
    assert titulos_parecidos("Jaime Roos en concierto", "Jaime Roos")
    assert titulos_parecidos("No Te Va Gustar - Gira 2026", "No Te Va Gustar")
    assert not titulos_parecidos("Obra", "Otra obra")
    assert not titulos_parecidos("Hamlet", "Las troyanas")


def test_separar_sala():
    assert separar_sala("El Galpón - Sala Cero") == ("El Galpón", "Sala Cero")
    assert separar_sala("Teatro Stella D'Italia - La Gaviota") == ("Teatro Stella D'Italia - La Gaviota", None)


def test_reconoce_la_misma_sala_con_nombres_distintos():
    catalogo = Catalogo([])
    mandragora = catalogo.asignar("Teatro MANDRÁGORA Escuela de Artes", None, -34.89, -56.15)
    assert catalogo.asignar("Teatro Mandrágora", "Dr. Javier Barrios Amorín 1312", None, None) == mandragora
    esnade = catalogo.asignar("ESNADE (Escuela Nacional de Declamación)", None, None, None)
    assert catalogo.asignar("Escuela Nacional de Declamación - ESNADE", None, None, None) == esnade
    galpon = catalogo.asignar("Teatro El Galpón", None, -34.904, -56.181)
    assert catalogo.asignar("El Galpón - Sala Atahualpa", None, None, None) == galpon
    solis = catalogo.asignar("Teatro Solís", None, -34.907, -56.201)
    assert solis != galpon
    assert catalogo.asignar("Vieja Farmacia Solís", None, None, None) != solis
    assert catalogo.asignar("Sala Verdi", None, None, None) != catalogo.asignar("Sala Zitarrosa", None, None, None)


def test_no_repite_el_mismo_enlace_de_compra(ahora):
    funcion = ahora + timedelta(days=1)
    a = crudo("solis", "1", "El Teatro", "Teatro Solís", funcion,
              entradas=[Entrada(url="https://tickantel.com.uy/inicio/espectaculo/40021401/espectaculo/El%20Teatro?1", via="tickantel")],
              enlaces=["https://tickantel.com.uy/inicio/espectaculo/40021401/espectaculo/El%20Teatro?1"])
    b = crudo("tickantel", "40021401", "El Teatro", "Teatro Solís", funcion,
              url="https://tickantel.com.uy/ng/espectaculo/40021401/el-teatro",
              entradas=[Entrada(url="https://tickantel.com.uy/ng/espectaculo/40021401/el-teatro", via="tickantel")])
    eventos, _, _ = armar_cartelera([resultado("solis", [a], ahora), resultado("tickantel", [b], ahora)], [], ahora)
    assert len(eventos) == 1 and len(eventos[0].entradas) == 1


def test_una_actividad_en_varios_barrios_va_en_la_intendencia(ahora):
    from cartelera.geo import VARIOS_BARRIOS
    from cartelera.unificar import cargar_alias
    barrios = crudo("portal_im", "1", "Canto colectivo", VARIOS_BARRIOS, ahora + timedelta(days=2))
    barrios.lugar = LugarCrudo(nombre=VARIOS_BARRIOS)
    # Un evento que sí es en la Intendencia, a metros del punto: no se tiene que sumar a "Varios barrios".
    atrio = crudo("tickantel", "2", "Muestra en el Atrio", "Intendencia de Montevideo", ahora + timedelta(days=2))
    atrio.lugar = LugarCrudo(nombre="Intendencia de Montevideo", lat=-34.9066, lon=-56.1861)
    eventos, lugares, _ = armar_cartelera(
        [resultado("portal_im", [barrios], ahora), resultado("tickantel", [atrio], ahora)], cargar_alias(), ahora,
    )
    lugar_de = {e.titulo: e.lugar_id for e in eventos}
    assert lugar_de == {"Canto colectivo": "varios-barrios-de-montevideo", "Muestra en el Atrio": "intendencia-de-montevideo"}
    varios = next(l for l in lugares if l.id == "varios-barrios-de-montevideo")
    assert (round(varios.lat, 3), round(varios.lon, 3), varios.alias) == (-34.906, -56.185, [])


def test_un_enlace_equivocado_no_une_dos_obras_distintas(ahora):
    funcion = ahora + timedelta(days=3)
    eterno = crudo("redtickets", "33647", "El eterno, glorioso y más pequeño circo del mundo", "Teatro El Galpón", funcion)
    cenizas = crudo("redtickets", "33244", "Cenizas de Familia", "Teatro Alianza", funcion)
    # El beneficio de "Cenizas de familia" enlaza, por error, a la entrada de "El eterno…".
    beneficio = crudo("ladiaria", "18274", "Cenizas de familia", "Teatro Alianza", funcion,
                      enlaces=["https://www.redtickets.uy/evento/El-eterno-glorioso/33647/"])
    # El Galpón y el Alianza están en lugares distintos.
    cenizas.lugar = beneficio.lugar = LugarCrudo(nombre="Teatro Alianza", lat=-34.9065, lon=-56.1975)
    eventos, _, _ = armar_cartelera([resultado("redtickets", [eterno, cenizas], ahora), resultado("ladiaria", [beneficio], ahora)], [], ahora)
    titulos = sorted(e.titulo for e in eventos)
    assert titulos == ["Cenizas de Familia", "El eterno, glorioso y más pequeño circo del mundo"]
    cenizas_final = next(e for e in eventos if e.titulo == "Cenizas de Familia")
    assert {p.fuente for p in cenizas_final.fuentes} == {"redtickets", "ladiaria"}  # se une por sala, día y título


def test_un_post_de_bar_se_une_con_la_ticketera():
    from zoneinfo import ZoneInfo
    from cartelera.modelo import EventoCrudo, Funcion, LugarCrudo
    from cartelera.unificar import agrupar
    inicio = datetime(2026, 12, 4, 19, 30, tzinfo=ZoneInfo("America/Montevideo"))

    def crudo(fuente, titulo):
        return EventoCrudo(fuente=fuente, id_externo=titulo, url="https://x.uy", titulo=titulo,
                           lugar=LugarCrudo(nombre="Inmigrantes MVD"), funciones=[Funcion(inicio=inicio)])

    crudos = [crudo("instagram_bares", "Inmigrantes: FESTIVAL NUESTRO"), crudo("redtickets", "Festival Nuestro 2026"),
              crudo("redtickets", "SEXY LITTLE SWINE - Tributo a Arctic Monkeys")]
    crudos[2].funciones = [Funcion(inicio=inicio.replace(hour=22))]  # otro show, otra hora
    assert sorted(map(sorted, agrupar(crudos, ["inmigrantes"] * 3))) == [[0, 1], [2]]
    # Misma sala y misma hora exacta: el mismo show, aunque los títulos no se parezcan.
    mbc = [crudo("instagram_bares", "MBC: La noche tiene dos lados"), crudo("redtickets", "LADO A, LADO B - MBC ombú")]
    assert agrupar(mbc, ["mbc"] * 2) == [[0, 1]]


def test_lo_que_pasa_en_un_bar_lleva_la_etiqueta_aunque_venga_de_otra_fuente():
    from zoneinfo import ZoneInfo
    from cartelera.etiquetas import etiquetar
    from cartelera.modelo import Evento, Funcion, Procedencia
    inicio = datetime(2026, 12, 4, 21, 0, tzinfo=ZoneInfo("America/Montevideo"))

    def evento(titulo, lugar, fuente, etiquetas=()):
        return Evento(id=titulo, titulo=titulo, categoria="musica", lugar_id=lugar, funciones=[Funcion(inicio=inicio)],
                      etiquetas=list(etiquetas), actualizado=inicio,
                      fuentes=[Procedencia(fuente=fuente, id_externo=titulo, url="https://x.uy", visto=inicio)])

    eventos = [evento("Jam", "inmigrantes", "instagram_bares", ["bar"]), evento("POTRA", "inmigrantes", "redtickets"),
               evento("Orquesta", "sodre", "sodre")]
    etiquetar(eventos, {})
    assert [("bar" in e.etiquetas) for e in eventos] == [True, True, False]


def test_un_evento_paraguas_no_pega_las_etapas():
    """La Intendencia publica "Prueba de Admisión" del 11 al 14; el Teatro de Verano, cada etapa en su noche."""
    from zoneinfo import ZoneInfo
    from cartelera.modelo import EventoCrudo, Funcion, LugarCrudo
    from cartelera.unificar import agrupar
    noche = [datetime(2026, 11, d, 20, 30, tzinfo=ZoneInfo("America/Montevideo")) for d in (11, 12, 13, 14)]

    def crudo(fuente, titulo, inicios):
        return EventoCrudo(fuente=fuente, id_externo=titulo, url="https://x.uy", titulo=titulo,
                           lugar=LugarCrudo(nombre="Teatro de Verano"), funciones=[Funcion(inicio=i) for i in inicios])

    etapas = [crudo("teatro_de_verano", f"Prueba de Admisión - Carnaval 2027 · Etapa {n}: grupos", [noche[n - 2]])
              for n in (2, 3, 4, 5)]
    paraguas = crudo("portal_im", "Prueba de Admisión", noche)
    assert sorted(map(sorted, agrupar([*etapas, paraguas], ["tv"] * 5))) == [[0], [1], [2], [3]]
    # Si el paraguas tiene un día que las etapas no cubren, sale aparte (no se pierde).
    paraguas.funciones.append(Funcion(inicio=noche[3].replace(day=15)))
    assert sorted(map(sorted, agrupar([*etapas, paraguas], ["tv"] * 5))) == [[0], [1], [2], [3], [4]]
    # Con una sola etapa parecida, se une como siempre.
    assert sorted(map(sorted, agrupar([etapas[0], crudo("portal_im", "Prueba de Admisión", noche[:1])], ["tv"] * 2))) == [[0, 1]]


def test_los_descartados_por_ubicacion_van_al_aviso(ahora, tmp_path, monkeypatch):
    from cartelera import sin_ubicacion

    monkeypatch.setattr(sin_ubicacion, "ARCHIVO", tmp_path / "sin_ubicacion.json")
    funcion = ahora + timedelta(days=1)
    caminata = crudo("instagram_bares", "1", "fama.tours: Caminata", "Caminata Art Nouveau", funcion)
    caminata.lugar = LugarCrudo(nombre="Caminata Art Nouveau")
    sala = crudo("ladiaria", "2", "Obra", "Sala Zavala Muniz", funcion)
    sala.lugar = LugarCrudo(nombre="Sala Zavala Muniz")
    del_interior = crudo("tickantel", "3", "Recital", "Teatro La Sala - Las Piedras", funcion)
    del_interior.lugar = LugarCrudo(nombre="Teatro La Sala - Las Piedras")
    descartados = []
    armar_cartelera([resultado("instagram_bares", [caminata], ahora), resultado("otras", [sala, del_interior], ahora)],
                    ALIAS, ahora, descartados=descartados)
    assert len(descartados) == 3
    # Al aviso va lo de Montevideo (o que podría serlo), no lo del interior; primero lo que vino de Instagram.
    items = sin_ubicacion.guardar(descartados, ahora)
    assert [i["lugar"] for i in items] == ["Caminata Art Nouveau", "Sala Zavala Muniz"]
    cuerpo = sin_ubicacion.cuerpo(items)
    assert cuerpo.index("Caminata Art Nouveau") < cuerpo.index("Sala Zavala Muniz")
    assert "<!-- lugar:sala-zavala-muniz -->" in cuerpo


def test_un_nombre_compuesto_es_de_la_sala_conocida():
    catalogo = Catalogo([
        {"id": "espacio-palermo", "nombre": "Espacio Palermo", "lat": -34.910571, "lon": -56.179747},
        {"id": "teatro-solis", "nombre": "Teatro Solís"},
        {"id": "mnav", "nombre": "Museo Nacional de Artes Visuales"},
        {"id": "palermo", "nombre": "Plaza Palermo"},
    ])
    assert catalogo.asignar("Espacio Palermo | Isla de Flores 1631", None, None, None) == "espacio-palermo"
    assert catalogo.asignar("Sala Zabala Muniz – Teatro Solís", None, None, None) == "teatro-solis"
    assert catalogo.asignar("Museo Nacional de Artes Visuales (MNAV)", None, None, None) == "mnav"
    # Un barrio no es una sala: "Café X, Palermo" es otro lugar.
    nuevo = catalogo.asignar("Café Nuevo, Palermo", None, None, None)
    assert nuevo not in {"espacio-palermo", "palermo"}
    # Si no se conoce, la dirección pegada al nombre sirve para ubicarlo.
    otro = catalogo.asignar("La Sala Nueva | Soriano 1236", None, None, None)
    assert catalogo.lugares[otro].direccion == "Soriano 1236"


def test_un_recorrido_sin_punto_de_encuentro_va_a_su_primera_parada(ahora):
    funcion = ahora + timedelta(days=1)
    solis = crudo("redtickets", "1", "Obra", "Teatro Solís", funcion)
    tour = crudo("instagram_bares", "2", "fama.tours: Oro en los Salones", "Oro en los Salones", funcion)
    tour.lugar = LugarCrudo(nombre="Oro en los Salones",
                            alternativas=["Quinta de Mendilaharsu", "Foyer del Teatro Solís", "Palacete Beatriz"])
    # La Quinta no está en el catálogo ni la encuentra el buscador; el Foyer es del Teatro Solís, que sí.
    eventos, _, _ = armar_cartelera([resultado("redtickets", [solis], ahora), resultado("instagram_bares", [tour], ahora)],
                                    ALIAS, ahora, geocodificar=lambda nombre: None)
    (recorrido,) = [e for e in eventos if e.titulo.startswith("fama")]
    assert recorrido.lugar_id == next(e for e in eventos if e.titulo == "Obra").lugar_id
    assert recorrido.ubicacion_aproximada
    assert not next(e for e in eventos if e.titulo == "Obra").ubicacion_aproximada


def test_el_young_sporting_club_es_del_interior(ahora):
    from cartelera import sin_ubicacion

    fiesta = crudo("tikzet", "1", "Fiesta de fin de año YSC", "Young Sporting Club", ahora + timedelta(days=3))
    fiesta.lugar = LugarCrudo(nombre="Young Sporting Club", direccion="Tropas al oeste S/N")
    assert sin_ubicacion.del_interior(fiesta)
    banda = crudo("ladiaria", "2", "Young Fathers", "Sala del Museo", ahora + timedelta(days=3))
    assert not sin_ubicacion.del_interior(banda)


def test_la_cuenta_de_instagram_del_lugar():
    from cartelera.unificar import usuario_de_instagram
    assert [usuario_de_instagram(x) for x in ("https://www.instagram.com/_escaramuza/", "@barmarbella.uy", "paysandu_bar",
                                               "instagram.com/cafebrasilero.uy?igsh=x", "no es <una> cuenta", None)] == [
        "_escaramuza", "barmarbella.uy", "paysandu_bar", "cafebrasilero.uy", None, None]
    # De la lista de alias, o de la fuente (un bar de Instagram, en su propio lugar); la de la lista no se pisa.
    catalogo = Catalogo([{"id": "bar-marbella", "nombre": "Bar Marbella", "instagram": "barmarbella.uy"}])
    assert catalogo.lugares[catalogo.asignar("Bar Marbella", None, None, None, None, "otra")].instagram == "barmarbella.uy"
    andorra = catalogo.asignar("Bar Andorra", None, None, None, None, "barandorra")
    assert catalogo.lugares[andorra].instagram == "barandorra"


def test_la_sala_con_la_direccion_entre_parentesis(ahora):
    from cartelera.unificar import direccion_entre_parentesis
    assert direccion_entre_parentesis("Live Era Sala (Uruguay 960)") == ("Live Era Sala", "Uruguay 960")
    assert direccion_entre_parentesis("Museo Nacional de Artes Visuales (MNAV)")[1] is None
    assert direccion_entre_parentesis("Sala Nueva (Piso 2)")[1] is None
    # La diaria (sin coordenadas) se lee antes que RedTickets, que trae la sala con su nombre solo y ubicada.
    funcion = ahora + timedelta(days=5)
    diaria = crudo("ladiaria", "1", "Lactolate Core", "Live Era Sala (Uruguay 960)", funcion)
    diaria.lugar = LugarCrudo(nombre="Live Era Sala (Uruguay 960)")
    otra = crudo("redtickets", "2", "Otra banda", "Live Era", funcion)
    alias = [{"id": "live-era", "nombre": "Live Era", "alias": ["Live Era Sala"]}]
    eventos, lugares, _ = armar_cartelera([resultado("ladiaria", [diaria], ahora), resultado("redtickets", [otra], ahora)],
                                          alias, ahora, geocodificar=lambda texto: None)
    assert {e.titulo: e.lugar_id for e in eventos} == {"Lactolate Core": "live-era", "Otra banda": "live-era"}
    assert [(l.nombre, l.direccion) for l in lugares] == [("Live Era", "Uruguay 960")]


def test_la_hora_de_la_ticketera_gana_y_no_duplica_la_funcion(ahora):
    """Zombi Manifiesto (22/12/2026): El Galpón decía 21:30 y RedTickets 21:00, y salían las dos."""
    funcion = ahora + timedelta(days=5)
    tarde = funcion + timedelta(minutes=30)
    del_teatro = crudo("galpon", "obra", "Obra", "Teatro El Galpón", tarde,
                       funciones=[Funcion(inicio=tarde, fin=tarde + timedelta(hours=1), sala="Sala Cero")])
    eventos, _, _ = armar_cartelera([
        resultado("galpon", [del_teatro], ahora),
        resultado("redtickets", [crudo("redtickets", "1", "Obra", "Teatro El Galpón", funcion)], ahora),
    ], ALIAS, ahora)
    [unica] = eventos[0].funciones
    assert (unica.inicio, unica.fin, unica.sala) == (funcion, funcion + timedelta(hours=1), "Sala Cero")


def test_dos_funciones_el_mismo_dia_no_se_pisan(ahora):
    primera = ahora + timedelta(days=5)
    segunda = primera + timedelta(minutes=80)
    del_teatro = crudo("galpon", "obra", "Obra", "Teatro El Galpón", primera,
                       funciones=[Funcion(inicio=primera), Funcion(inicio=segunda)])
    eventos, _, _ = armar_cartelera([
        resultado("galpon", [del_teatro], ahora),
        resultado("redtickets", [crudo("redtickets", "1", "Obra", "Teatro El Galpón", primera)], ahora),
    ], ALIAS, ahora)
    assert [f.inicio for f in eventos[0].funciones] == [primera, segunda]


def test_las_fechas_de_la_diaria_no_se_suman_a_las_de_la_ticketera(ahora):
    """La casa de Bernarda Alba (22/12/2026): la diaria la daba en diciembre y es en febrero."""
    funcion, mal = ahora + timedelta(days=45), ahora + timedelta(days=5)
    beneficio = crudo("ladiaria", "9", "Obra", "Teatro El Galpón", mal, enlaces=["https://redtickets.uy/evento/OBRA/1/"],
                      beneficios=[Beneficio(programa="la diaria", tipo="2x1", url="https://x")])
    eventos, _, _ = armar_cartelera([
        resultado("ladiaria", [beneficio], ahora),
        resultado("redtickets", [crudo("redtickets", "1", "Obra", "Teatro El Galpón", funcion)], ahora),
    ], ALIAS, ahora)
    assert [f.inicio for f in eventos[0].funciones] == [funcion]
    assert [b.programa for b in eventos[0].beneficios] == ["la diaria"]
    # Sin ticketera, la fecha de la diaria es la única que hay.
    solo, _, _ = armar_cartelera([resultado("ladiaria", [beneficio], ahora)], ALIAS, ahora)
    assert [f.inicio for f in solo[0].funciones] == [mal]


def test_el_afiche_de_redtickets_gana_solo_en_el_galpon(ahora):
    funcion = ahora + timedelta(days=5)

    def afiche(sala, ticketera):
        eventos, _, _ = armar_cartelera([
            resultado(sala, [crudo(sala, "obra", "Obra", "Teatro El Galpón", funcion, imagen_url="https://x/sala.jpg")], ahora),
            resultado(ticketera, [crudo(ticketera, "1", "Obra", "Teatro El Galpón", funcion, imagen_url="https://x/venta.jpg")], ahora),
        ], ALIAS, ahora)
        return eventos[0].imagen_url

    assert afiche("galpon", "redtickets") == "https://x/venta.jpg"
    assert afiche("solis", "tickantel") == "https://x/sala.jpg"
