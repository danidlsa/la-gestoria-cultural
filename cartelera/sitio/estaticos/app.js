// La Gestoría Cultural: filtros, carriles por día, mapa y "Planeá tu mes".
// Los datos vienen precalculados desde Python; acá solo se filtra y se dibuja.
(function () {
  "use strict";

  const datos = JSON.parse(document.getElementById("datos").textContent);
  const deposito = document.getElementById("eventos"); // tarjetas generadas en Python, siempre ocultas
  const tarjetas = new Map(Array.from(deposito.children).map((li) => [li.dataset.id, li]));

  // --- Utilidades --------------------------------------------------------------------------------
  // Crea un elemento con atributos e hijos; el texto va siempre como texto, nunca como HTML.
  function el(etiqueta, atributos = {}, ...hijos) {
    const nodo = document.createElement(etiqueta);
    for (const [clave, valor] of Object.entries(atributos)) {
      if (clave === "class") nodo.className = valor;
      // Los estilos van por código y no como atributo: la política de seguridad del sitio (CSP) bloquea los atributos style.
      else if (clave === "style") {
        for (const regla of valor.split(";")) {
          const dos = regla.indexOf(":");
          if (dos > 0) nodo.style.setProperty(regla.slice(0, dos).trim(), regla.slice(dos + 1).trim());
        }
      }
      else if (clave.startsWith("data-")) nodo.dataset[clave.slice(5).replace(/-(.)/g, (_, c) => c.toUpperCase())] = valor;
      else nodo.setAttribute(clave, valor);
    }
    nodo.append(...hijos.filter((h) => h !== null && h !== undefined && h !== false));
    return nodo;
  }

  // Un flyer que no carga (la fuente lo borró o cambió) se saca y queda el fondo con el tipo de evento.
  // El evento "error" de una imagen no burbujea: se escucha en la fase de captura.
  document.addEventListener("error", (e) => {
    if (e.target instanceof HTMLImageElement && e.target.closest(".flyer")) e.target.remove();
  }, true);

  // La dirección pública del sitio (la "canonical" de la página), para los mensajes que se comparten.
  const URL_SITIO = document.querySelector('link[rel="canonical"]')?.href || `${location.origin}${location.pathname}`;
  const plano = (texto) => (texto || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  // El buscador mira palabra por palabra: "museo blanes" encuentra "Museo Juan Manuel Blanes".
  // Tienen que estar todas, en cualquier orden, sin importar tildes, mayúsculas ni signos.
  const palabrasDe = (texto) => plano(texto).split(/[^a-z0-9]+/).filter(Boolean);
  const tieneTodas = (textoPlano, palabras) => palabras.every((p) => textoPlano.includes(p));
  const plural = (n, palabra) => `${n} ${palabra}${n === 1 ? "" : "s"}`;
  const mayuscula = (texto) => texto.charAt(0).toUpperCase() + texto.slice(1);

  // --- Fechas en hora de Montevideo --------------------------------------------------------------
  const ZONA = "America/Montevideo";
  const hoy = new Intl.DateTimeFormat("en-CA", { timeZone: ZONA }).format(new Date()); // "AAAA-MM-DD"
  const DIAS = ["dom", "lun", "mar", "mié", "jue", "vie", "sáb"];
  const DIAS_LARGOS = ["Domingo", "Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado"];
  const MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
    "septiembre", "octubre", "noviembre", "diciembre"];

  // Aritmética de días sobre fechas "AAAA-MM-DD", sin depender de la zona horaria del navegador.
  const aFecha = (dia) => new Date(dia + "T12:00:00Z");
  const sumarDias = (dia, n) => new Date(aFecha(dia).getTime() + n * 86400000).toISOString().slice(0, 10);
  const diaSemana = (dia) => aFecha(dia).getUTCDay(); // 0 = domingo
  const rango = (desde, cantidad) => Array.from({ length: cantidad }, (_, i) => sumarDias(desde, i));
  const sumarMeses = (mes, n) => {
    const [anio, numero] = mes.split("-").map(Number);
    return new Date(Date.UTC(anio, numero - 1 + n, 1)).toISOString().slice(0, 7);
  };
  const nombreMes = (mes) => {
    const [anio, numero] = mes.split("-").map(Number);
    return `${MESES[numero - 1]} ${anio}`;
  };

  function textoFuncion([inicio, sinHora]) {
    const dia = inicio.slice(0, 10);
    const [, mes, numero] = dia.split("-").map(Number);
    const fecha = `${DIAS[diaSemana(dia)]} ${numero} ${MESES[mes - 1].slice(0, 3)}`;
    return sinHora ? fecha : `${fecha} · ${inicio.slice(11, 16)}`;
  }

  function tituloDia(dia) {
    const [, mes, numero] = dia.split("-").map(Number);
    return `${DIAS_LARGOS[diaSemana(dia)]} ${numero} de ${MESES[mes - 1]}`;
  }

  // --- Eventos -----------------------------------------------------------------------------------
  // La cartelera se arma unas veces por día, así que al abrir la página se sacan las funciones que ya
  // empezaron (las de hoy con hora anterior a ahora) y los días sin hora que ya pasaron. Un evento que se
  // queda sin funciones no se muestra; los que nunca tuvieron (alguna muestra) quedan como están.
  // Lo que dura varias horas (una feria de toda la noche, una fiesta) queda mientras no termine.
  const ahoraAlAbrir = Date.now();
  const DOS_HORAS = 2 * 60 * 60 * 1000;
  const sigueVigente = ([inicio, sinHora, fin]) => {
    if (sinHora) return inicio.slice(0, 10) >= hoy;
    if (Date.parse(inicio) > ahoraAlAbrir) return true;
    return Boolean(fin) && Date.parse(fin) - Date.parse(inicio) >= DOS_HORAS && Date.parse(fin) > ahoraAlAbrir;
  };
  const eventos = datos.eventos
    .map((e) => ({ ...e, funciones: e.funciones.filter(sigueVigente), teniaFunciones: e.funciones.length > 0 }))
    .filter((e) => e.funciones.length || !e.teniaFunciones)
    .map((e) => ({
      ...e,
      dias: e.funciones.map(([inicio]) => inicio.slice(0, 10)),
      textoPlano: plano(e.texto),
      tarjeta: tarjetas.get(e.id),
    }));
  const porId = new Map(eventos.map((e) => [e.id, e]));
  // El orden de los rubros dentro de cada día de la Agenda; los que no están en la lista van después, juntos.
  const RUBROS_PRIMERO = ["musica", "tour", "teatro", "humor", "danza"];
  const ordenRubro = (evento) => {
    const lugar = RUBROS_PRIMERO.indexOf(evento.categoria);
    return lugar === -1 ? RUBROS_PRIMERO.length : lugar;
  };
  const nombreLugar = (evento) => datos.lugares[evento.lugar]?.nombre || "";

  // "Ordenar por", dentro de cada día (los días siguen en orden). Cada item es [evento, función]. Lo que no tiene hora
  // va siempre al final del día. El elegido queda guardado en este navegador.
  const porHora = (a, b) => a[1][0].localeCompare(b[1][0]);
  const precioParaOrdenar = (evento) => (evento.precioDesde ?? Infinity);
  const ORDENES = {
    // El de siempre: primero los rubros que más invitan a salir (si no, de mañana arranca siempre con cine), y
    // dentro de cada uno, por hora.
    "": (a, b) => (ordenRubro(a[0]) - ordenRubro(b[0])) || porHora(a, b),
    hora: (a, b) => porHora(a, b) || (ordenRubro(a[0]) - ordenRubro(b[0])),
    tipo: (a, b) => (datos.categorias[a[0].categoria] || "").localeCompare(datos.categorias[b[0].categoria] || "", "es")
      || porHora(a, b),
    // Infinity - Infinity da NaN, que cuenta como empate: entre los que no tienen precio, por hora.
    precio: (a, b) => (precioParaOrdenar(a[0]) - precioParaOrdenar(b[0])) || porHora(a, b),
  };
  const CLAVE_ORDEN = "lgc-orden";
  let ordenGuardado = "";
  try { ordenGuardado = localStorage.getItem(CLAVE_ORDEN) || ""; } catch (_) { /* sin almacenamiento: vale lo de siempre */ }
  if (!(ordenGuardado in ORDENES)) ordenGuardado = "";

  // --- Mi plan: funciones elegidas, guardadas en este navegador ---------------------------------
  const CLAVE_PLAN = "lgc-plan";
  // "entradas": la persona marcó que ya las tiene (confirmado); si no, es algo que le tienta (tentativo).
  const plan = new Map(); // "id|inicio" -> { id, inicio, sinHora, entradas }
  const clavePlan = (id, inicio) => `${id}|${inicio}`;
  // Un plan que llegó en la dirección (?plan=…): adentro de Instagram, navegador.js lo mantiene ahí para que pase
  // a Safari o Chrome al abrir la página afuera. Se suma a lo que ya hubiera en este navegador y se saca de la dirección.
  try {
    const params = new URLSearchParams(location.search);
    const traido = JSON.parse(params.get("plan") || "null");
    if (Array.isArray(traido)) {
      const actual = JSON.parse(localStorage.getItem(CLAVE_PLAN) || "[]");
      const ya = new Set(actual.map(([id, inicio]) => clavePlan(id, inicio)));
      for (const p of traido) {
        if (Array.isArray(p) && typeof p[0] === "string" && typeof p[1] === "string" && !ya.has(clavePlan(p[0], p[1]))) {
          actual.push([p[0], p[1], Boolean(p[2]), p[3] ? 1 : 0]);
        }
      }
      localStorage.setItem(CLAVE_PLAN, JSON.stringify(actual));
      // Se cuenta solo cuando llega a otro navegador (adentro de Instagram la dirección lo lleva siempre).
      if (!/Instagram|FBAN|FBAV|FB_IAB/.test(navigator.userAgent)) {
        addEventListener("load", () => contarUso("plan-traido-de-instagram"), { once: true }); // el contador carga después
      }
    }
    if (params.has("plan")) {
      params.delete("plan");
      history.replaceState(null, "", location.pathname + (params.toString() ? `?${params}` : "") + location.hash);
    }
  } catch (_) { /* un enlace roto o sin almacenamiento: se sigue con lo que haya */ }
  try {
    for (const [id, inicio, sinHora, entradas] of JSON.parse(localStorage.getItem(CLAVE_PLAN) || "[]")) {
      // Se descarta lo que ya no está en la cartelera (función pasada o evento que se cayó).
      if (porId.get(id)?.funciones.some(([i]) => i === inicio)) {
        plan.set(clavePlan(id, inicio), { id, inicio, sinHora, entradas: Boolean(entradas) });
      }
    }
  } catch (_) { /* sin almacenamiento disponible: el plan dura lo que la pestaña */ }

  function guardarPlan() {
    try {
      localStorage.setItem(CLAVE_PLAN, JSON.stringify([...plan.values()].map((p) => [p.id, p.inicio, p.sinHora, p.entradas ? 1 : 0])));
    } catch (_) { /* idem */ }
  }

  function alternarPlan(id, inicio) {
    const clave = clavePlan(id, inicio);
    if (plan.has(clave)) plan.delete(clave);
    else plan.set(clave, { id, inicio, sinHora: porId.get(id).funciones.find(([i]) => i === inicio)?.[1] || false, entradas: false });
    guardarPlan();
  }

  // Un cartelito que aparece un momento arriba de un botón, para explicar qué hizo ("Tengo entradas").
  let globito = null;
  let esperaGlobito = null;
  function mostrarGlobito(boton, texto) {
    if (!globito) {
      globito = el("div", { class: "globito", role: "status" });
      document.body.appendChild(globito);
    }
    globito.textContent = texto;
    globito.classList.remove("visible");
    const r = boton.getBoundingClientRect();
    const ancho = globito.offsetWidth;
    const izquierda = Math.min(Math.max(8, r.left + r.width / 2 - ancho / 2), document.documentElement.clientWidth - ancho - 8);
    globito.style.left = `${izquierda + window.scrollX}px`;
    globito.style.top = `${r.top + window.scrollY - globito.offsetHeight - 10}px`;
    globito.style.setProperty("--flecha", `${r.left + r.width / 2 - izquierda}px`);
    requestAnimationFrame(() => globito.classList.add("visible"));
    clearTimeout(esperaGlobito);
    esperaGlobito = setTimeout(() => globito.classList.remove("visible"), 1800);
  }

  // El botón 🎟️ de las listas del plan: marca (o desmarca) que ya tenés entradas para esa función.
  function botonEntradas(p, evento) {
    return el("button", {
      type: "button", class: `entradas${p.entradas ? " con-entradas" : ""}`, "data-entradas": clavePlan(p.id, p.inicio),
      "aria-pressed": String(Boolean(p.entradas)), "aria-label": `Ya tengo entradas para ${evento.titulo}`,
      title: p.entradas ? "Ya tenés entradas (tocá para desmarcar)" : "Marcá si ya tenés entradas",
    }, el("span", { "aria-hidden": "true" }, "🎟️"));
  }

  const elegidasOrdenadas = () => [...plan.values()].sort((a, b) => a.inicio.localeCompare(b.inicio));

  // --- Estado de los filtros --------------------------------------------------------------------
  const FILTROS_INICIALES = {
    periodo: "todo", dia: null, tipos: [], sub: "",
    presupuesto: "", programa: "", sala: "", ciclo: "", texto: "", excluir: [], donde: [],
  };
  // "Dónde pasa": el tipo de lugar (bares y cafés, espacios culturales, salas chicas y grandes, al aire libre; config/donde_pasa.toml).
  // Se suman entre sí y achican lo elegido en tipo: Música + Bares y cafés = música en bares.
  // Cada evento trae su lista: el grupo del lugar y "aire_libre" si lo es (Teatro de Verano: sala grande y aire libre).
  const dondeDe = (evento) => evento.donde || [];
  const nombreDonde = (clave) => (clave === "aire_libre" ? "Al aire libre" : `En ${(datos.dondePasa[clave] || clave).toLowerCase()}`);
  // El orden no es un filtro: "Borrar todo" no lo toca.
  let estado = { seccion: "agenda", mes: hoy.slice(0, 7), planMes: hoy.slice(0, 7), orden: ordenGuardado, ...FILTROS_INICIALES };

  // Tipos de evento elegidos: "categoria:teatro" o "etiqueta:bar". Los rubros se suman entre sí (teatro o música); las
  // etiquetas van aparte, como "Solo en bares", y achican lo elegido (solo en bares + música: música en bares).
  const categoriasElegidas = () => estado.tipos.filter((t) => t.startsWith("categoria:")).map((t) => t.slice(10));
  const etiquetasElegidas = () => estado.tipos.filter((t) => t.startsWith("etiqueta:")).map((t) => t.slice(9));
  // Los subtipos (géneros de música, por ejemplo) solo se ofrecen con un único rubro elegido (con o sin etiquetas).
  const unaCategoria = () => (categoriasElegidas().length === 1 ? categoriasElegidas()[0] : "");
  const nombreTipo = (tipo) => {
    const [clase, valor] = tipo.split(":");
    return clase === "categoria" ? datos.categorias[valor] : `Solo en ${(NOMBRE_ETIQUETA[valor] || valor).toLowerCase()}`;
  };

  // Etiquetas que cruzan rubros: se filtran y se excluyen como un tipo más.
  // ("museo" también existe en los datos, para el mapa, pero no es un filtro: un "Museos" excluido de antes se descarta.)
  const NOMBRE_ETIQUETA = { festival: "Festivales", bar: "Bares" };

  // Lo excluido ("nada de infantil") queda guardado en este navegador, como el plan.
  const CLAVE_EXCLUIR = "lgc-excluir";
  try {
    const guardado = JSON.parse(localStorage.getItem(CLAVE_EXCLUIR) || "[]");
    estado.excluir = guardado.filter((c) => c in NOMBRE_ETIQUETA || c in datos.categorias);
  } catch (_) { /* sin almacenamiento disponible: la exclusión dura lo que la pestaña */ }

  function guardarExcluir() {
    try { localStorage.setItem(CLAVE_EXCLUIR, JSON.stringify(estado.excluir)); } catch (_) { /* idem */ }
  }

  // Bienvenida de la primera visita: se muestra hasta que se cierra.
  const CLAVE_BIENVENIDA = "lgc-bienvenida";
  let bienvenidaVista = false;
  try { bienvenidaVista = localStorage.getItem(CLAVE_BIENVENIDA) === "vista"; } catch (_) { /* sin almacenamiento: se muestra cada vez */ }

  function cerrarBienvenida() {
    bienvenidaVista = true;
    document.getElementById("bienvenida").hidden = true;
    try { localStorage.setItem(CLAVE_BIENVENIDA, "vista"); } catch (_) { /* idem */ }
    document.getElementById("resultados").focus({ preventScroll: true });
  }

  function diasDelPeriodo() {
    if (estado.periodo === "dia") return [estado.dia];
    if (estado.periodo === "hoy") return [hoy];
    if (estado.periodo === "manana") return [sumarDias(hoy, 1)];
    if (estado.periodo === "semana") return rango(hoy, 7);
    if (estado.periodo === "finde") {
      const semana = diaSemana(hoy);
      const desde = semana === 0 || semana >= 5 ? 0 : 5 - semana; // desde el viernes (o hoy, si ya es finde)
      const hasta = semana === 0 ? 0 : 7 - semana; // hasta el domingo
      return rango(sumarDias(hoy, desde), hasta - desde + 1);
    }
    return null; // "todo"
  }

  function coincide(evento, { ignorarFecha = false } = {}) {
    const s = estado.seccion;
    if (s === "gratis" && evento.presupuesto !== "gratis") return false;
    if (s === "promos" && !evento.promos.length) return false;
    if (s === "festivales" && !evento.etiquetas.includes("festival")) return false;
    // Lo excluido no aparece, salvo en su propia pestaña (en Festivales se ven los festivales aunque estén excluidos).
    if (estado.excluir.includes(evento.categoria)) return false;
    for (const etiqueta of evento.etiquetas) {
      if (estado.excluir.includes(etiqueta) && !(etiqueta === "festival" && s === "festivales")) return false;
    }
    // "Sin bares": también los bares y cafés de "Dónde pasa" (no solo los que vienen de Instagram).
    if (estado.excluir.includes("bar") && dondeDe(evento).includes("bares")) return false;
    const rubros = categoriasElegidas();
    const etiquetasPedidas = etiquetasElegidas();
    if (rubros.length && !rubros.includes(evento.categoria)) return false;
    if (etiquetasPedidas.length && !etiquetasPedidas.some((etiqueta) => evento.etiquetas.includes(etiqueta))) return false;
    if (estado.donde.length && !estado.donde.some((clave) => dondeDe(evento).includes(clave))) return false;
    if (unaCategoria()) {
      if (estado.sub === "otros" && evento.sub) return false;
      if (estado.sub && estado.sub !== "otros" && evento.sub !== estado.sub) return false;
    }
    if (estado.presupuesto && s !== "gratis" && evento.presupuesto !== estado.presupuesto) return false;
    if (estado.programa && !evento.promos.includes(estado.programa)) return false;
    if (estado.sala && evento.lugar !== estado.sala) return false;
    if (estado.ciclo && evento.ciclo !== estado.ciclo) return false;
    if (estado.texto && !tieneTodas(evento.textoPlano, palabrasDe(estado.texto))) return false;
    if (s === "plan") return evento.dias.some((d) => d.startsWith(estado.planMes));
    if (!ignorarFecha) {
      const dias = diasDelPeriodo();
      if (dias && !evento.dias.some((d) => dias.includes(d))) return false;
    }
    return true;
  }

  // --- Filtros activos: chips que se borran de a uno -------------------------------------------
  const NOMBRE_PERIODO = { hoy: "Hoy", manana: "Mañana", finde: "Este finde", semana: "Próximos 7 días", todo: "Todas las fechas" };
  const NOMBRE_PRECIO = Object.fromEntries(
    Array.from(document.querySelectorAll("#presupuestos button")).map((b) => [b.dataset.presupuesto, b.firstChild.textContent.trim()]),
  );

  function filtrosActivos() {
    const activos = [];
    if (estado.periodo !== "todo" && estado.seccion !== "plan") {
      activos.push(["periodo", estado.periodo === "dia" ? textoFuncion([estado.dia, true]) : NOMBRE_PERIODO[estado.periodo]]);
    }
    for (const tipo of estado.tipos) activos.push([`tipo:${tipo}`, nombreTipo(tipo)]);
    for (const clave of estado.donde) activos.push([`donde:${clave}`, nombreDonde(clave)]);
    if (estado.sub && unaCategoria()) {
      const otros = datos.subcategoriasOtros[unaCategoria()] || "Otros";
      activos.push(["sub", estado.sub === "otros" ? otros : (datos.subcategorias[unaCategoria()] || {})[estado.sub]]);
    }
    if (estado.presupuesto && estado.seccion !== "gratis") activos.push(["presupuesto", NOMBRE_PRECIO[estado.presupuesto]]);
    if (estado.programa) activos.push(["programa", estado.programa]);
    if (estado.sala) activos.push(["sala", datos.lugares[estado.sala]?.nombre || "Sala"]);
    if (estado.ciclo) {
      const nombre = datos.ciclos[estado.ciclo];
      activos.push(["ciclo", /^ciclo/i.test(nombre) ? nombre : `Ciclo: ${nombre}`]);
    }
    if (estado.texto.trim()) activos.push(["texto", `“${estado.texto.trim()}”`]);
    for (const clave of estado.excluir) {
      activos.push([`excluir:${clave}`, `Sin ${(NOMBRE_ETIQUETA[clave] || datos.categorias[clave]).toLowerCase()}`]);
    }
    return activos;
  }

  function dibujarActivos() {
    const activos = filtrosActivos();
    const chips = activos.map(([clave, texto]) => el("button", {
      type: "button", class: "chip-activo", "data-borrar": clave, "aria-label": `Quitar filtro: ${texto}`,
    }, el("span", {}, texto), el("span", { "aria-hidden": "true" }, "×")));
    if (activos.length > 1) chips.push(el("button", { type: "button", class: "borrar-todo", "data-borrar": "todo" }, "Borrar todo"));
    document.getElementById("activos").replaceChildren(...chips);
    document.querySelector(".filtros-titulo .borrar-todo").hidden = activos.length === 0;
    for (const cuenta of document.querySelectorAll(".cuenta-filtros")) {
      cuenta.hidden = activos.length === 0;
      cuenta.textContent = activos.length;
    }
  }

  function borrar(clave) {
    if (clave === "todo") return { ...FILTROS_INICIALES };
    if (clave === "periodo") return { periodo: "todo", dia: null };
    if (clave.startsWith("tipo:")) return { tipos: estado.tipos.filter((t) => t !== clave.slice(5)), sub: "" };
    if (clave.startsWith("excluir:")) return { excluir: estado.excluir.filter((c) => c !== clave.slice(8)) };
    if (clave.startsWith("donde:")) return { donde: estado.donde.filter((c) => c !== clave.slice(6)) };
    return { [clave]: FILTROS_INICIALES[clave] };
  }

  // --- Carriles: un carril por día, que se desliza de costado -----------------------------------
  // Así la página se recorre día por día y no evento por evento. Las temporadas y muestras largas
  // van una sola vez, en el carril "En cartel", para no repetirse todos los días.
  const DIAS_POR_TANDA = 6;
  let carrilesPendientes = [];
  let observador = null;

  function marcarBotonPlan(boton, id, inicio) {
    const enPlan = plan.has(clavePlan(id, inicio));
    boton.dataset.agregarFuncion = clavePlan(id, inicio);
    // Los días para elegir de una feria ("＋ lun 21 dic"): el botón lleva el día en vez de "Mi plan".
    boton.textContent = boton.dataset.diaPlan ? `${enPlan ? "✓" : "＋"} ${boton.dataset.diaPlan}` : enPlan ? "✓ En mi plan" : "＋ Mi plan";
    boton.classList.toggle("en-plan", enPlan);
    // Para lectores de pantalla: el botón dice de qué evento es y si ya está en el plan.
    boton.setAttribute("aria-pressed", String(enPlan));
    boton.setAttribute("aria-label", `Mi plan: ${porId.get(id)?.titulo || ""}, ${textoFuncion([inicio, false])}`);
    boton.title = enPlan ? "Quitar de mi plan" : `Agregar la función del ${textoFuncion([inicio, false])} a mi plan`;
  }

  // "Invitá a alguien": comparte una función con el menú del celular (WhatsApp, Telegram, mail…) o, si el
  // navegador no lo tiene, abre WhatsApp con el mensaje armado.
  function marcarCompartir(boton, evento, inicio) {
    if (!boton) return;
    boton.dataset.compartir = clavePlan(evento.id, inicio);
    boton.setAttribute("aria-label", `Invitá a alguien a ${evento.titulo}`);
  }

  async function compartir(id, inicio) {
    const evento = porId.get(id);
    const sinHora = evento.funciones.find(([i]) => i === inicio)?.[1] ?? false;
    const texto = [
      `¿Vamos? ${evento.titulo}`,
      `📅 ${mayuscula(textoFuncion([inicio, sinHora]))}`,
      `📍 ${[nombreLugar(evento), evento.precioTexto].filter(Boolean).join(" · ")}`,
      `🎟️ ${evento.url}`,
      "",
      `Lo vi en La Gestoría Cultural: ${URL_SITIO}`,
    ].join("\n");
    if (navigator.share) {
      try {
        await navigator.share({ title: evento.titulo, text: texto });
        return;
      } catch (error) {
        if (error.name === "AbortError") return; // la persona cerró el menú
      }
    }
    window.open(`https://wa.me/?text=${encodeURIComponent(texto)}`, "_blank", "noopener");
  }

  // Copia de la tarjeta de un evento, mostrando una función en particular.
  // Los posts de bares (Instagram) sin hora en el texto: casi siempre está en la imagen del post.
  const horaEnInstagram = (evento) => /instagram\.com\//.test(evento.url);
  const sinHoraTexto = (evento) => (horaEnInstagram(evento) ? "Hora en Instagram" : "Todo el día");

  function tarjetaPara(evento, [inicio, sinHora]) {
    const copia = evento.tarjeta.cloneNode(true);
    const hora = copia.querySelector(".proxima");
    if (!hora) { // una exposición: muestra su período, igual en todos los días
      marcarBotonPlan(copia.querySelector(".agregar-plan"), evento.id, inicio);
      marcarCompartir(copia.querySelector(".compartir"), evento, inicio);
      return copia;
    }
    hora.textContent = textoFuncion([inicio, sinHora]) + (sinHora && horaEnInstagram(evento) ? " · hora en Instagram" : "");
    hora.dateTime = inicio;
    const otras = evento.funciones.length - 1;
    const mas = copia.querySelector(".mas");
    if (mas) mas.textContent = otras ? `+${plural(otras, "función").replace("funcións", "funciones")}` : "";
    marcarBotonPlan(copia.querySelector(".agregar-plan"), evento.id, inicio);
    marcarCompartir(copia.querySelector(".compartir"), evento, inicio);
    return copia;
  }

  // En el celular cada día es una lista (no un carril de costado) y muestra los primeros; el resto, con "Ver los…".
  const VISIBLES_EN_LISTA = 5;

  // Cada día se puede plegar tocando su título (por ejemplo, para saltear hoy y ver los próximos días).
  const carrilesPlegados = new Set();

  function carril(titulo, detalle, elementos, clase = "", clave = titulo) {
    const plegado = carrilesPlegados.has(clave);
    const idPista = `carril-${clave.replace(/[^\w-]/g, "")}`;
    const pista = el("ul", { class: "carril-pista", id: idPista }, ...elementos);
    const recortado = elementos.length > VISIBLES_EN_LISTA;
    const verTodos = recortado
      ? el("button", { type: "button", class: "ver-todos", "data-ver-todos": "" }, `Ver los ${elementos.length} eventos`)
      : null;
    return el("section", { class: `carril ${clase} ${recortado ? "recortado" : ""} ${plegado ? "plegado" : ""}`.replace(/\s+/g, " ").trim() },
      el("header", { class: "carril-cabezal" },
        el("h2", {}, el("button", {
          type: "button", class: "carril-plegar", "data-plegar-carril": clave, "aria-expanded": String(!plegado), "aria-controls": idPista,
        }, el("span", { class: "chevron", "aria-hidden": "true" }, "▾"), titulo, detalle ? el("small", {}, detalle) : null)),
        el("div", { class: "carril-flechas" },
          el("button", { type: "button", class: "cal-flecha", "data-desplazar": "-1", "aria-label": "Anteriores" }, "‹"),
          el("button", { type: "button", class: "cal-flecha", "data-desplazar": "1", "aria-label": "Siguientes" }, "›"))),
      pista, verTodos);
  }

  function nombreCarril(dia) {
    if (dia === hoy) return `Hoy · ${tituloDia(dia).toLowerCase()}`;
    if (dia === sumarDias(hoy, 1)) return `Mañana · ${tituloDia(dia).toLowerCase()}`;
    return tituloDia(dia);
  }

  function dibujarCarriles() {
    const contenedor = document.getElementById("carriles");
    const visibles = eventos.filter((e) => coincide(e));
    const dias = diasDelPeriodo();
    const enRango = (dia) => dia >= hoy && (!dias || dias.includes(dia));

    const enCartel = visibles.filter((e) => e.enCartel);
    const porDia = new Map();
    // Las actividades de un especial (las 140 de la Noche de las Librerías) no inundan su día: van todas en una
    // tarjeta que lleva a su programa. Si se busca algo o se elige una sala, se ven sueltas.
    const agruparEspeciales = !estado.texto.trim() && !estado.sala && !estado.ciclo;
    const especialesPorDia = new Map(); // día -> Map(id del especial -> { jornada, cantidad, lugares })
    for (const evento of visibles) {
      if (evento.enCartel) continue;
      const jornada = agruparEspeciales && !esTemporada(jornadaDe.get(evento.id)) ? jornadaDe.get(evento.id) : null;
      const vistos = new Set();
      for (const funcion of evento.funciones) {
        // Lo de la madrugada de un especial (la 1 del sábado) es de su noche (el viernes).
        const madrugada = jornada && Number(funcion[0].slice(11, 13)) < 6;
        const dia = madrugada ? sumarDias(funcion[0].slice(0, 10), -1) : funcion[0].slice(0, 10);
        if (!enRango(dia) || vistos.has(dia)) continue;
        vistos.add(dia);
        if (jornada) {
          if (!especialesPorDia.has(dia)) especialesPorDia.set(dia, new Map());
          const delDia = especialesPorDia.get(dia);
          if (!delDia.has(jornada.id)) delDia.set(jornada.id, { jornada, cantidad: 0, lugares: new Set() });
          delDia.get(jornada.id).cantidad += 1;
          delDia.get(jornada.id).lugares.add(evento.lugar);
          continue;
        }
        if (!porDia.has(dia)) porDia.set(dia, []);
        porDia.get(dia).push([evento, funcion]);
      }
    }
    for (const dia of especialesPorDia.keys()) if (!porDia.has(dia)) porDia.set(dia, []);

    const secciones = [];
    for (const dia of [...porDia.keys()].sort()) {
      // Primero lo que tiene hora; al final lo que no tiene (exposiciones, actividades de todo el día). Entre lo
      // que tiene hora, el orden elegido (ver ORDENES).
      const items = porDia.get(dia).sort((a, b) => (a[1][1] - b[1][1]) || ORDENES[estado.orden](a, b));
      const resumenes = [...(especialesPorDia.get(dia)?.values() || [])];
      const cantidad = items.length + resumenes.reduce((total, r) => total + r.cantidad, 0);
      secciones.push(() => carril(nombreCarril(dia), plural(cantidad, "evento"),
        [...resumenes.map(tarjetaDeEspecial), ...items.map(([e, f]) => tarjetaPara(e, f))], diaSemana(dia) % 6 === 0 ? "carril-finde" : "", dia));
    }
    // Lo que se repite durante semanas (temporadas, exposiciones, talleres) va al final, con su título:
    // no tapa lo que pasa cada día, pero tampoco se esconde.
    if (enCartel.length) {
      // Por la próxima fecha, salvo que se pida por tipo o por precio.
      const items = enCartel.map((e) => [e, e.funciones.find(([i]) => enRango(i.slice(0, 10))) || e.funciones[0]])
        .sort(["tipo", "precio"].includes(estado.orden) ? ORDENES[estado.orden] : porHora);
      secciones.push(() => carril("Con muchas fechas · en exhibición", "obras, exposiciones, talleres y visitas que se repiten durante semanas",
        items.map(([e, f]) => tarjetaPara(e, f)), "carril-cartel", "en-cartel"));
    }

    // Se dibujan de a tandas a medida que se baja, para no armar cientos de tarjetas de una.
    observador?.disconnect();
    contenedor.replaceChildren();
    carrilesPendientes = secciones;
    const centinela = el("div", { class: "centinela", "aria-hidden": "true" });
    const tanda = () => {
      for (const armar of carrilesPendientes.splice(0, DIAS_POR_TANDA)) contenedor.insertBefore(armar(), centinela);
      if (!carrilesPendientes.length) observador?.disconnect();
    };
    contenedor.appendChild(centinela);
    tanda();
    if (carrilesPendientes.length && "IntersectionObserver" in window) {
      observador = new IntersectionObserver((entradas) => {
        if (entradas.some((e) => e.isIntersecting)) tanda();
      }, { rootMargin: "800px" });
      observador.observe(centinela);
    } else {
      while (carrilesPendientes.length) tanda();
    }

    const cantidad = visibles.length;
    document.getElementById("resumen").replaceChildren(el("strong", {}, String(cantidad)),
      ` evento${cantidad === 1 ? "" : "s"} · ${estado.periodo === "dia" ? textoFuncion([estado.dia, true]) : NOMBRE_PERIODO[estado.periodo].toLowerCase()}`,
      porDia.size > 1 ? ` · ${porDia.size} días` : "");
    document.getElementById("vacio").hidden = cantidad > 0;
  }

  // --- Calendario chico del costado (elige un día en la agenda) ---------------------------------
  function dibujarCalendario() {
    const [anio, mes] = estado.mes.split("-").map(Number);
    document.getElementById("cal-mes").textContent = nombreMes(estado.mes);
    const primero = `${estado.mes}-01`;
    const diasEnMes = new Date(Date.UTC(anio, mes, 0)).getUTCDate();

    const conteo = new Map();
    for (const evento of eventos) {
      if (!coincide(evento, { ignorarFecha: true })) continue;
      for (const dia of new Set(evento.dias)) conteo.set(dia, (conteo.get(dia) || 0) + 1);
    }
    const maximo = Math.max(1, ...rango(primero, diasEnMes).map((d) => conteo.get(d) || 0));
    const periodo = diasDelPeriodo();

    const celdas = [];
    for (let i = 0; i < (diaSemana(primero) + 6) % 7; i++) celdas.push(el("span", { class: "cal-dia fuera" }));
    for (const dia of rango(primero, diasEnMes)) {
      const cantidad = conteo.get(dia) || 0;
      // Hasta 0.62 de cobalto: más oscuro, el número deja de leerse con contraste suficiente.
      const intensidad = 0.12 + 0.5 * cantidad / maximo;
      const boton = el("button", {
        type: "button", "data-dia": dia, "aria-label": `${textoFuncion([dia, true])}: ${plural(cantidad, "evento")}`,
        class: ["cal-dia", dia === hoy && "hoy", dia < hoy && "pasado", !cantidad && "sin-eventos",
          estado.periodo === "dia" && estado.dia === dia && "elegido",
          periodo && estado.periodo !== "dia" && periodo.includes(dia) && "en-periodo"].filter(Boolean).join(" "),
      }, String(Number(dia.slice(8))), el("small", {}, cantidad ? String(cantidad) : ""));
      boton.style.setProperty("--intensidad", intensidad.toFixed(2));
      boton.disabled = dia < hoy;
      celdas.push(boton);
    }
    document.getElementById("cal-grilla").replaceChildren(...celdas);
  }

  // --- Mapa -------------------------------------------------------------------------------------
  let mapa = null;
  let capaMarcadores = null;
  // Los colores de la paleta, uno por tipo de lugar (ver TIPOS_DE_LUGAR en generar.py).
  const COLORES_LUGAR = { grande: "#3256A8", sala: "#F06C4F", museo: "#E4A94A", otro: "#F4E9D5" };
  const COLOR_BORDE = "#18264A";

  function cargarLeaflet() {
    if (window.L) return Promise.resolve();
    // Con su hash (integrity): si el archivo del CDN cambiara, el navegador no lo usa.
    document.head.appendChild(el("link", {
      rel: "stylesheet", href: "https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.css", crossorigin: "anonymous",
      integrity: "sha512-h9FcoyWjHcOcmEVkxOfTLnmZFWIH0iZhZT1H2TbOq55xssQGEJHEaIm+PgoUaZbRvQTNTluNOEfb1ZRy6D3BOw==",
    }));
    return new Promise((resolver, rechazar) => {
      const script = el("script", {
        src: "https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.js", crossorigin: "anonymous",
        integrity: "sha512-puJW3E/qXDqYp9IfhAI54BJEaWIfloJ7JWs7OeD5i6ruC9JZL1gERT1wjtwXFlh7CjE7ZJ+/vcRZRkIYIb6p4g==",
      });
      script.onload = resolver;
      script.onerror = rechazar;
      document.head.appendChild(script);
    });
  }

  // La rueda del mouse hace zoom solo después de tocar el mapa (si no, al bajar por la página el mapa la
  // atraparía). El pellizco del touchpad llega como rueda con Ctrl y hace zoom siempre; en el celular,
  // el pellizco con dos dedos lo maneja Leaflet.
  function activarZoomConRueda(contenedor) {
    let activa = false;
    let esperaPista = null;
    const pista = el("div", { class: "mapa-pista", "aria-hidden": "true" }, "Tocá el mapa para hacer zoom con la rueda, o pellizcá");
    contenedor.appendChild(pista);
    contenedor.addEventListener("wheel", (e) => {
      if (e.ctrlKey || activa) return;
      e.stopPropagation(); // Leaflet no se entera y la página baja como siempre
      pista.classList.add("visible");
      clearTimeout(esperaPista);
      esperaPista = setTimeout(() => pista.classList.remove("visible"), 1500);
    }, { capture: true });
    contenedor.addEventListener("pointerdown", () => { activa = true; pista.classList.remove("visible"); });
    contenedor.addEventListener("mouseleave", () => { activa = false; });
  }

  // En el celular, como en Google Maps: un dedo mueve la página (el mapa no la atrapa) y dos dedos mueven
  // y acercan el mapa. Sobre el mapa el pellizco siempre es del mapa, así que no agranda la página entera.
  // Si se arrastra con un dedo, aparece la pista.
  const TACTIL = window.matchMedia("(pointer: coarse)").matches;

  function activarDosDedos(contenedor) {
    let esperaPista = null;
    const pista = el("div", { class: "mapa-pista", "aria-hidden": "true" }, "Usá dos dedos para mover y acercar el mapa");
    contenedor.appendChild(pista);
    contenedor.addEventListener("touchmove", (e) => {
      if (e.touches.length !== 1) {
        pista.classList.remove("visible");
        return;
      }
      pista.classList.add("visible");
      clearTimeout(esperaPista);
      esperaPista = setTimeout(() => pista.classList.remove("visible"), 1200);
    }, { passive: true });
  }

  // Un botón para volver a ver todos los puntos, después de haber acercado o movido el mapa.
  let limitesDelMapa = null;
  function agregarBotonVerTodo() {
    const Control = L.Control.extend({
      options: { position: "topleft" },
      onAdd() {
        const caja = el("div", { class: "leaflet-bar ver-todo" });
        const boton = el("button", { type: "button", title: "Volver a ver todo el mapa", "aria-label": "Volver a ver todo el mapa" }, "⤢");
        boton.addEventListener("click", (e) => {
          e.stopPropagation();
          if (limitesDelMapa) mapa.fitBounds(limitesDelMapa, { padding: [30, 30], maxZoom: 15 });
        });
        L.DomEvent.disableClickPropagation(caja);
        caja.appendChild(boton);
        return caja;
      },
    });
    mapa.addControl(new Control());
  }

  async function dibujarMapa() {
    await cargarLeaflet();
    if (!mapa) {
      const contenedor = document.getElementById("mapa");
      mapa = L.map(contenedor, { wheelPxPerZoomLevel: 90, dragging: !TACTIL }).setView([-34.895, -56.17], 12);
      if (TACTIL) activarDosDedos(contenedor);
      else activarZoomConRueda(contenedor);
      agregarBotonVerTodo();
      // Tiles de OpenStreetMap: gratis y sin API key (con atribución). El color se ajusta por CSS.
      L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 19,
        attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
      }).addTo(mapa);
      capaMarcadores = L.layerGroup().addTo(mapa);
    }
    mapa.invalidateSize();
    capaMarcadores.clearLayers();

    const porLugar = new Map();
    const aproximados = new Map();  // recorridos ubicados por una de sus paradas
    for (const evento of eventos) {
      if (!coincide(evento)) continue;
      porLugar.set(evento.lugar, (porLugar.get(evento.lugar) || 0) + 1);
      if (evento.aprox) aproximados.set(evento.lugar, (aproximados.get(evento.lugar) || 0) + 1);
    }
    const puntos = [];
    for (const [lugarId, cantidad] of porLugar) {
      const lugar = datos.lugares[lugarId];
      if (!lugar || lugar.lat == null) continue;
      const boton = el("button", { type: "button", class: "ver-sala" }, "Ver sus eventos");
      boton.addEventListener("click", () => cambiar({ sala: lugarId, seccion: "agenda" }));
      const tipo = lugar.tipo || "otro";
      const aprox = aproximados.get(lugarId) || 0;
      const nota = !aprox ? null : el("span", { class: "aproximada" },
        aprox === cantidad ? "Ubicación aproximada" : `${aprox} con ubicación aproximada`);
      const punto = L.circleMarker([lugar.lat, lugar.lon], {
        radius: 7 + Math.min(14, Math.sqrt(cantidad) * 3),
        className: `punto tipo-${tipo}`, color: COLOR_BORDE, weight: 2, fillColor: COLORES_LUGAR[tipo], fillOpacity: 0.9,
      }).bindPopup(el("div", {}, el("strong", {}, lugar.nombre), el("br"), el("span", { class: "tipo-popup" }, datos.tiposDeLugar[tipo]), el("br"), plural(cantidad, "evento"), el("br"), ...(nota ? [nota, el("br")] : []), boton))
        .bindTooltip(`${lugar.nombre} · ${plural(cantidad, "evento")}`, { direction: "top", offset: [0, -8] })
        .addTo(capaMarcadores);
      // Al pasar el mouse, el punto crece (por CSS) y queda adelante de los vecinos.
      punto.on("mouseover", () => punto.bringToFront());
      puntos.push([lugar.lat, lugar.lon]);
    }
    limitesDelMapa = puntos.length ? puntos : null;
    if (puntos.length) mapa.fitBounds(puntos, { padding: [30, 30], maxZoom: 15 });
  }

  // --- Especiales: el programa de una jornada grande (la Noche de las Librerías…) ------------------
  // Cada actividad es un evento más de la cartelera (con su compartir y su lugar en Mi plan). Acá se muestran
  // juntas para armar el recorrido de la noche: por lugar, por hora o en un mapa, y "Mi recorrido" con lo elegido.
  // Un especial que dura semanas (`vista = "temporada"`, Montevideo de las Artes) trae una actividad por función, cada
  // una en su sala (las obras giran por los barrios): el evento de cada una lleva solo esa función y esa sala.
  const esTemporada = (jornada) => jornada?.vista === "temporada";
  const actividadDeFuncion = (a) => {
    const evento = porId.get(a.id);
    const funcion = evento?.funciones.find(([inicio]) => inicio === a.inicio);
    return funcion ? { ...a, evento: { ...evento, funciones: [funcion], lugar: a.lugar } } : null;
  };
  const jornadas = (datos.especiales || []).map((jornada) => ({
    ...jornada,
    actividades: esTemporada(jornada)
      ? jornada.actividades.map(actividadDeFuncion).filter(Boolean)
      : jornada.actividades
        .map((a) => ({ ...a, evento: porId.get(a.id) }))
        .filter((a) => a.evento && a.evento.funciones.length),
  })).filter((jornada) => jornada.actividades.length);
  const jornadaDe = new Map(); // id de evento -> su especial
  for (const jornada of jornadas) for (const a of jornada.actividades) jornadaDe.set(a.id, jornada);
  // Si el especial ya terminó (no le queda ninguna actividad por delante) y la página todavía no se regeneró, se
  // vuelve sola a la de siempre: sin su pestaña, con "Mapa" en la barra del celular y "Festivales" en "Más".
  // Si hay ferias navideñas (diciembre), son ellas las que vuelven a la barra en lugar del especial, como cuando la
  // página se genera sin otro especial cerca (ver pestana_de_la_barra en generar.py).
  if (!jornadas.length && document.getElementById("especiales")) {
    const enBarra = document.querySelector('.pestana-especial[data-seccion="especiales"]');
    const botonFerias = document.querySelector('.boton-ferias[data-seccion="ferias"]');
    if (enBarra && datos.ferias && botonFerias) {
      enBarra.dataset.seccion = "ferias";
      enBarra.hidden = false;
      enBarra.innerHTML = '<svg class="icono-seccion" viewBox="0 0 24 24" width="22" height="22" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3.5v1.5"/><path d="M6.5 16.5V11a5.5 5.5 0 0 1 11 0v5.5l1.8 2H4.7z"/><path d="M10 21a2.2 2.2 0 0 0 4 0"/></svg>';
      enBarra.append("Ferias", el("span", { class: "solo-lectores" }, ` (${botonFerias.textContent.trim()})`));
      // En "Más", las ferias quedan primeras (y escondidas en el celular, porque ya están en la barra).
      botonFerias.classList.add("en-barra");
      botonFerias.parentElement.querySelector(".mas-mapa")?.after(botonFerias);
    } else if (enBarra) {
      document.getElementById("pestanas").classList.remove("con-especial");
    }
    for (const boton of document.querySelectorAll('.boton-especial[data-seccion="especiales"], .pestana-especial[data-seccion="especiales"]')) boton.hidden = true;
    if (!datos.ferias) for (const boton of document.querySelectorAll('[data-seccion="festivales"][hidden]')) boton.hidden = false;
  }

  // La hora en número, con la madrugada después de la medianoche (la 1 de la mañana es 25).
  const horaNoche = (iso) => {
    const h = Number(iso.slice(11, 13)) + Number(iso.slice(14, 16)) / 60;
    return h < 6 ? h + 24 : h;
  };
  const hhmm = (iso) => iso.slice(11, 16);
  const funcionDe = (a) => a.evento.funciones[0];
  const lugarDe = (a) => datos.lugares[a.evento.lugar] || {};
  // Un lugar sin barrio cargado toma el del especial, si lo dice (`barrio` en la config: "Ciudad Vieja"). Un especial con
  // zonas (Museos en la Noche, repartido por toda la ciudad) agrupa por zona en vez de por barrio.
  const barrioDe = (a) => a.zona || lugarDe(a).barrio || jornadaDe.get(a.id)?.barrio || "Otros barrios";
  // Los barrios por orden alfabético; las zonas, en el orden de la config (de Ciudad Vieja hacia afuera).
  const posicionZona = (jornada, barrio) => {
    const i = (jornada?.zonas || []).indexOf(barrio);
    return i < 0 ? 99 : i;
  };
  const compararBarrios = (jornada, x, y) => posicionZona(jornada, x) - posicionZona(jornada, y) || x.localeCompare(y, "es");
  // Lo que dura casi toda la noche va aparte: no es de ninguna hora en particular.
  const esLarga = ([inicio, , fin]) => Boolean(fin) && horaNoche(fin) - horaNoche(inicio) >= 3;
  const singular = (lugares) => lugares.replace(/es$/, "").replace(/s$/, "");
  const cuantosLugares = (n, lugares) => `${n} ${n === 1 ? singular(lugares) : lugares}`;
  const cuantas = (n) => `${n} ${n === 1 ? "actividad" : "actividades"}`;
  const enRecorrido = (a) => plan.has(clavePlan(a.id, funcionDe(a)[0]));
  const iconoCompartir = () => deposito.querySelector(".compartir svg")?.cloneNode(true) || "↗";
  const comoLlegar = (lugar) => `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(`${lugar.direccion || lugar.nombre}, Montevideo, Uruguay`)}`;
  // La cuenta de Instagram del lugar, si la sabemos: al lado de "Cómo llegar" (" · Instagram ↗").
  const instagramDe = (lugar) => (/^[A-Za-z0-9._]{1,30}$/.test(lugar.instagram || "")
    ? [" · ", el("a", { href: `https://www.instagram.com/${lugar.instagram}/`, target: "_blank", rel: "noopener",
        title: `@${lugar.instagram} en Instagram` }, "Instagram ↗")]
    : []);
  const ACENTOS = ["cobalto", "coral", "mostaza", "tinta"];

  // Qué partes se usan (para decidir qué dejar en el próximo especial): un evento anónimo de GoatCounter por botón,
  // sin cookies ni datos de nadie. Si el contador no cargó (bloqueadores, sin conexión), no pasa nada.
  // Con el especial adelante (especiales/museos/sumar-al-recorrido), para saber qué se usó en cada uno.
  function contarUso(que, jornada) {
    const ruta = jornada ? `${jornada.enlace || jornada.id}/${que}` : que;
    try {
      window.goatcounter?.count?.({ path: `especiales/${ruta}`, title: `Especiales: ${ruta}`, event: true });
    } catch (_) { /* nada */ }
  }

  const vistasEspeciales = new Map(); // id del especial -> filtros y modo elegidos
  function vistaDe(id) {
    if (!vistasEspeciales.has(id)) {
      // Arranca en la primera vista ("Por tipo" o "Por lugar"); el mapa (`mapa_programa`) va segundo.
      const modo = "lugares";
      vistasEspeciales.set(id, { modo, barrios: [], tipos: [], texto: "", plegadas: new Set(), panelAbierto: false });
    }
    return vistasEspeciales.get(id);
  }
  const conFiltros = (v) => Boolean(v.barrios.length || v.tipos.length || v.texto.trim());

  function filtrarJornada(jornada, v) {
    const palabras = palabrasDe(v.texto);
    return jornada.actividades.filter((a) => {
      if (v.barrios.length && !v.barrios.includes(barrioDe(a))) return false;
      if (v.tipos.length && !v.tipos.includes(a.evento.categoria)) return false;
      if (palabras.length && !tieneTodas(plano(`${a.evento.titulo} ${a.desc} ${nombreLugar(a.evento)} ${barrioDe(a)}`), palabras)) return false;
      return true;
    });
  }

  const chip = (texto, activo, atributos) => el("button", {
    type: "button", class: `esp-chip${activo ? " activo" : ""}`, "aria-pressed": String(activo), ...atributos,
  }, texto);
  const filaDeChips = (titulo, ...chips) => el("div", { class: "esp-fila", role: "group", "aria-label": titulo },
    el("span", { class: "esp-fila-titulo" }, titulo), el("div", { class: "esp-chips" }, ...chips));
  const contar = (lista, clave) => {
    const cuenta = new Map();
    for (const a of lista) cuenta.set(clave(a), (cuenta.get(clave(a)) || 0) + 1);
    return [...cuenta];
  };
  const alternar = (lista, valor) => (lista.includes(valor) ? lista.filter((x) => x !== valor) : [...lista, valor]);
  const textoMio = (n, jornada) => `★ ${esTemporada(jornada) ? `Mi plan ${jornada.corto || ""}`.trim() : "Mi recorrido"}${n ? ` (${n})` : ""}`;
  const palabraActividades = (jornada, n) => (esTemporada(jornada) ? (n === 1 ? "función" : "funciones") : (n === 1 ? "actividad" : "actividades"));

  function controlesJornada(jornada, v) {
    const barrios = contar(jornada.actividades, barrioDe).sort((a, b) => compararBarrios(jornada, a[0], b[0]));
    const tipos = contar(jornada.actividades, (a) => a.evento.categoria).sort((a, b) => b[1] - a[1]);
    const elegidas = jornada.actividades.filter(enRecorrido).length;
    const buscador = el("input", {
      type: "search", class: "esp-buscar", placeholder: "Buscá un nombre, un artista, un tema…",
      "aria-label": "Buscar en el programa", "data-esp-buscar": "",
    });
    buscador.value = v.texto;
    const enMio = v.modo === "mio";
    const modos = el("div", { class: "esp-arriba" },
      el("div", { class: "esp-modos", role: "group", "aria-label": "Cómo ver el programa" },
        ...(esTemporada(jornada)
          // Lo que dura semanas: por día o por obra (cada una con todas sus funciones), y el mapa de las salas.
          ? [["lugares", "Por día"], ["obra", "Por obra"], ...(jornada.mapaPrograma ? [["mapa", "Mapa"]] : [])]
          : [["lugares", jornada.vista === "tipo" ? "Por tipo" : `Por ${singular(jornada.lugares)}`],
            ...(jornada.mapaPrograma ? [["mapa", "Mapa"]] : []), ["hora", "Por hora"]])
          .map(([modo, texto]) => chip(texto, v.modo === modo, { "data-esp-modo": modo }))),
      chip(textoMio(elegidas, jornada), enMio, { "data-esp-modo": "mio", class: `esp-chip esp-mio${enMio ? " activo" : ""}` }));
    // En "Mi recorrido" no hay filtros: es tu lista. Tampoco en un especial chico (`filtros = false`).
    if (enMio || jornada.filtros === false) return el("div", { class: "esp-controles" }, modos);
    // Barrio y tipo: en la compu, a la vista; en el celular, en un panel que entra desde la izquierda, como los
    // filtros del resto de la página (con el botón "Filtros" al lado del buscador).
    const elegidos = v.barrios.length + v.tipos.length;
    const idPanel = `esp-panel-${jornada.id}`;
    const abrir = el("button", {
      type: "button", class: "abrir-filtros esp-abrir-filtros", "data-esp-abrir-filtros": "",
      "aria-controls": idPanel, "aria-expanded": String(v.panelAbierto),
    }, "Filtros", elegidos ? el("span", { class: "cuenta cuenta-filtros" }, String(elegidos)) : null);
    const atributosPanel = { class: `esp-panel${v.panelAbierto ? " abierto" : ""}`, id: idPanel, "aria-label": "Filtros del programa" };
    if (v.panelAbierto) Object.assign(atributosPanel, { role: "dialog", "aria-modal": "true" });
    const panel = el("div", atributosPanel,
      el("div", { class: "esp-panel-titulo" }, el("strong", {}, "Filtros"),
        elegidos ? el("button", { type: "button", class: "esp-borrar", "data-esp-borrar": "" }, "Borrar") : null,
        el("button", { type: "button", class: "cerrar-filtros", "data-esp-cerrar-filtros": "", "aria-label": "Cerrar filtros" }, "×")),
      // Con un solo barrio, filtrar por barrio no sirve: la fila no va.
      barrios.length > 1 && !jornada.mapaZonas ? filaDeChips(jornada.zonas ? "Zona" : "Barrio", chip("Todas", !v.barrios.length, { "data-esp-barrio": "" }),
        ...barrios.map(([barrio]) => chip(barrio, v.barrios.includes(barrio), { "data-esp-barrio": barrio }))) : null,
      filaDeChips("Tipo", chip("Todo", !v.tipos.length, { "data-esp-tipo": "" }),
        ...tipos.map(([tipo]) => chip(datos.categorias[tipo] || tipo, v.tipos.includes(tipo), { "data-esp-tipo": tipo }))),
      el("div", { class: "esp-panel-pie" },
        el("button", { type: "button", class: "boton-principal", "data-esp-cerrar-filtros": "" }, `Ver ${cuantas(filtrarJornada(jornada, v).length)}`)));
    return el("div", { class: "esp-controles" }, modos, el("div", { class: "esp-busqueda" }, buscador, abrir), panel,
      v.panelAbierto ? el("div", { class: "esp-velo", "data-esp-cerrar-filtros": "" }) : null);
  }

  // El botón de cada actividad: lo mismo que "＋ Mi plan", pero dicho como parte del recorrido.
  function etiquetarRecorrido(boton, temporada = Boolean(boton.closest(".temporada"))) {
    const enPlan = boton.classList.contains("en-plan");
    if (temporada) {
      boton.textContent = enPlan ? "★ En mi plan" : "＋ Mi plan";
      boton.title = enPlan ? "Sacar de mi plan" : "Sumar a mi plan";
      return;
    }
    boton.textContent = enPlan ? "★ En mi recorrido" : "＋ Mi recorrido";
    boton.title = enPlan ? "Sacar de mi recorrido" : "Sumar a mi recorrido (también queda en Mi plan)";
  }

  function botonesActividad(a) {
    const inicio = funcionDe(a)[0];
    const botonPlan = el("button", { type: "button", class: "agregar-plan" });
    marcarBotonPlan(botonPlan, a.id, inicio);
    etiquetarRecorrido(botonPlan, esTemporada(jornadaDe.get(a.id)));
    const botonCompartir = el("button", { type: "button", class: "compartir", title: "Invitá a alguien" }, iconoCompartir());
    marcarCompartir(botonCompartir, a.evento, inicio);
    return el("div", { class: "esp-acciones" }, botonCompartir, botonPlan);
  }

  // Con `alMapa` (un especial con mapa del programa), "Ver en el mapa" lleva al lugar en nuestro mapa en vez de a
  // Google Maps (el "Cómo llegar" sigue en la tarjeta del lugar, en el mapa).
  function filaActividad(a, { conLugar, comoLlegarAca = false, conTipo = true, alMapa = false, conDia = true, conTitulo = true }) {
    const [inicio, , fin] = funcionDe(a);
    const evento = a.evento;
    const jornada = jornadaDe.get(a.id);
    if (esTemporada(jornada)) return filaFuncion(jornada, a, { conDia, conTitulo, alMapa });
    return el("li", { class: `esp-act cat-${evento.categoria}${enRecorrido(a) ? " en-plan" : ""}` },
      el("time", { class: "esp-hora", datetime: inicio }, hhmm(inicio), fin ? el("small", {}, `a ${hhmm(fin)}`) : null),
      el("div", { class: "esp-cuerpo" },
        el("p", { class: "esp-titulo" }, evento.titulo),
        el("p", { class: "esp-meta" },
          conTipo ? el("span", { class: "esp-tipo" }, datos.categorias[evento.categoria] || "") : null,
          conLugar && !comoLlegarAca ? el("button", { type: "button", class: "esp-ir-lugar", "data-esp-lugar": evento.lugar, title: "Ver todo lo de este lugar" }, lugarDe(a).nombre || "") : null,
          conLugar && !comoLlegarAca ? el("span", { class: "esp-barrio-chico" }, barrioDe(a)) : null,
          // Sin vista por lugar (un especial "por tipo"): el lugar, su dirección y cómo llegar, ahí mismo.
          comoLlegarAca ? el("span", { class: "esp-lugar-chico" }, el("strong", {}, lugarDe(a).nombre || ""),
            lugarDe(a).direccion && lugarDe(a).direccion !== lugarDe(a).nombre ? ` · ${lugarDe(a).direccion}` : "") : null,
          comoLlegarAca && alMapa && lugarDe(a).lat != null
            ? el("button", { type: "button", class: "esp-como-llegar esp-enlace", "data-esp-ver-en-mapa": evento.lugar }, "Ver en el mapa")
            : comoLlegarAca ? el("a", { class: "esp-como-llegar", href: comoLlegar(lugarDe(a)), target: "_blank", rel: "noopener" }, "Cómo llegar ↗") : null,
          ...(comoLlegarAca ? instagramDe(lugarDe(a)) : [])),
        a.desc ? descripcionLarga(a.desc, evento.url) : null),
      botonesActividad(a));
  }

  // Una función de una temporada (Montevideo de las Artes): día y hora, la obra, la sala con su barrio y cómo llegar, la
  // edad si la tiene y cómo se consigue la entrada en esa sala (cada una tiene su modalidad).
  function filaFuncion(jornada, a, { conDia, conTitulo, alMapa }) {
    const [inicio] = funcionDe(a);
    const evento = a.evento;
    const lugar = lugarDe(a);
    const [, mes, numero] = inicio.slice(0, 10).split("-").map(Number);
    const publico = jornada.publico?.[a.id];
    const entradas = jornada.entradas?.[evento.lugar];
    return el("li", { class: `esp-act esp-funcion cat-${evento.categoria}${enRecorrido(a) ? " en-plan" : ""}` },
      el("time", { class: `esp-hora${conDia ? " con-dia" : ""}`, datetime: inicio },
        conDia ? el("small", {}, `${DIAS[diaSemana(inicio.slice(0, 10))]} ${numero} ${MESES[mes - 1].slice(0, 3)}`) : null, hhmm(inicio)),
      el("div", { class: "esp-cuerpo" },
        conTitulo ? el("p", { class: "esp-titulo" }, el("a", { href: evento.url, target: "_blank", rel: "noopener", title: "Ver la obra en la página oficial" }, evento.titulo)) : null,
        el("p", { class: "esp-meta" },
          conTitulo ? el("span", { class: "esp-tipo" }, jornada.nombresTipo?.[evento.categoria] || datos.categorias[evento.categoria] || "") : null,
          conTitulo && publico ? el("span", { class: "esp-publico" }, publico) : null,
          el("span", { class: "esp-lugar-chico" }, el("strong", {}, lugar.nombre || ""),
            lugar.barrio ? ` · ${lugar.barrio}` : "",
            lugar.direccion && lugar.direccion !== lugar.nombre ? ` · ${lugar.direccion}` : ""),
          alMapa && lugar.lat != null
            ? el("button", { type: "button", class: "esp-como-llegar esp-enlace", "data-esp-ver-en-mapa": evento.lugar }, "Ver en el mapa")
            : el("a", { class: "esp-como-llegar", href: comoLlegar(lugar), target: "_blank", rel: "noopener" }, "Cómo llegar ↗")),
        entradas ? el("p", { class: "esp-entradas" }, el("strong", {}, "Entradas: "), entradas) : null,
        conTitulo && a.desc ? descripcionLarga(a.desc, evento.url) : null),
      botonesActividad(a));
  }

  // Una descripción se ve en dos líneas. Si no entra, abajo aparece "Ver más", que la despliega entera (y "Ver
  // menos" la vuelve a plegar); también se abre tocando el texto. El botón aparece solo cuando hay algo escondido:
  // lo decide el ResizeObserver al medir, que también se entera cuando cambia el ancho o se despliega un bloque
  // que estaba plegado. Si la fuente la recortó (termina en "…"), lleva el enlace al original para seguir leyendo.
  const medirDescripcion = (p) => {
    const boton = p.nextElementSibling;
    if (boton && !p.classList.contains("abierta")) boton.hidden = p.scrollHeight <= p.clientHeight + 1;
  };
  const observadorDescripciones = "ResizeObserver" in window
    ? new ResizeObserver((entradas) => entradas.forEach((e) => medirDescripcion(e.target))) : null;

  function descripcionLarga(texto, url) {
    const recortada = texto.endsWith("…") && url;
    const p = el("p", { class: "esp-desc" }, texto,
      recortada ? el("a", { class: "esp-desc-fuente", href: url, target: "_blank", rel: "noopener" }, "Seguir leyendo ↗") : null);
    // Sin ResizeObserver (navegadores muy viejos) no se puede medir: el botón se ve siempre que el texto es largo.
    const boton = el("button", { type: "button", class: "esp-desc-mas", "aria-expanded": "false" }, "Ver más");
    boton.hidden = observadorDescripciones ? true : texto.length < 100;
    observadorDescripciones?.observe(p);
    return el("div", { class: "esp-desc-caja" }, p, boton);
  }

  function alternarDescripcion(caja) {
    const p = caja.querySelector(".esp-desc");
    const boton = caja.querySelector(".esp-desc-mas");
    const abierta = p.classList.toggle("abierta");
    if (!boton) return;
    boton.textContent = abierta ? "Ver menos" : "Ver más";
    boton.setAttribute("aria-expanded", String(abierta));
    if (!abierta) medirDescripcion(p);
  }

  document.addEventListener("click", (e) => {
    const caja = e.target.closest(".esp-desc-caja");
    if (!caja || e.target.closest("a")) return;
    // Tocar el texto lo abre solo si había algo escondido; el botón, siempre.
    const enBoton = e.target.closest(".esp-desc-mas");
    if (!enBoton && caja.querySelector(".esp-desc-mas")?.hidden) return;
    alternarDescripcion(caja);
  });

  const ordenNoche = (a, b) => (esTemporada(jornadaDe.get(a.id)) ? funcionDe(a)[0].localeCompare(funcionDe(b)[0]) : 0)
    || horaNoche(funcionDe(a)[0]) - horaNoche(funcionDe(b)[0])
    || (lugarDe(a).nombre || "").localeCompare(lugarDe(b).nombre || "", "es");

  function agruparPorLugar(lista) {
    const porLugar = new Map();
    for (const a of [...lista].sort(ordenNoche)) {
      if (!porLugar.has(a.evento.lugar)) porLugar.set(a.evento.lugar, []);
      porLugar.get(a.evento.lugar).push(a);
    }
    return [...porLugar].sort((x, y) => compararBarrios(jornadaDe.get(x[1][0].id), barrioDe(x[1][0]), barrioDe(y[1][0]))
      || (datos.lugares[x[0]]?.nombre || "").localeCompare(datos.lugares[y[0]]?.nombre || "", "es"));
  }

  // Por lugar, en el celular: un bloque por barrio y una tarjeta por lugar con sus actividades en orden.
  function vistaPorLugar(jornada, lista) {
    const porBarrio = new Map();
    for (const [lugarId, actividades] of agruparPorLugar(lista)) {
      const barrio = barrioDe(actividades[0]);
      if (!porBarrio.has(barrio)) porBarrio.set(barrio, []);
      porBarrio.get(barrio).push([lugarId, actividades]);
    }
    // Cada barrio se pliega tocando su nombre (arranca desplegado); se recuerda, como las horas.
    const v = vistaDe(jornada.id);
    let n = 0; // cada lugar con un color, en el mismo orden que las horas de "Por hora": así se distingue del siguiente
    return el("div", { class: "esp-por-lugar" }, ...[...porBarrio].map(([barrio, lugares]) => {
      const bloque = el("details", { class: "esp-barrio", "data-esp-bloque": `barrio:${barrio}` },
        el("summary", {}, el("span", { class: "esp-barrio-nombre" }, barrio), el("small", {}, cuantosLugares(lugares.length, jornada.lugares))),
        el("div", { class: "esp-lugares" }, ...lugares.map(([lugarId, actividades]) => {
          const lugar = datos.lugares[lugarId] || {};
          return el("article", { class: `esp-lugar acento-${ACENTOS[n++ % ACENTOS.length]}`, id: `esp-lugar-${lugarId}` },
            el("header", {},
              el("h5", {}, lugar.nombre || ""),
              el("p", { class: "esp-dir" }, lugar.direccion ? `${lugar.direccion} · ` : "",
                el("a", { href: comoLlegar(lugar), target: "_blank", rel: "noopener" }, "Cómo llegar ↗"), ...instagramDe(lugar))),
            el("ol", { class: "esp-actividades" }, ...actividades.map((a) => filaActividad(a, { conLugar: false }))));
        })));
      bloque.open = !v.plegadas.has(`barrio:${barrio}`);
      return bloque;
    }));
  }

  // Por tipo (un especial donde todo queda a pocas cuadras, como Sábados en Ciudad Vieja): un bloque por tipo de
  // evento, con sus actividades por hora y, en cada una, el lugar y cómo llegar.
  function vistaPorTipo(jornada, lista) {
    const porTipo = new Map();
    for (const a of [...lista].sort(ordenNoche)) {
      if (!porTipo.has(a.evento.categoria)) porTipo.set(a.evento.categoria, []);
      porTipo.get(a.evento.categoria).push(a);
    }
    const v = vistaDe(jornada.id);
    const nombre = (tipo) => jornada.nombresTipo?.[tipo] || datos.categorias[tipo] || tipo;
    return el("div", { class: "esp-por-lugar esp-por-tipo" }, ...[...porTipo]
      .sort((x, y) => y[1].length - x[1].length || nombre(x[0]).localeCompare(nombre(y[0]), "es"))
      .map(([tipo, actividades]) => {
        const bloque = el("details", { class: `esp-barrio cat-${tipo}`, "data-esp-bloque": `tipo:${tipo}` },
          el("summary", {}, el("span", { class: "esp-barrio-nombre" }, nombre(tipo)), el("small", {}, cuantas(actividades.length))),
          el("article", { class: "esp-lugar" },
            el("ol", { class: "esp-actividades" }, ...actividades.map((a) => filaActividad(a, { conLugar: true, comoLlegarAca: true, conTipo: false, alMapa: jornada.mapaPrograma })))));
        bloque.open = !v.plegadas.has(`tipo:${tipo}`);
        return bloque;
      }));
  }

  // Por lugar, como la grilla de un festival: en la compu, un renglón por lugar con las horas de costado; en el
  // celular, una columna por lugar con las horas hacia abajo (se desliza de costado para ver los demás).
  const ANCHA = window.matchMedia("(min-width: 900px)");

  // Dónde va cada actividad en la grilla: desde su hora hasta la de fin o, si no la dice, hasta la siguiente del
  // mismo lugar (como mucho una hora y como poco media). Lo que se pisa en un mismo lugar va en otro carril.
  function armarGrilla(lista) {
    const empieza = (a) => horaNoche(funcionDe(a)[0]);
    const desde = Math.max(17, Math.floor(Math.min(...lista.map(empieza))));
    let hasta = desde + 2;
    const filas = agruparPorLugar(lista).map(([lugarId, actividades]) => {
      const finCarriles = [];
      const bloques = actividades.map((a, i) => {
        const inicio = empieza(a);
        const fin = funcionDe(a)[2];
        const siguiente = actividades.slice(i + 1).map(empieza).find((h) => h > inicio);
        const termina = fin ? horaNoche(fin) : Math.max(inicio + 0.5, Math.min(inicio + 1, siguiente ?? inicio + 1));
        const ini = Math.max(inicio, desde);
        const fn = Math.max(termina, desde + 0.5);
        hasta = Math.max(hasta, Math.ceil(fn));
        let carril = finCarriles.findIndex((f) => f <= ini + 0.01);
        if (carril === -1) carril = finCarriles.push(0) - 1;
        finCarriles[carril] = fn;
        return { a, ini, fin: fn, carril, antes: inicio < desde };
      });
      return { lugarId, barrio: barrioDe(actividades[0]), bloques, carriles: finCarriles.length };
    });
    return { desde, hasta, filas };
  }

  function bloqueGrilla(b, estilo) {
    const real = funcionDe(b.a);
    return el("button", {
      type: "button", class: `eg-act cat-${b.a.evento.categoria}${enRecorrido(b.a) ? " en-plan" : ""}${esLarga(real) ? " larga" : ""}`,
      style: estilo, "data-esp-ficha": b.a.id, title: `${hhmm(real[0])} · ${b.a.evento.titulo}`,
    }, el("span", { class: "eg-act-hora" }, b.antes ? `desde ${hhmm(real[0])}` : hhmm(real[0])), el("span", { class: "eg-act-titulo" }, b.a.evento.titulo));
  }
  const etiquetaHora = (h) => `${String(h % 24).padStart(2, "0")}:00`;

  function vistaGrilla(jornada, lista, contenedor) {
    const { desde, hasta, filas } = armarGrilla(lista);
    const ANCHO_LUGAR = 230;
    const pxHora = Math.max(130, Math.floor(((contenedor.clientWidth || 1100) - ANCHO_LUGAR - 8) / (hasta - desde)));
    const x = (h) => (h - desde) * pxHora;
    const ALTO = 54;
    const cabeza = el("div", { class: "eg-fila eg-cabeza" },
      el("div", { class: "eg-lugar" }, mayuscula(singular(jornada.lugares))),
      el("div", { class: "eg-pista" }, ...Array.from({ length: hasta - desde }, (_, i) =>
        el("span", { class: "eg-hora", style: `left:${x(desde + i)}px` }, etiquetaHora(desde + i)))));
    const cuerpo = [];
    let barrioAnterior = null;
    for (const fila of filas) {
      if (fila.barrio !== barrioAnterior) {
        cuerpo.push(el("div", { class: "eg-barrio" }, el("span", {}, fila.barrio)));
        barrioAnterior = fila.barrio;
      }
      const lugar = datos.lugares[fila.lugarId] || {};
      cuerpo.push(el("div", { class: "eg-fila", id: `esp-lugar-${fila.lugarId}` },
        el("div", { class: "eg-lugar" }, el("strong", {}, lugar.nombre || ""),
          // En una caja: la columna del lugar apila sus partes, y el " · " va en el mismo renglón.
          el("span", { class: "eg-enlaces" }, el("a", { href: comoLlegar(lugar), target: "_blank", rel: "noopener" }, "Cómo llegar ↗"),
            ...instagramDe(lugar))),
        el("div", { class: "eg-pista", style: `height:${fila.carriles * ALTO + 8}px` }, ...fila.bloques.map((b) =>
          bloqueGrilla(b, `left:${x(b.ini) + 2}px;width:${Math.max(40, x(b.fin) - x(b.ini) - 4)}px;top:${b.carril * ALTO + 4}px`)))));
    }
    return el("div", { class: "esp-grilla-envoltura" },
      el("p", { class: "esp-nota" }, "Tocá una actividad para ver de qué se trata y sumarla a tu recorrido."),
      el("div", { class: "esp-grilla", style: `--px-hora:${pxHora}px;--ancho-lugar:${ANCHO_LUGAR}px;width:${ANCHO_LUGAR + x(hasta) + 8}px` }, cabeza, ...cuerpo));
  }

  function vistaGrillaCelu(jornada, lista) {
    const { desde, hasta, filas } = armarGrilla(lista);
    const PX_HORA = 104;
    const CARRIL = 128;
    const y = (h) => (h - desde) * PX_HORA;
    const alto = y(hasta);
    const cabezas = [];
    const columnas = [];
    let barrioAnterior = null;
    for (const fila of filas) {
      const lugar = datos.lugares[fila.lugarId] || {};
      const ancho = fila.carriles * CARRIL;
      const nuevoBarrio = fila.barrio !== barrioAnterior;
      barrioAnterior = fila.barrio;
      cabezas.push(el("div", { class: `egv-cabeza-lugar${nuevoBarrio ? " nuevo-barrio" : ""}`, id: `esp-lugar-${fila.lugarId}`, style: `width:${ancho}px` },
        el("span", { class: "egv-barrio" }, fila.barrio),
        el("strong", {}, lugar.nombre || ""),
        el("a", { href: comoLlegar(lugar), target: "_blank", rel: "noopener" }, "Cómo llegar ↗")));
      columnas.push(el("div", { class: `egv-columna${nuevoBarrio ? " nuevo-barrio" : ""}`, style: `width:${ancho}px;height:${alto}px` },
        ...fila.bloques.map((b) => bloqueGrilla(b,
          `top:${y(b.ini) + 2}px;height:${Math.max(36, y(b.fin) - y(b.ini) - 4)}px;left:${b.carril * CARRIL + 3}px;width:${CARRIL - 6}px`))));
    }
    return el("div", { class: "esp-grilla-envoltura celu" },
      el("p", { class: "esp-nota" }, "Deslizá de costado para ver más ", jornada.lugares, ". Tocá una actividad para verla y sumarla a tu recorrido."),
      el("div", { class: "egv", style: `--px-hora:${PX_HORA}px` },
        el("div", { class: "egv-tabla" },
          el("div", { class: "egv-cabeza" }, el("div", { class: "egv-esquina" }), ...cabezas),
          el("div", { class: "egv-cuerpo" },
            el("div", { class: "egv-horas", style: `height:${alto}px` }, ...Array.from({ length: hasta - desde }, (_, i) =>
              el("span", { style: `top:${y(desde + i)}px` }, etiquetaHora(desde + i)))),
            ...columnas))));
  }

  // La ficha de una actividad de la grilla: aparece al lado del bloque, con todo lo de la fila de la lista.
  function abrirFicha(jornada, bloque) {
    cerrarFicha();
    const a = jornada.actividades.find((x) => x.id === bloque.dataset.espFicha);
    if (!a) return;
    const envoltura = bloque.closest(".esp-grilla-envoltura");
    const ficha = el("div", { class: "eg-ficha", role: "dialog", "aria-label": a.evento.titulo },
      el("button", { type: "button", class: "eg-cerrar", "aria-label": "Cerrar", "data-esp-cerrar-ficha": "" }, "×"),
      el("ol", { class: "esp-actividades" }, filaActividad(a, { conLugar: true })));
    envoltura.appendChild(ficha);
    if (!ANCHA.matches) { // en el celular, una hoja abajo de la pantalla
      ficha.classList.add("hoja");
      ficha.querySelector(".agregar-plan")?.focus({ preventScroll: true });
      return;
    }
    const caja = bloque.getBoundingClientRect();
    const base = envoltura.getBoundingClientRect();
    const izquierda = Math.min(caja.left - base.left, base.width - ficha.offsetWidth - 8);
    ficha.style.left = `${Math.max(0, izquierda)}px`;
    ficha.style.top = `${caja.bottom - base.top + 6}px`;
    ficha.querySelector(".agregar-plan")?.focus({ preventScroll: true });
  }
  function cerrarFicha() {
    document.querySelector(".eg-ficha")?.remove();
  }

  // Por hora: un bloque por hora, cada uno con su color, que se puede plegar (arranca desplegado).
  function vistaPorHora(jornada, lista) {
    const v = vistaDe(jornada.id);
    const largas = lista.filter((a) => esLarga(funcionDe(a))).sort(ordenNoche);
    const porHora = new Map();
    for (const a of lista.filter((x) => !esLarga(funcionDe(x))).sort(ordenNoche)) {
      const hora = Math.floor(horaNoche(funcionDe(a)[0]));
      if (!porHora.has(hora)) porHora.set(hora, []);
      porHora.get(hora).push(a);
    }
    const bloques = [...porHora].map(([hora, actividades]) => [String(hora), `${String(hora % 24).padStart(2, "0")}:00`, actividades]);
    if (largas.length) bloques.push(["larga", jornada.deDia ? "Durante todo el día" : "Durante toda la noche", largas]);
    return el("div", { class: "esp-por-hora" }, ...bloques.map(([clave, titulo, actividades], i) => {
      const bloque = el("details", { class: `esp-bloque acento-${clave === "larga" ? "larga" : ACENTOS[i % ACENTOS.length]}`, "data-esp-bloque": clave },
        el("summary", {}, el("span", { class: "esp-bloque-hora" }, titulo), el("small", {}, cuantas(actividades.length))),
        el("ol", { class: "esp-actividades" }, ...actividades.map((a) => filaActividad(a, { conLugar: true, comoLlegarAca: jornada.vista === "tipo", alMapa: jornada.mapaPrograma }))));
      bloque.open = !v.plegadas.has(clave);
      return bloque;
    }));
  }

  // El programa en un mapa (`mapa_programa`, Sábados en Ciudad Vieja): un punto por lugar con cuántas actividades
  // tiene. Se toca uno (o su nombre en la lista de abajo, que es lo mismo para quien no usa el mapa) y aparece su
  // tarjeta con lo que hay ahí. El día del especial, los puntos dicen si ahí está pasando algo ahora o si ya terminó
  // (es un dato, no una sugerencia). "Dónde estoy" pide la ubicación solo si se toca, y no sale del celular.
  const mapasPrograma = new Map();
  // Sin hora de fin, se cuenta una hora.
  const finDe = ([inicio, , fin]) => (fin ? new Date(fin) : new Date(new Date(inicio).getTime() + 3600e3));
  function estadoAhora(actividades) {
    const ahora = new Date();
    const enCurso = actividades.some((a) => new Date(funcionDe(a)[0]) <= ahora && ahora < finDe(funcionDe(a)));
    if (enCurso) return "ahora";
    return actividades.every((a) => finDe(funcionDe(a)) <= ahora) ? "termino" : "";
  }
  // Cada punto lleva el color del tipo de lo que pasa ahí (los mismos que la grilla: música cobalto, exposiciones
  // mostaza, infantil coral…); un lugar con dos tipos sale partido en dos. Abajo del mapa, la leyenda.
  const COLOR_TIPO = {
    musica: "cobalto", festival: "cobalto", exposicion: "mostaza", charla: "mostaza", infantil: "coral", taller: "coral",
    tour: "verde", feria: "rosa", teatro: "violeta", danza: "violeta", humor: "violeta", cine: "violeta",
  };
  const ORDEN_COLORES = ["cobalto", "mostaza", "coral", "verde", "rosa", "violeta", "otro"];
  const colorDeTipo = (tipo) => COLOR_TIPO[tipo] || "otro";
  // Los colores de un lugar, del tipo con más actividades al de menos (sin repetir).
  function coloresDe(actividades) {
    const cuenta = new Map();
    for (const a of actividades) cuenta.set(colorDeTipo(a.evento.categoria), (cuenta.get(colorDeTipo(a.evento.categoria)) || 0) + 1);
    return [...cuenta].sort((x, y) => y[1] - x[1] || ORDEN_COLORES.indexOf(x[0]) - ORDEN_COLORES.indexOf(y[0])).map(([c]) => c);
  }
  function tarjetaLugarMapa(lugarId, actividades) {
    const lugar = datos.lugares[lugarId] || {};
    return el("article", { class: "esp-lugar esp-lugar-mapa", id: `esp-mapa-lugar-${lugarId}` },
      el("header", {},
        el("h5", {}, lugar.nombre || ""),
        el("p", { class: "esp-dir" }, lugar.direccion && lugar.direccion !== lugar.nombre ? `${lugar.direccion} · ` : "",
          el("a", { href: comoLlegar(lugar), target: "_blank", rel: "noopener" }, "Cómo llegar ↗"), ...instagramDe(lugar))),
      el("ol", { class: "esp-actividades" }, ...actividades.map((a) => filaActividad(a, { conLugar: false }))));
  }
  async function vistaMapaPrograma(jornada, lista, resultados) {
    const v = vistaDe(jornada.id);
    const porLugar = new Map(agruparPorLugar(lista).filter(([id]) => datos.lugares[id]?.lat != null));
    if (v.lugarMapa && !porLugar.has(v.lugarMapa)) v.lugarMapa = null;
    const nombre = (id) => datos.lugares[id]?.nombre || "";
    const ids = [...porLugar.keys()].sort((x, y) => nombre(x).localeCompare(nombre(y), "es"));
    const esElDia = lista.some((a) => funcionDe(a)[0].slice(0, 10) === new Date().toLocaleDateString("sv", { timeZone: "America/Montevideo" }));
    const estados = new Map(ids.map((id) => [id, esElDia ? estadoAhora(porLugar.get(id)) : ""]));

    let m = mapasPrograma.get(jornada.id);
    if (!m) {
      m = { nodo: el("div", { class: "mapa esp-mapa esp-mapa-programa" }), marcadores: new Map() };
      mapasPrograma.set(jornada.id, m);
    }
    const panel = el("div", { class: "esp-mapa-panel", "aria-live": "polite" });
    const hay = new Set(estados.values());
    // En una temporada todo es teatro y danza: los puntos van de un solo color, sin leyenda de tipos.
    const colores = new Map(ids.map((id) => [id, esTemporada(jornada) ? ["cobalto"] : coloresDe(porLugar.get(id))]));
    // La leyenda también sirve para resaltar: se toca un tipo (o "En tu recorrido") y el resto del mapa se apaga.
    // Otro toque, o tocar el mismo, lo saca.
    const botonLeyenda = (clave, ...hijos) => el("button", { type: "button", class: "esp-mapa-leyenda-item",
      "data-resaltar": clave, "aria-pressed": String(v.resaltar === clave), title: "Resaltar en el mapa" }, ...hijos);
    const leyendaRecorrido = botonLeyenda("recorrido",
      el("span", { class: "estrella-leyenda", "aria-hidden": "true" }, "★"), esTemporada(jornada) ? "En tu plan" : "En tu recorrido");
    leyendaRecorrido.hidden = true;
    // La leyenda: un color por tipo de los que hay, con el nombre que tiene en "Por tipo" ("Exposiciones y charlas").
    const nombreTipo = (tipo) => jornada.nombresTipo?.[tipo] || datos.categorias[tipo] || tipo;
    const tiposPorColor = new Map();
    for (const a of esTemporada(jornada) ? [] : lista) {
      if (!porLugar.has(a.evento.lugar)) continue;
      const color = colorDeTipo(a.evento.categoria);
      if (!tiposPorColor.has(color)) tiposPorColor.set(color, new Set());
      tiposPorColor.get(color).add(color === "otro" ? "Otros" : nombreTipo(a.evento.categoria));
    }
    const leyenda = el("div", { class: "esp-mapa-leyenda" },
      ...ORDEN_COLORES.filter((c) => tiposPorColor.has(c)).map((c) => botonLeyenda(c,
        el("span", { class: `punto-leyenda color-${c}` }), [...tiposPorColor.get(c)].join(" · "))),
      leyendaRecorrido,
      ...(hay.has("ahora") ? [el("span", { class: "esp-mapa-leyenda-item" }, el("span", { class: "punto-leyenda ahora" }), "Pasa algo ahora")] : []),
      ...(hay.has("termino") ? [el("span", { class: "esp-mapa-leyenda-item" }, el("span", { class: "punto-leyenda termino" }), "Ya terminó")] : []));
    const botonUbicacion = "geolocation" in navigator && !esTemporada(jornada)
      ? el("button", { type: "button", class: "boton-recorrido secundario esp-donde-estoy" }, "📍 Dónde estoy") : null;
    const listaLugares = el("ul", { class: "esp-mapa-lista" }, ...ids.map((id) => el("li", {},
      el("button", { type: "button", class: `esp-mapa-lugar ${estados.get(id)}`.trim(), "data-mapa-lugar": id,
        "aria-pressed": String(v.lugarMapa === id) },
        el("span", { class: "esp-mapa-cuantas", "aria-hidden": "true" }, ...colores.get(id).map((c) => el("i", { class: `color-${c}` }))), nombre(id),
        porLugar.get(id).length > 1 ? el("small", {}, ` · ${porLugar.get(id).length} ${palabraActividades(jornada, 2)}`) : null,
        estados.get(id) === "ahora" ? el("small", {}, " · ahora") : null))));
    resultados.replaceChildren(el("div", { class: "esp-mapa-arriba" }, el("p", { class: "esp-mapa-sub" }, "Tocá un punto para ver qué hay ahí."), botonUbicacion),
      m.nodo, leyenda, panel, el("h4", { class: "esp-mapa-titulo-lista" }, `Los ${cuantosLugares(ids.length, jornada.lugares)}`), listaLugares);

    function elegir(id, { mover = false } = {}) {
      v.lugarMapa = id;
      for (const [otro, marcador] of m.marcadores) marcador.getElement()?.classList.toggle("elegido", otro === id);
      for (const b of listaLugares.querySelectorAll("[data-mapa-lugar]")) b.setAttribute("aria-pressed", String(b.dataset.mapaLugar === id));
      panel.replaceChildren(...(id ? [tarjetaLugarMapa(id, porLugar.get(id)),
        el("button", { type: "button", class: "esp-enlace esp-mapa-cerrar" }, "Cerrar")] : []));
      if (id && mover) {
        const lugar = datos.lugares[id];
        m.mapa?.panTo([lugar.lat, lugar.lon]);
        m.nodo.scrollIntoView({ behavior: suave(), block: "start" });
      } else if (id) {
        panel.scrollIntoView({ behavior: suave(), block: "nearest" });
      }
      if (id) contarUso("mapa-lugar", jornada);
    }
    listaLugares.addEventListener("click", (e) => {
      const b = e.target.closest("[data-mapa-lugar]");
      if (b) elegir(b.dataset.mapaLugar, { mover: true });
    });
    panel.addEventListener("click", (e) => { if (e.target.closest(".esp-mapa-cerrar")) elegir(null); });
    botonUbicacion?.addEventListener("click", () => {
      botonUbicacion.textContent = "📍 Buscando…";
      navigator.geolocation.getCurrentPosition((pos) => {
        botonUbicacion.textContent = "📍 Dónde estoy";
        const punto = [pos.coords.latitude, pos.coords.longitude];
        if (m.yo) m.yo.setLatLng(punto);
        else m.yo = L.circleMarker(punto, { radius: 9, color: "#fff", weight: 3, fillColor: "#2F7BF6", fillOpacity: 1, className: "yo-mapa" })
          .bindTooltip("Estás acá", { direction: "top", offset: [0, -8] }).addTo(m.mapa);
        m.mapa.panTo(punto);
        contarUso("mapa-donde-estoy", jornada);
      }, () => { botonUbicacion.textContent = "📍 No se pudo saber dónde estás"; }, { enableHighAccuracy: true, timeout: 10000, maximumAge: 30000 });
    });

    await cargarLeaflet();
    if (!m.mapa) {
      m.mapa = L.map(m.nodo, { wheelPxPerZoomLevel: 90, dragging: !TACTIL }).setView([-34.907, -56.205], 16);
      if (TACTIL) activarDosDedos(m.nodo);
      else activarZoomConRueda(m.nodo);
      L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 19, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
      }).addTo(m.mapa);
      m.capa = L.layerGroup().addTo(m.mapa);
      m.primera = true;
    }
    m.mapa.invalidateSize();
    m.capa.clearLayers();
    m.marcadores.clear();
    for (const id of ids) {
      const lugar = datos.lugares[id];
      const cantidad = porLugar.get(id).length;
      // El tamaño del punto dice cuántas actividades hay ahí: más grande, más cosas (con tope, para no tapar el mapa).
      // Lo fija Leaflet en el ícono (por JS, que la CSP deja) y el círculo lo llena.
      const lado = Math.min(22 + 8 * (cantidad - 1), 46);
      const rotulo = cantidad > 1 ? `${lugar.nombre} · ${cantidad} ${palabraActividades(jornada, 2)}` : lugar.nombre;
      const marcador = L.marker([lugar.lat, lugar.lon], {
        icon: L.divIcon({ className: `punto-programa ${estados.get(id)}`.trim(), html: `<span>${colores.get(id).map((c) => `<i class="color-${c}"></i>`).join("")}</span><b class="estrella" aria-hidden="true">★</b>`, iconSize: [lado, lado], iconAnchor: [lado / 2, lado / 2] }),
        title: rotulo, alt: rotulo, keyboard: true,
      }).bindTooltip(rotulo, { direction: "top", offset: [0, -lado / 2] }).addTo(m.capa);
      marcador.on("click", () => elegir(id));
      m.marcadores.set(id, marcador);
    }
    // Encuadrar todos los puntos la primera vez, cuando el mapa ya tiene tamaño (si la pestaña todavía no se veía,
    // mide 0 y el encuadre sale corrido): se espera a que lo tenga.
    const encuadrar = () => {
      if (!m.primera || !ids.length || !m.nodo.clientHeight) return false;
      m.mapa.invalidateSize();
      m.mapa.fitBounds(ids.map((id) => [datos.lugares[id].lat, datos.lugares[id].lon]), { padding: [24, 24], maxZoom: 17 });
      m.primera = false;
      return true;
    };
    if (!encuadrar() && m.primera && "ResizeObserver" in window && !m.observador) {
      m.observador = new ResizeObserver(() => { if (encuadrar()) { m.observador.disconnect(); m.observador = null; } });
      m.observador.observe(m.nodo);
    }
    if (m.yo) m.yo.addTo(m.mapa);
    // Lo que está en Mi recorrido se marca con una estrella, en el mapa y en la lista (se actualiza al sumar o sacar).
    let conRecorrido = new Set();
    const resaltar = () => {
      if (v.resaltar === "recorrido" && !conRecorrido.size) v.resaltar = null;
      if (v.resaltar && v.resaltar !== "recorrido" && !tiposPorColor.has(v.resaltar)) v.resaltar = null;
      const destacado = (id) => !v.resaltar || (v.resaltar === "recorrido" ? conRecorrido.has(id) : colores.get(id).includes(v.resaltar));
      for (const [id, marcador] of m.marcadores) {
        marcador.getElement()?.classList.toggle("apagado", !destacado(id));
        if (destacado(id) && v.resaltar) marcador.setZIndexOffset(500); else marcador.setZIndexOffset(0);
      }
      for (const b of listaLugares.querySelectorAll("[data-mapa-lugar]")) b.classList.toggle("apagado", !destacado(b.dataset.mapaLugar));
      for (const b of leyenda.querySelectorAll("[data-resaltar]")) b.setAttribute("aria-pressed", String(v.resaltar === b.dataset.resaltar));
      leyenda.classList.toggle("resaltando", Boolean(v.resaltar));
    };
    leyenda.addEventListener("click", (e) => {
      const b = e.target.closest("[data-resaltar]");
      if (!b) return;
      v.resaltar = v.resaltar === b.dataset.resaltar ? null : b.dataset.resaltar;
      resaltar();
      if (v.resaltar) contarUso("mapa-resaltar", jornada);
    });
    m.marcarRecorrido = () => {
      conRecorrido = new Set(ids.filter((id) => porLugar.get(id).some(enRecorrido)));
      for (const [id, marcador] of m.marcadores) marcador.getElement()?.classList.toggle("en-recorrido", conRecorrido.has(id));
      for (const b of listaLugares.querySelectorAll("[data-mapa-lugar]")) b.classList.toggle("en-recorrido", conRecorrido.has(b.dataset.mapaLugar));
      leyendaRecorrido.hidden = !conRecorrido.size;
      resaltar();
    };
    m.marcarRecorrido();
    // Desde "Ver en el mapa" (Por tipo, Por hora): el mapa centrado en ese lugar, con su tarjeta abierta.
    elegir(v.lugarMapa || null, { mover: Boolean(v.moverAlLugar) });
    v.moverAlLugar = false;
  }

  // El mapa de Mi recorrido: uno por especial, que se arma una vez y se vuelve a usar (Leaflet no se lleva bien con
  // rearmarlo). Las paradas numeradas, unidas por el camino a pie en el orden de la noche.
  const mapasJornada = new Map();
  async function dibujarMapaRecorrido(jornada, lista, contenedor) {
    let m = mapasJornada.get(jornada.id);
    if (!m) {
      m = { nodo: el("div", { class: "esp-mapa esp-mapa-recorrido" }) };
      mapasJornada.set(jornada.id, m);
    }
    contenedor.appendChild(m.nodo);
    await cargarLeaflet();
    if (!m.mapa) {
      m.mapa = L.map(m.nodo, { wheelPxPerZoomLevel: 90, dragging: !TACTIL }).setView([-34.905, -56.17], 13);
      if (TACTIL) activarDosDedos(m.nodo);
      else activarZoomConRueda(m.nodo);
      L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 19, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
      }).addTo(m.mapa);
      m.capa = L.layerGroup().addTo(m.mapa);
    }
    m.mapa.invalidateSize();
    m.capa.clearLayers();
    const puntos = [];
    // Las paradas numeradas, unidas en el orden de la noche.
    lista.forEach((a, i) => {
      const lugar = lugarDe(a);
      if (lugar.lat == null) return;
      L.marker([lugar.lat, lugar.lon], {
        icon: L.divIcon({ className: "parada-mapa", html: `<span>${i + 1}</span>`, iconSize: [30, 30], iconAnchor: [15, 15] }),
      }).bindTooltip(`${i + 1}. ${hhmm(funcionDe(a)[0])} · ${lugar.nombre}`, { direction: "top", offset: [0, -14] }).addTo(m.capa);
      puntos.push([lugar.lat, lugar.lon]);
    });
    if (puntos.length > 1) {
      // Mientras llega el camino de verdad (o si no llega), una línea punteada que marca el orden.
      const provisoria = L.polyline(puntos, { color: "#F06C4F", weight: 4, dashArray: "8 8" }).addTo(m.capa);
      const capa = m.capa;
      caminoAPie(puntos).then((camino) => {
        if (!camino || !capa.hasLayer(provisoria)) return; // sin camino, o ya se redibujó con otras paradas
        capa.removeLayer(provisoria);
        L.polyline(camino, { color: "#18264A", weight: 7, opacity: 0.35 }).addTo(capa);
        L.polyline(camino, { color: "#F06C4F", weight: 4 }).addTo(capa);
      });
    }
    if (puntos.length) m.mapa.fitBounds(puntos, { padding: [30, 30], maxZoom: 15 });
    return puntos.length;
  }

  // --- Mi recorrido: lo elegido, en orden, con cómo ir de un lugar al otro --------------------------
  // El camino a pie por la calle entre las paradas, para dibujarlo en el mapa: un pedido al ruteo de OpenStreetMap
  // (FOSSGIS) con las ubicaciones de los lugares, solo al mirar el recorrido. Se guarda, para no repetirlo.
  const RUTEO = "https://routing.openstreetmap.de/routed-foot/route/v1/foot/";
  const caminosPedidos = new Map();
  function caminoAPie(puntos) {
    const sinRepetir = puntos.filter((p, i) => i === 0 || p[0] !== puntos[i - 1][0] || p[1] !== puntos[i - 1][1]);
    if (sinRepetir.length < 2) return Promise.resolve(null);
    const clave = sinRepetir.map(([lat, lon]) => `${lon.toFixed(5)},${lat.toFixed(5)}`).join(";");
    if (!caminosPedidos.has(clave)) {
      caminosPedidos.set(clave, fetch(`${RUTEO}${clave}?overview=full&geometries=geojson`)
        .then((r) => (r.ok ? r.json() : null))
        .then((d) => (d?.code === "Ok" ? d.routes[0].geometry.coordinates.map(([lon, lat]) => [lat, lon]) : null))
        .catch(() => null));
    }
    return caminosPedidos.get(clave);
  }
  const distanciaKm = (a, b) => {
    const rad = Math.PI / 180;
    const dLat = (b.lat - a.lat) * rad;
    const dLon = (b.lon - a.lon) * rad;
    const h = Math.sin(dLat / 2) ** 2 + Math.cos(a.lat * rad) * Math.cos(b.lat * rad) * Math.sin(dLon / 2) ** 2;
    return 2 * 6371 * Math.asin(Math.sqrt(h));
  };
  // Las calles no van en línea recta: se estima un 30 % más, a 5 km por hora caminando.
  const minutosCaminando = (km) => Math.round(km * 1.3 * 12);

  // El camino a pie entre dos lugares, en Google Maps: en el celular abre la app de Google Maps si está instalada
  // (si no, la web). Se abre aparte, solo si la persona lo toca.
  const enlaceCamino = (desde, hasta, modo = "walking") => `https://www.google.com/maps/dir/?api=1&origin=${desde.lat},${desde.lon}`
    + `&destination=${hasta.lat},${hasta.lon}&travelmode=${modo}`;
  // Más que esto caminando (Museos en la Noche: del Prado a Ciudad Vieja), se sugiere ómnibus o auto.
  const MAX_CAMINANDO = 25;
  // Lo que se tarda en ómnibus o auto, a grandes rasgos: esperar o encontrar dónde dejarlo, y unos 4 km cada 10 minutos.
  const minutosEnVehiculo = (metros) => Math.round(10 + metros / 400);
  const textoDistancia = (metros) => (metros < 1000 ? `${Math.round(metros / 10) * 10} m` : `${(metros / 1000).toFixed(1).replace(".", ",")} km`);

  function tramo(jornada, anterior, siguiente) {
    const desde = lugarDe(anterior);
    const hasta = lugarDe(siguiente);
    const [iniA, , finA] = funcionDe(anterior);
    const [iniB] = funcionDe(siguiente);
    // Cuándo termina la anterior: su hora de fin o, si no la dice, unos 45 minutos después de empezar.
    const terminaA = finA ? horaNoche(finA) : horaNoche(iniA) + 0.75;
    const libres = Math.round((horaNoche(iniB) - terminaA) * 60); // minutos entre una y otra
    // Lo que dura toda la noche (una feria, un DJ) no "se pisa" con nada: se pasa cuando se quiere.
    const avisar = !esLarga(funcionDe(anterior));
    const avisos = [];
    let viaje = 0; // minutos de un lugar al otro
    if (anterior.evento.lugar === siguiente.evento.lugar) {
      avisos.push(el("span", {}, "Mismo lugar"));
    } else if (desde.lat != null && hasta.lat != null) {
      // Lo calculado por la calle (al generar el sitio); si no está, una estimación en línea recta.
      const real = jornada.caminatas?.[[anterior.evento.lugar, siguiente.evento.lugar].sort().join("|")];
      const metros = real ? real[0] : distanciaKm(desde, hasta) * 1300;
      const minutos = real ? real[1] : minutosCaminando(distanciaKm(desde, hasta));
      const lejos = minutos > MAX_CAMINANDO;
      viaje = lejos ? minutosEnVehiculo(metros) : minutos;
      if (lejos) {
        avisos.push(el("span", { class: "esp-tramo-dato esp-tramo-lejos" }, `🚌 ${textoDistancia(metros)}`),
          el("a", { href: enlaceCamino(desde, hasta, "transit"), target: "_blank", rel: "noopener" }, "Ver cómo ir ↗"));
      } else {
        avisos.push(el("span", { class: "esp-tramo-dato" }, `🚶 ${real ? "" : "unos "}${minutos} min · ${textoDistancia(metros)}`),
          el("a", { href: enlaceCamino(desde, hasta), target: "_blank", rel: "noopener" }, "Ver el camino ↗"));
      }
      if (avisar && libres >= 0 && libres < viaje) {
        avisos.push(el("strong", { class: "esp-alerta" }, finA ? "Vas a llegar justo" : "Puede que llegues justo"));
      }
    }
    // Un museo que cierra antes de que llegues (lo de toda la noche, como "abierto de 19 a 23").
    const [, , finB] = funcionDe(siguiente);
    if (avisar && finB && esLarga(funcionDe(siguiente)) && terminaA * 60 + viaje > horaNoche(finB) * 60) {
      avisos.push(el("strong", { class: "esp-alerta" }, `Cierra a las ${hhmm(finB)}: puede que no llegues`));
    }
    if (avisar && libres < 0) {
      avisos.push(el("strong", { class: "esp-alerta" }, finA || horaNoche(iniB) <= horaNoche(iniA)
        ? "Se superpone con la anterior"
        : `Puede superponerse con la anterior (empieza ${hhmm(iniA)})`));
    }
    return el("li", { class: "esp-tramo", "aria-hidden": "false" }, el("span", { class: "esp-tramo-linea", "aria-hidden": "true" }), ...avisos);
  }

  // El enlace a un recorrido: lleva las actividades en la dirección (#recorrido=id,id…). Quien lo abre (vos en
  // otro celular, o alguien a quien se lo mandaste) lo ve armado y le queda guardado.
  // En una temporada, cada función va con su día y hora (ev_….20270107T2030): la misma obra tiene varias.
  const claveEnlace = (a) => (esTemporada(jornadaDe.get(a.id)) ? `${a.id}.${funcionDe(a)[0].slice(0, 16).replace(/[-:]/g, "")}` : a.id);
  const enlaceRecorrido = (lista) => `${URL_SITIO.split("#")[0]}#recorrido=${lista.map(claveEnlace).join(",")}`;

  function textoRecorrido(jornada, lista) {
    if (esTemporada(jornada)) {
      return [
        `Mi plan para ${jornada.nombre}:`,
        ...lista.map((a) => {
          const lugar = lugarDe(a);
          const entradas = jornada.entradas?.[a.evento.lugar];
          return `${textoFuncion([funcionDe(a)[0], false])} · ${a.evento.titulo} — ${lugar.nombre}${lugar.direccion ? ` (${lugar.direccion})` : ""}`
            + (entradas ? `\n   Entradas: ${entradas}` : "");
        }),
        "",
        `Abrilo en la cartelera: ${enlaceRecorrido(lista)}`,
      ].join("\n");
    }
    return [
      `Mi recorrido por ${jornada.nombre}:`,
      ...lista.map((a) => {
        const lugar = lugarDe(a);
        return `${hhmm(funcionDe(a)[0])} · ${a.evento.titulo} — ${lugar.nombre}${lugar.direccion ? ` (${lugar.direccion})` : ""}`;
      }),
      "",
      `Abrilo con el mapa y cómo llegar: ${enlaceRecorrido(lista)}`,
    ].join("\n");
  }

  // El atajo para difundir (lagestoriacultural.uy/librerias lleva a /#librerias): abre la pestaña del especial.
  function abrirEspecialPorEnlace() {
    const atajo = location.hash.slice(1);
    if (atajo && datos.ferias?.enlace === atajo) {
      history.replaceState(null, "", location.pathname + location.search);
      estado.seccion = "ferias";
      contarUso("ferias-abierto-por-atajo");
      return;
    }
    const jornada = atajo && (datos.especiales || []).find((j) => j.enlace === atajo);
    if (!jornada) return;
    history.replaceState(null, "", location.pathname + location.search);
    if (jornadas.some((j) => j.id === jornada.id)) {
      estado.seccion = "especiales";
      contarUso("abierto-por-atajo", jornada);
    }
  }

  function cargarRecorridoCompartido() {
    const encontrado = location.hash.match(/^#recorrido=([\w,.-]+)$/);
    if (!encontrado) return;
    history.replaceState(null, "", location.pathname + location.search); // que no se vuelva a cargar al recargar
    for (const jornada of jornadas) {
      const actividades = encontrado[1].split(",").map((clave) => jornada.actividades.find((a) => claveEnlace(a) === clave || a.id === clave)).filter(Boolean);
      if (!actividades.length) continue;
      for (const a of actividades) if (!enRecorrido(a)) alternarPlan(a.id, funcionDe(a)[0]);
      vistaDe(jornada.id).modo = "mio";
      estado.seccion = "especiales";
      contarUso("recorrido-abierto-por-enlace", jornada);
      return;
    }
  }

  // "Guardar en PDF": una hoja con el recorrido para imprimir o guardar (el navegador ofrece "Guardar como PDF").
  function imprimirRecorrido(jornada, lista) {
    const fecha = document.querySelector(`#especial-${CSS.escape(jornada.id)} .especial-fecha`)?.textContent.trim() || "";
    const filas = [];
    lista.forEach((a, i) => {
      if (i > 0) {
        const tramoTexto = [...tramo(jornada, lista[i - 1], a).children].map((c) => c.textContent.trim())
          .filter((t) => t && !t.startsWith("Ver el camino")).join(" · ");
        filas.push(el("li", { class: "imp-tramo" }, tramoTexto));
      }
      const lugar = lugarDe(a);
      const [inicio, , fin] = funcionDe(a);
      filas.push(el("li", { class: "imp-parada" },
        el("span", { class: "imp-numero-parada" }, String(i + 1)),
        el("div", {},
          el("strong", {}, `${hhmm(inicio)}${fin ? ` a ${hhmm(fin)}` : ""} · ${a.evento.titulo}`),
          el("p", {}, [lugar.nombre, lugar.direccion, lugar.barrio].filter(Boolean).join(" · ")),
          a.desc ? el("p", { class: "imp-desc" }, a.desc) : null)));
    });
    document.getElementById("imprimible").replaceChildren(el("section", { class: "imp-hoja imp-recorrido" },
      el("header", { class: "imp-cabezal" }, el("h1", {}, `Mi recorrido · ${jornada.nombre}`), el("span", {}, "La Gestoría Cultural")),
      el("p", { class: "imp-fecha" }, fecha),
      el("ol", { class: "imp-paradas" }, ...filas),
      el("p", { class: "imp-pie" }, "Para verlo con el mapa y cómo llegar: ", el("strong", {}, enlaceRecorrido(lista)))));
    document.body.classList.add("imprimiendo");
    window.addEventListener("afterprint", () => document.body.classList.remove("imprimiendo"), { once: true });
    window.print();
  }

  async function compartirRecorrido(jornada, lista, como) {
    const texto = textoRecorrido(jornada, lista);
    if (como === "copiar") {
      try {
        await navigator.clipboard.writeText(enlaceRecorrido(lista));
        return "Enlace copiado: guardalo o mandátelo";
      } catch (_) { /* sin portapapeles: va por WhatsApp */ }
    }
    if (navigator.share && como !== "whatsapp") {
      try {
        await navigator.share({ title: `Mi recorrido · ${jornada.nombre}`, text: texto });
        return null;
      } catch (error) {
        if (error.name === "AbortError") return null;
      }
    }
    window.open(`https://wa.me/?text=${encodeURIComponent(texto)}`, "_blank", "noopener");
    return null;
  }

  function vistaRecorrido(jornada, contenedor) {
    const lista = jornada.actividades.filter(enRecorrido).sort(ordenNoche);
    if (!lista.length) {
      contenedor.replaceChildren(el("div", { class: "esp-recorrido-vacio" },
        el("p", { class: "esp-recorrido-titulo" }, "Armá tu recorrido"),
        el("ol", {},
          el("li", {}, "Mirá el programa por ", el("button", { type: "button", class: "esp-enlace", "data-esp-modo": "lugares" }, jornada.vista === "tipo" ? "tipo" : singular(jornada.lugares)),
            " o ", el("button", { type: "button", class: "esp-enlace", "data-esp-modo": "hora" }, "por hora"), "."),
          el("li", {}, "Tocá ", el("b", {}, "＋ Mi recorrido"), " en lo que te tiente."),
          el("li", {}, "Acá lo ves en orden, con cuánto se tarda caminando de un lugar al otro y si algo se superpone. Lo podés compartir o mandar al calendario."))));
      return;
    }
    const paradas = [];
    lista.forEach((a, i) => {
      if (i > 0) paradas.push(tramo(jornada, lista[i - 1], a));
      const lugar = lugarDe(a);
      const [inicio, , fin] = funcionDe(a);
      paradas.push(el("li", { class: `esp-parada cat-${a.evento.categoria}` },
        el("span", { class: "esp-parada-numero", "aria-hidden": "true" }, String(i + 1)),
        el("div", { class: "esp-parada-cuerpo" },
          el("p", { class: "esp-parada-hora" }, hhmm(inicio), fin ? ` a ${hhmm(fin)}` : ""),
          el("p", { class: "esp-titulo" }, a.evento.titulo),
          el("p", { class: "esp-meta" }, el("strong", {}, lugar.nombre || ""), ` · ${lugar.direccion || barrioDe(a)}`),
          el("p", { class: "esp-dir" }, el("a", { href: comoLlegar(lugar), target: "_blank", rel: "noopener" }, "Cómo llegar ↗"))),
        botonesActividad(a)));
    });
    const mapa = el("div", { class: "esp-recorrido-mapa" });
    // Repartido por toda la ciudad (Museos en la Noche): si el recorrido cruza zonas, un aviso para planear los traslados.
    const zonas = jornada.zonas ? [...new Set(lista.map(barrioDe))] : [];
    contenedor.replaceChildren(el("div", { class: "esp-recorrido" },
      el("div", { class: "esp-recorrido-cabeza" },
        el("p", { class: "esp-recorrido-titulo" }, `Tu recorrido: ${cuantas(lista.length)} en ${cuantosLugares(new Set(lista.map((a) => a.evento.lugar)).size, jornada.lugares)}`),
        el("div", { class: "esp-recorrido-acciones" },
          el("button", { type: "button", class: "boton-recorrido", "data-esp-compartir-recorrido": "" }, "Compartir"),
          el("button", { type: "button", class: "boton-recorrido secundario", "data-seccion": "plan" }, "Al calendario"))),
      zonas.length > 1 ? el("p", { class: "esp-zonas-aviso" }, el("strong", {}, `Tu recorrido pasa por ${zonas.length} zonas`),
        ` (${zonas.join(", ")}): calculá el tiempo para ir de una a otra.`) : null,
      el("div", { class: "esp-recorrido-columnas" },
        el("ol", { class: "esp-paradas" }, ...paradas),
        mapa),
      // Se guarda solo en el navegador, y algunos (Safari, el del iPhone) borran lo guardado si pasan unos días sin
      // entrar: mejor avisar y ofrecer cómo llevárselo.
      el("div", { class: "esp-guardalo", role: "note" },
        el("p", {}, el("strong", {}, "Guardá tu plan antes de salir. "),
          "Tu recorrido queda solo en este navegador: si cambiás de celular, borrás los datos o pasan unos días sin entrar, se puede perder."),
        el("div", { class: "esp-guardalo-botones" },
          el("button", { type: "button", class: "boton-recorrido boton-whatsapp", "data-esp-whatsapp-recorrido": "" }, "Mandátelo por WhatsApp"),
          el("button", { type: "button", class: "boton-recorrido secundario", "data-esp-pdf-recorrido": "" }, "Guardar en PDF"),
          el("button", { type: "button", class: "boton-recorrido secundario", "data-esp-copiar-recorrido": "" }, "Copiar enlace"))),
      el("p", { class: "esp-nota" }, "Los tiempos son caminando por la calle, calculados con ",
        el("a", { href: "https://routing.openstreetmap.de/about.html", target: "_blank", rel: "noopener" }, "OSRM de FOSSGIS"),
        " sobre ", el("a", { href: "https://www.openstreetmap.org/copyright", target: "_blank", rel: "noopener" }, "OpenStreetMap"),
        " (¿algo mal? ", el("a", { href: "https://www.openstreetmap.org/fixthemap", target: "_blank", rel: "noopener" }, "se puede arreglar"),
        ").")));
    dibujarMapaRecorrido(jornada, lista, mapa)
      .then((cuantosPuntos) => { if (!cuantosPuntos) mapa.remove(); })
      .catch(() => mapa.remove());
  }

  function dibujarResultadosJornada(jornada, programa) {
    const v = vistaDe(jornada.id);
    const resumen = programa.querySelector(".esp-resumen");
    const resultados = programa.querySelector(".esp-resultados");
    cerrarFicha();
    if (v.modo === "mio") {
      resumen.replaceChildren();
      if (esTemporada(jornada)) vistaPlanTemporada(jornada, resultados);
      else vistaRecorrido(jornada, resultados);
      return;
    }
    const lista = filtrarJornada(jornada, v);
    if (esTemporada(jornada)) {
      dibujarTemporada(jornada, v, lista, resumen, resultados);
      return;
    }
    const lugares = new Set(lista.map((a) => a.evento.lugar)).size;
    resumen.replaceChildren(...[
      el("span", {}, el("strong", {}, String(lista.length)), ` ${lista.length === 1 ? "actividad" : "actividades"} en `,
        el("strong", {}, String(lugares)), ` ${lugares === 1 ? singular(jornada.lugares) : jornada.lugares}`),
      conFiltros(v) ? el("button", { type: "button", class: "esp-borrar", "data-esp-borrar": "" }, "Borrar filtros") : null,
    ].filter(Boolean));
    if (!lista.length) {
      resultados.replaceChildren(el("div", { class: "esp-vacio" }, el("p", {}, "Nada con estos filtros."),
        el("button", { type: "button", class: "esp-borrar", "data-esp-borrar": "" }, "Borrar filtros")));
      return;
    }
    if (v.modo === "mapa") {
      vistaMapaPrograma(jornada, lista, resultados);
    } else if (v.modo === "hora") {
      resultados.replaceChildren(vistaPorHora(jornada, lista));
    } else if (jornada.vista === "tipo") {
      resultados.replaceChildren(vistaPorTipo(jornada, lista));
    } else if (jornada.grilla === false) {
      // Un especial sin grilla (Sábados en Ciudad Vieja: es de día y casi todo dura horas; Museos en la Noche: mucho
      // dura toda la noche o no tiene hora fija): siempre la lista. Con `mapaZonas`, la lista empieza por el mapa: se
      // toca una zona y aparecen sus lugares.
      if (jornada.mapaZonas) {
        resultados.replaceChildren(mapaDeZonas(jornada, v));
        if (v.barrios.length || v.verTodas || v.tipos.length || v.texto.trim()) resultados.appendChild(vistaPorLugar(jornada, lista));
      } else {
        resultados.replaceChildren(vistaPorLugar(jornada, lista));
      }
    } else if (ANCHA.matches) {
      resultados.replaceChildren();
      resultados.appendChild(vistaGrilla(jornada, lista, resultados));
    } else {
      // En el celular: la lista (con direcciones y descripciones) por defecto; la grilla, cuando se eligió un barrio
      // (con pocas columnas se lee bien). Si la persona elige una a mano, queda esa.
      const formaCelu = v.formaCelu || (v.barrios.length ? "grilla" : "lista");
      const forma = el("div", { class: "esp-forma", role: "group", "aria-label": "Cómo verlo" },
        chip("Lista", formaCelu === "lista", { "data-esp-forma": "lista" }), chip("Grilla", formaCelu === "grilla", { "data-esp-forma": "grilla" }));
      resultados.replaceChildren(forma, formaCelu === "lista" ? vistaPorLugar(jornada, lista) : vistaGrillaCelu(jornada, lista));
    }
  }

  // El mapa de zonas (Museos en la Noche): una mancha de forma irregular por zona, sobre un dibujo de Montevideo con
  // la costa abajo. Tocar una es elegir esa zona (en vez del filtro de zonas) y abajo aparece la lista de sus lugares.
  // No es un mapa exacto: dónde va cada mancha ([x, y, ancho, alto] en %) viene de la config.
  const COLORES_ZONA = ["#E9AD4F", "#F1B49C", "#C9D3EA", "#F2CE8B", "#B9C8E4", "#EBC2A1", "#E5B5A6", "#D9DEE8"];
  const FORMAS_ZONA = [
    "43% 57% 53% 47% / 51% 42% 58% 49%", "58% 42% 38% 62% / 45% 55% 45% 55%", "37% 63% 56% 44% / 60% 38% 62% 40%",
    "52% 48% 64% 36% / 38% 58% 42% 62%", "62% 38% 44% 56% / 55% 47% 53% 45%", "46% 54% 37% 63% / 42% 61% 39% 58%",
  ];
  const GIROS_ZONA = [-3, 2, -1.5, 3, -2.5, 1.5, -1, 2.5];
  function mapaDeZonas(jornada, v) {
    const cuantos = new Map();
    for (const a of filtrarJornada(jornada, { ...v, barrios: [] })) {
      if (!cuantos.has(barrioDe(a))) cuantos.set(barrioDe(a), new Set());
      cuantos.get(barrioDe(a)).add(a.evento.lugar);
    }
    const zonas = (jornada.zonas || Object.keys(jornada.mapaZonas)).filter((zona) => jornada.mapaZonas[zona] && cuantos.get(zona)?.size);
    const elegida = v.barrios.length === 1 ? v.barrios[0] : null;
    const total = zonas.reduce((suma, zona) => suma + cuantos.get(zona).size, 0);
    const plantilla = document.createElement("template");
    plantilla.innerHTML = `<svg class="esp-mapa-zonas-fondo" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
      <path d="M0 66 Q8 64 15 70 Q24 79 30 84 Q40 90 52 85 Q62 80 72 86 Q86 92 100 82 L100 100 L0 100Z" fill="#C8E4E9"/>
      <path d="M0 66 Q8 64 15 70 Q24 79 30 84 Q40 90 52 85 Q62 80 72 86 Q86 92 100 82" fill="none" stroke="#70AAB9" stroke-width="2" stroke-dasharray="6 6" vector-effect="non-scaling-stroke"/>
    </svg>`;
    const mapa = el("div", { class: "esp-mapa-zonas-dibujo" }, plantilla.content.firstChild,
      el("span", { class: "esp-mapa-zonas-rio", "aria-hidden": "true" }, "Río de la Plata"),
      ...zonas.map((zona, i) => {
        const [x, y, w, h] = jornada.mapaZonas[zona];
        const n = cuantos.get(zona).size;
        return el("button", {
          type: "button", class: "esp-zona-mancha", "data-esp-zona": zona, "aria-pressed": String(elegida === zona),
          "aria-label": `${zona}: ${cuantosLugares(n, jornada.lugares)}`,
          style: `left:${x}%;top:${y}%;width:${w}%;height:${h}%;background:${COLORES_ZONA[i % COLORES_ZONA.length]};border-radius:${FORMAS_ZONA[i % FORMAS_ZONA.length]};--giro:${GIROS_ZONA[i % GIROS_ZONA.length]}deg`,
        }, el("strong", {}, zona.replace(/ y alrededores$/, "").replace(/, /g, " · ")), el("span", {}, cuantosLugares(n, jornada.lugares)));
      }));
    const panel = el("div", { class: "esp-mapa-zonas-panel", "aria-live": "polite" },
      el("div", {},
        el("strong", {}, elegida || (v.barrios.length > 1 ? `${v.barrios.length} zonas` : "Elegí una zona")),
        el("p", {}, elegida ? `${cuantosLugares(cuantos.get(elegida)?.size || 0, jornada.lugares)}: los ves abajo.`
          : `${cuantosLugares(total, jornada.lugares)} en ${zonas.length} zonas.`)),
      v.barrios.length || v.verTodas
        ? el("button", { type: "button", class: "boton-recorrido secundario", "data-esp-zona": "" }, v.verTodas && !v.barrios.length ? "Esconder la lista" : "Ver todas las zonas")
        : el("button", { type: "button", class: "boton-recorrido", "data-esp-ver-todas": "" }, "Ver todos en una lista"));
    return el("section", { class: "esp-mapa-zonas", "aria-label": "Elegí una zona" },
      el("h4", {}, "Explorá por zona"),
      el("p", { class: "esp-mapa-zonas-sub" }, "Tocá una zona para ver qué hay en esa parte de la ciudad."),
      mapa, panel);
  }

  // Abajo de la pantalla, mientras se mira el programa: cuánto llevás elegido y un atajo a tu recorrido.
  function barraRecorrido(jornada, programa) {
    let barra = programa.querySelector(".esp-barra-recorrido");
    const elegidas = jornada.actividades.filter(enRecorrido).length;
    const visible = elegidas > 0 && vistaDe(jornada.id).modo !== "mio";
    if (!visible) {
      barra?.remove();
      return;
    }
    if (!barra) {
      barra = el("div", { class: "esp-barra-recorrido" });
      programa.appendChild(barra);
    }
    // Desde la tercera actividad, un atajo para mandárselo por WhatsApp: queda guardado aunque se pierda el navegador.
    // Sin el botón de WhatsApp queda un null: replaceChildren (a diferencia de el) lo escribiría como texto.
    // En el celular no entran el texto y los dos botones: con WhatsApp, la barra dice solo "★ 3" (ver estilos.css).
    barra.classList.toggle("con-whatsapp", elegidas >= 3);
    barra.replaceChildren(...[el("span", {}, "★ ", el("span", { class: "esp-barra-largo" }, esTemporada(jornada) ? "Tu plan: " : "Tu recorrido: "),
      el("strong", {}, String(elegidas), el("span", { class: "esp-barra-largo" }, ` ${palabraActividades(jornada, elegidas)}`))),
      elegidas >= 3 ? el("button", { type: "button", class: "esp-barra-whatsapp", "data-esp-whatsapp-recorrido": "", title: "Mandátelo por WhatsApp para no perderlo" }, "WhatsApp") : null,
      el("button", { type: "button", "data-esp-modo": "mio" }, "Verlo en orden →")].filter(Boolean));
  }

  // --- Temporada: lo que dura semanas (Montevideo de las Artes) -------------------------------------------------
  // No es una noche: son casi 30 días con funciones todos los días, y cada obra gira por varias salas. Se mira por día
  // (una tira con los días; arranca en el primero que queda), por obra (cada una con todas sus funciones) o en el mapa
  // de las salas, y lo elegido queda en "Mi plan", en orden y con cómo se consigue cada entrada.
  const diaDe = (a) => funcionDe(a)[0].slice(0, 10);
  function dibujarTemporada(jornada, v, lista, resumen, resultados) {
    const salas = new Set(lista.map((a) => a.evento.lugar)).size;
    const obras = new Set(lista.map((a) => plano(a.evento.titulo))).size;
    resumen.replaceChildren(...[
      el("span", {}, el("strong", {}, String(lista.length)), ` ${palabraActividades(jornada, lista.length)} de `,
        el("strong", {}, String(obras)), ` ${obras === 1 ? "obra" : "obras"} en `,
        el("strong", {}, String(salas)), ` ${salas === 1 ? singular(jornada.lugares) : jornada.lugares}`),
      conFiltros(v) ? el("button", { type: "button", class: "esp-borrar", "data-esp-borrar": "" }, "Borrar filtros") : null,
    ].filter(Boolean));
    if (!lista.length) {
      resultados.replaceChildren(el("div", { class: "esp-vacio" }, el("p", {}, "Nada con estos filtros."),
        el("button", { type: "button", class: "esp-borrar", "data-esp-borrar": "" }, "Borrar filtros")));
      return;
    }
    if (v.modo === "mapa") vistaMapaPrograma(jornada, lista, resultados);
    else if (v.modo === "obra") resultados.replaceChildren(vistaPorObra(jornada, lista));
    else resultados.replaceChildren(vistaPorDia(jornada, v, lista));
  }

  function vistaPorDia(jornada, v, lista) {
    const dias = [...new Set(lista.map(diaDe))].sort();
    if (v.dia !== "todos" && !dias.includes(v.dia)) v.dia = dias[0];
    const corto = (dia) => {
      const [, mes, numero] = dia.split("-").map(Number);
      return [el("small", {}, DIAS[diaSemana(dia)]), ` ${numero}`, mes !== Number(dias[0].slice(5, 7)) ? el("small", {}, ` ${MESES[mes - 1].slice(0, 3)}`) : null];
    };
    const tira = el("div", { class: "esp-dias", role: "group", "aria-label": "Elegí un día" },
      chip("Todos", v.dia === "todos", { "data-esp-dia": "todos" }),
      ...dias.map((dia) => {
        const boton = chip("", v.dia === dia, { "data-esp-dia": dia, "aria-label": tituloDia(dia) });
        boton.replaceChildren(...corto(dia).filter(Boolean));
        if (dia === hoy) boton.classList.add("es-hoy");
        return boton;
      }));
    const fila = (a) => filaActividad(a, { conDia: false, alMapa: jornada.mapaPrograma });
    const delDia = (dia) => lista.filter((a) => diaDe(a) === dia).sort(ordenNoche);
    const titulo = (dia) => [dia === hoy ? `Hoy, ${tituloDia(dia).toLowerCase()}` : tituloDia(dia),
      el("small", {}, ` · ${delDia(dia).length} ${palabraActividades(jornada, delDia(dia).length)}`)];
    // Con "Todos", cada día se pliega tocando su título (arranca desplegado y se recuerda, como los barrios).
    const bloques = v.dia === "todos"
      ? dias.map((dia) => plegable(v, `dia:${dia}`, "esp-dia",
        el("summary", {}, el("span", { class: "esp-dia-titulo" }, ...titulo(dia))),
        el("ol", { class: "esp-actividades" }, ...delDia(dia).map(fila))))
      : [el("section", { class: "esp-dia" }, el("h4", {}, ...titulo(v.dia)), el("ol", { class: "esp-actividades" }, ...delDia(v.dia).map(fila)))];
    return el("div", { class: "esp-por-dia" }, tira, ...bloques);
  }

  // Un bloque que se pliega tocando su título. Usa la clase esp-barrio para que el clic lo recuerde (ver v.plegadas).
  function plegable(v, clave, clase, resumen, ...contenido) {
    const bloque = el("details", { class: `esp-barrio esp-plegable ${clase}`, "data-esp-bloque": clave }, resumen, ...contenido);
    bloque.open = !v.plegadas.has(clave);
    return bloque;
  }

  // Por obra: una tarjeta por obra, con todas sus funciones (día, hora y sala) en orden. Sin destacar ninguna: van por
  // la fecha de su primera función.
  function vistaPorObra(jornada, lista) {
    const porObra = new Map();
    for (const a of [...lista].sort(ordenNoche)) {
      const clave = plano(a.evento.titulo);
      if (!porObra.has(clave)) porObra.set(clave, []);
      porObra.get(clave).push(a);
    }
    let n = 0;
    return el("div", { class: "esp-por-obra" }, ...[...porObra.values()].map((funciones) => {
      const primera = funciones[0];
      const publico = jornada.publico?.[primera.id];
      const salas = new Set(funciones.map((a) => a.evento.lugar)).size;
      const clave = `obra:${plano(primera.evento.titulo)}`;
      return plegable(vistaDe(jornada.id), clave, `esp-lugar esp-obra acento-${ACENTOS[n++ % ACENTOS.length]}`,
        el("summary", {},
          el("h5", {}, el("a", { href: primera.evento.url, target: "_blank", rel: "noopener", title: "Ver la obra en la página oficial" }, primera.evento.titulo)),
          el("p", { class: "esp-dir" },
            jornada.nombresTipo?.[primera.evento.categoria] || datos.categorias[primera.evento.categoria] || "",
            publico ? el("span", { class: "esp-publico" }, publico) : null,
            ` · ${funciones.length} ${palabraActividades(jornada, funciones.length)}`,
            salas > 1 ? ` en ${salas} ${jornada.lugares}` : "")),
        primera.desc ? descripcionLarga(primera.desc, primera.evento.url) : null,
        el("ol", { class: "esp-actividades" }, ...funciones.map((a) => filaActividad(a, { conTitulo: false, alMapa: jornada.mapaPrograma }))));
    }));
  }

  // Mi plan de la temporada: lo elegido día por día, con la entrada de cada sala; para llevárselo, WhatsApp o el enlace.
  // También está en "Mi plan" de la cartelera, para mandarlo al calendario.
  function vistaPlanTemporada(jornada, contenedor) {
    const lista = jornada.actividades.filter(enRecorrido).sort(ordenNoche);
    if (!lista.length) {
      contenedor.replaceChildren(el("div", { class: "esp-recorrido-vacio" },
        el("p", { class: "esp-recorrido-titulo" }, "Armá tu plan"),
        el("ol", {},
          el("li", {}, "Mirá el programa ", el("button", { type: "button", class: "esp-enlace", "data-esp-modo": "lugares" }, "por día"),
            " o ", el("button", { type: "button", class: "esp-enlace", "data-esp-modo": "obra" }, "por obra"), "."),
          el("li", {}, "Tocá ", el("b", {}, "＋ Mi plan"), " en las funciones que te tienten."),
          el("li", {}, "Acá las ves en orden, con cómo se consigue la entrada en cada sala. Las podés mandar por WhatsApp o pasar al calendario."))));
      return;
    }
    const dias = [...new Set(lista.map(diaDe))];
    const choques = new Set(lista.filter((a, i) => lista.some((b, j) => i !== j && funcionDe(a)[0] === funcionDe(b)[0])).map(diaDe));
    contenedor.replaceChildren(el("div", { class: "esp-recorrido esp-plan-temporada" },
      el("div", { class: "esp-recorrido-cabeza" },
        el("p", { class: "esp-recorrido-titulo" }, `Tu plan: ${lista.length} ${palabraActividades(jornada, lista.length)} en ${dias.length} ${dias.length === 1 ? "día" : "días"}`),
        el("div", { class: "esp-recorrido-acciones" },
          el("button", { type: "button", class: "boton-recorrido", "data-esp-compartir-recorrido": "" }, "Compartir"),
          el("button", { type: "button", class: "boton-recorrido secundario", "data-seccion": "plan" }, "Al calendario"))),
      ...dias.map((dia) => el("section", { class: "esp-dia" },
        el("h4", {}, tituloDia(dia)),
        choques.has(dia) ? el("p", { class: "esp-zonas-aviso" }, "Elegiste dos funciones a la misma hora.") : null,
        el("ol", { class: "esp-actividades" }, ...lista.filter((a) => diaDe(a) === dia).map((a) => filaActividad(a, { conDia: false, alMapa: false }))))),
      el("div", { class: "esp-guardalo", role: "note" },
        el("p", {}, el("strong", {}, "Guardá tu plan. "),
          "Queda solo en este navegador: si cambiás de celular, borrás los datos o pasan unos días sin entrar, se puede perder."),
        el("div", { class: "esp-guardalo-botones" },
          el("button", { type: "button", class: "boton-recorrido boton-whatsapp", "data-esp-whatsapp-recorrido": "" }, "Mandátelo por WhatsApp"),
          el("button", { type: "button", class: "boton-recorrido secundario", "data-esp-copiar-recorrido": "" }, "Copiar enlace")))));
  }

  function dibujarJornada(jornada, programa) {
    const v = vistaDe(jornada.id);
    programa.classList.toggle("temporada", esTemporada(jornada));
    programa.replaceChildren(...[controlesJornada(jornada, v), el("p", { class: "esp-resumen", "aria-live": "polite" }), el("div", { class: "esp-resultados" })].filter(Boolean));
    dibujarResultadosJornada(jornada, programa);
    barraRecorrido(jornada, programa);
  }

  const especialesVistos = new Set(); // para contar una vez por visita que se abrió la pestaña de cada especial
  function dibujarEspeciales() {
    for (const programa of document.querySelectorAll("[data-programa-especial]")) {
      const jornada = jornadas.find((j) => j.id === programa.dataset.programaEspecial);
      if (jornada && !especialesVistos.has(jornada.id)) {
        especialesVistos.add(jornada.id);
        contarUso("pestana-abierta", jornada);
      }
      if (jornada) dibujarJornada(jornada, programa);
      else programa.replaceChildren(el("p", { class: "especial-sin-programa" }, "Ya terminó: sus actividades no están más en la cartelera."));
    }
  }
  ANCHA.addEventListener("change", () => { if (estado.seccion === "especiales") dibujarEspeciales(); });

  // --- Ferias navideñas: cada feria con sus días y horarios, y la grilla de las que tienen programa -----------
  // No es una jornada de una noche: son ferias abiertas todo diciembre. Se elige un día (o todo) y se ve qué ferias
  // están abiertas y quién toca. Cada espectáculo se suma a Mi plan o se comparte como cualquier evento.
  // La pestaña de las ferias: qué día (todas, o uno de la semana que viene), qué hay (libros, comida…), lista o mapa,
  // y "Cerca mío" (con la ubicación del celular: ordena por distancia y dice a cuánto queda cada una).
  const vistaFerias = { dia: "todo", hay: null, modo: "lista", yo: null, buscando: false, sinUbicacion: false, lugarMapa: null, elegir: new Set() };
  const ESS_A_LA_VISTA = 6; // las de Economía Social y Solidaria, sin día elegido: las próximas
  const SHOWS_A_LA_VISTA = 4; // sin día elegido: los próximos; el resto, detrás de "Ver toda la grilla"
  const DIAS_DE_FERIAS = 7; // los chips de días: de hoy a una semana
  const mapaFerias = { mapa: null, capa: null, nodo: null, marcadores: new Map(), yo: null, primera: true };
  // Un color por grupo, en el mapa y en la leyenda.
  const GRUPOS_FERIA = [["feria", "coral", "Ferias navideñas"], ["ess", "mostaza", "Economía Social y Solidaria"], ["otra", "cobalto", "Otras actividades"]];

  function diasDeFerias() {
    return vistaFerias.dia === "todo" ? null : [vistaFerias.dia];
  }

  const distanciaA = (lugarId) => {
    const lugar = datos.lugares[lugarId];
    const [lat, lon] = vistaFerias.yo || [];
    return vistaFerias.yo && lugar?.lat != null ? distanciaKm({ lat, lon }, lugar) : null;
  };
  // En línea recta: "a 800 m", "a 2,3 km" (redondeado de a 100 m, que la ubicación del celular no es exacta).
  const aDistancia = (km) => `a ${textoDistancia(Math.max(100, Math.round(km * 10) * 100))}`;
  const etiquetaDistancia = (lugarId) => {
    const km = distanciaA(lugarId);
    return km == null ? null : el("span", { class: "feria-distancia" }, aDistancia(km));
  };

  function filaDeShow(evento, funcion) {
    const [inicio] = funcion;
    const plan = el("button", { type: "button", class: "agregar-plan" });
    marcarBotonPlan(plan, evento.id, inicio);
    const invitar = el("button", { type: "button", class: "compartir", title: "Invitá a alguien" }, iconoCompartir());
    marcarCompartir(invitar, evento, inicio);
    const desc = datos.ferias?.descripciones?.[evento.id];
    const numero = Number(inicio.slice(8, 10));
    return el("li", { class: `esp-act feria-show cat-${evento.categoria}` },
      el("span", { class: "esp-hora" }, `${DIAS[diaSemana(inicio.slice(0, 10))]} ${numero}`, el("small", {}, hhmm(inicio))),
      el("div", { class: "esp-cuerpo" },
        el("p", { class: "esp-titulo" }, el("a", { href: evento.url, target: "_blank", rel: "noopener" }, evento.titulo)),
        desc ? descripcionLarga(desc, evento.url) : null),
      el("div", { class: "esp-acciones" }, invitar, plan));
  }

  const hastaLas = (fin) => (hhmm(fin) === "00:00" ? "24" : hhmm(fin).replace(":00", ""));

  function tarjetaDeFeria(feria, dias) {
    const enDias = (inicio) => inicio.slice(0, 10) >= hoy && (!dias || dias.includes(inicio.slice(0, 10)));
    const base = porId.get(feria.base);
    const abierta = base ? base.funciones.filter(([i]) => enDias(i)) : [];
    const shows = feria.shows.map((id) => porId.get(id)).filter(Boolean)
      .flatMap((e) => e.funciones.filter(([i]) => enDias(i)).map((f) => [e, f]))
      .sort((a, b) => a[1][0].localeCompare(b[1][0]));
    if (dias && !abierta.length && !shows.length) return null;
    if (!base && !shows.length) return null;
    const lugar = datos.lugares[feria.lugar] || {};
    const enlaces = [el("a", { class: "esp-como-llegar", href: comoLlegar(lugar), target: "_blank", rel: "noopener" }, "Cómo llegar ↗"),
      ...instagramDe({ instagram: feria.instagram || lugar.instagram })];
    const horario = dias && abierta.length
      ? el("p", { class: "feria-abierta" }, `Abierta de ${hhmm(abierta[0][0]).replace(":00", "")}${abierta[0][2] ? ` a ${hastaLas(abierta[0][2])}` : ""} h`)
      : null;
    // Los avisos de horario (el 24, el 31): sin día elegido, todos; con un día, solo los de ese día.
    const avisos = (feria.avisos || []).filter((a) => !dias || a.fechas.some((f) => dias.includes(f))).map((a) => a.texto);
    let lista = null;
    if (shows.length) {
      const vista = dias ? shows : shows.slice(0, SHOWS_A_LA_VISTA);
      const resto = dias ? [] : shows.slice(SHOWS_A_LA_VISTA);
      lista = el("div", { class: "feria-grilla" },
        el("h5", {}, dias ? "Espectáculos" : "Próximos espectáculos"),
        el("ul", { class: "esp-actividades" }, ...vista.map(([e, f]) => filaDeShow(e, f))),
        resto.length ? el("details", { class: "feria-resto" },
          el("summary", {}, `Ver toda la grilla (${resto.length} más)`),
          el("ul", { class: "esp-actividades" }, ...resto.map(([e, f]) => filaDeShow(e, f)))) : null);
    } else if (feria.programa && dias) {
      lista = el("p", { class: "feria-sin-shows" }, dias.length === 1 ? "Ese día no hay espectáculos anunciados." : "Esos días no hay espectáculos anunciados.");
    }
    // Mi plan e invitar, arriba en la tarjeta. Con un día elegido, van con ese día; sin día, "Mi plan" abre las
    // noches que quedan para elegir (una o varias) e "Invitá" manda la feria con sus fechas.
    let botones = null;
    let elegirDias = null;
    const noches = base ? base.funciones.filter(([i]) => i.slice(0, 10) >= hoy) : [];
    if (base && noches.length) {
      const invitar = el("button", { type: "button", class: "compartir", title: "Invitá a alguien" }, iconoCompartir());
      const plan = el("button", { type: "button", class: "agregar-plan" });
      if (dias && abierta.length) {
        marcarBotonPlan(plan, base.id, abierta[0][0]);
        marcarCompartir(invitar, base, abierta[0][0]);
      } else {
        invitar.dataset.feriaInvitar = feria.id;
        invitar.setAttribute("aria-label", `Invitá a alguien a ${feria.nombre}`);
        const abiertoElegir = vistaFerias.elegir.has(feria.id);
        plan.dataset.feriaPlan = feria.id;
        plan.setAttribute("aria-expanded", String(abiertoElegir));
        marcarPlanDeFeria(plan, base, noches);
        if (abiertoElegir) {
          elegirDias = el("div", { class: "feria-elegir", role: "group", "aria-label": `Qué noches de ${feria.nombre}` },
            el("p", { class: "feria-elegir-titulo" }, "¿Qué noche vas? Podés elegir más de una."),
            el("div", { class: "feria-elegir-dias" }, ...noches.map(([inicio]) => {
              const dia = el("button", { type: "button", class: "agregar-plan feria-dia-plan", "data-dia-plan": textoFuncion([inicio, true]) });
              marcarBotonPlan(dia, base.id, inicio);
              return dia;
            })),
            el("button", { type: "button", class: "esp-enlace", "data-feria-plan": feria.id }, "Listo"));
        }
      }
      botones = el("div", { class: "esp-acciones feria-botones" }, invitar, plan);
    }
    const nombresHay = datos.ferias.que_hay || {};
    return el("article", { class: `esp-lugar feria${feria.programa ? " con-shows" : ""}`, id: `feria-${feria.id}` },
      el("header", {},
        botones,
        el("h5", {}, feria.nombre, feria.programa ? el("span", { class: "feria-insignia" }, "Con espectáculos") : null,
          etiquetaDistancia(feria.lugar)),
        el("p", { class: "feria-cuando" }, feria.cuando),
        el("p", { class: "esp-dir" }, [lugar.nombre !== feria.nombre ? lugar.nombre : null, lugar.direccion].filter(Boolean).join(" · "),
          " · ", ...enlaces)),
      el("div", { class: "feria-cuerpo" },
        feria.descripcion ? el("p", { class: "feria-desc" }, feria.descripcion) : null,
        feria.hay?.length ? el("ul", { class: "feria-hay", "aria-label": "Qué hay" },
          ...feria.hay.map((c) => el("li", { class: c === vistaFerias.hay ? "elegido" : "" }, nombresHay[c] || c))) : null,
        elegirDias,
        horario,
        ...avisos.map((a) => el("p", { class: "feria-aviso" }, a)),
        lista));
  }

  // "＋ Mi plan" de una feria sin día elegido: dice cuántas noches ya están en el plan.
  function marcarPlanDeFeria(boton, base, noches) {
    const cuantas = noches.filter(([i]) => plan.has(clavePlan(base.id, i))).length;
    boton.textContent = cuantas ? `✓ En mi plan${noches.length > 1 ? ` (${cuantas})` : ""}` : "＋ Mi plan";
    boton.classList.toggle("en-plan", cuantas > 0);
    boton.title = "Elegí qué noche vas";
  }

  async function invitarAFeria(feria) {
    const lugar = datos.lugares[feria.lugar] || {};
    const url = feria.pagina || porId.get(feria.base)?.url || URL_SITIO;
    const texto = [
      `¿Vamos? ${feria.nombre}`,
      `📅 ${feria.cuando}`,
      `📍 ${[lugar.nombre !== feria.nombre ? lugar.nombre : null, lugar.direccion].filter(Boolean).join(" · ")}`,
      `🔗 ${url}`,
      "",
      `Lo vi en La Gestoría Cultural: ${URL_SITIO}`,
    ].join("\n");
    if (navigator.share) {
      try {
        await navigator.share({ title: feria.nombre, text: texto });
        return;
      } catch (error) {
        if (error.name === "AbortError") return;
      }
    }
    window.open(`https://wa.me/?text=${encodeURIComponent(texto)}`, "_blank", "noopener");
  }

  // Lo que se ve con los filtros de arriba: las ferias de la lista, las de Economía Social (una fila por día) y las
  // otras actividades, cada cosa con su día.
  function feriasElegidas() {
    const dias = diasDeFerias();
    const enDias = (inicio) => inicio.slice(0, 10) >= hoy && (!dias || dias.includes(inicio.slice(0, 10)));
    const hay = vistaFerias.hay;
    const ferias = datos.ferias.ferias.filter((f) => !hay || (f.hay || []).includes(hay));
    const essSi = !hay || (datos.ferias.hay_ess || []).includes(hay);
    const ess = (essSi ? datos.ferias.ess || [] : []).map((id) => porId.get(id)).filter(Boolean)
      .flatMap((e) => e.funciones.filter(([i]) => enDias(i)).map((f) => [e, f]))
      .sort((a, b) => a[1][0].localeCompare(b[1][0]) || a[0].titulo.localeCompare(b[0].titulo));
    // Las otras no dicen qué tienen: con un "qué hay" elegido no van.
    const otras = (hay ? [] : datos.ferias.otras).map((id) => porId.get(id)).filter(Boolean)
      .flatMap((e) => { const f = e.funciones.find(([i]) => enDias(i)); return f ? [[e, f]] : []; })
      .sort((a, b) => a[1][0].localeCompare(b[1][0]));
    return { dias, ferias, ess, otras };
  }

  function filaEss([e, f]) {
    const fila = filaDeShow(e, f);
    const hasta = f[2] ? ` a ${hhmm(f[2])}` : "";
    fila.querySelector(".esp-hora small").textContent = `${hhmm(f[0])}${hasta} h`.replace(/:00/g, "");
    const lugar = datos.lugares[e.lugar] || {};
    fila.querySelector(".esp-titulo").after(el("p", { class: "esp-meta" },
      [lugar.direccion, lugar.barrio].filter(Boolean).join(" · ") || nombreLugar(e), " ", etiquetaDistancia(e.lugar)));
    return fila;
  }

  function filaOtra([e, f]) {
    const fila = filaDeShow(e, f);
    fila.querySelector(".esp-cuerpo").append(el("p", { class: "esp-meta" }, nombreLugar(e), " ", etiquetaDistancia(e.lugar)));
    return fila;
  }

  function controlesFerias(diasConAlgo, hayPresentes) {
    const nombreDia = (d, i) => (i === 0 ? "Hoy" : i === 1 ? "Mañana" : `${DIAS[diaSemana(d)]} ${Number(d.slice(8, 10))}`);
    const dias = el("div", { class: "esp-chips feria-dias" },
      chip("Todas las fechas", vistaFerias.dia === "todo", { "data-feria-dia": "todo" }),
      ...rango(hoy, DIAS_DE_FERIAS).map((d, i) => (diasConAlgo.has(d)
        ? chip(nombreDia(d, i), vistaFerias.dia === d, { "data-feria-dia": d }) : null)).filter(Boolean));
    const nombresHay = datos.ferias.que_hay || {};
    const hay = el("div", { class: "esp-chips feria-que-hay" },
      chip("Todo", !vistaFerias.hay, { "data-feria-hay": "" }),
      ...Object.keys(nombresHay).filter((c) => hayPresentes.has(c))
        .map((c) => chip(nombresHay[c], vistaFerias.hay === c, { "data-feria-hay": c })));
    const modos = el("div", { class: "esp-modos", role: "group", "aria-label": "Cómo ver las ferias" },
      chip("Lista", vistaFerias.modo === "lista", { "data-feria-modo": "lista" }),
      chip("Mapa", vistaFerias.modo === "mapa", { "data-feria-modo": "mapa" }));
    const cerca = "geolocation" in navigator
      ? el("button", { type: "button", class: `esp-chip feria-cerca${vistaFerias.yo ? " activo" : ""}`, "data-feria-cerca": "",
        "aria-pressed": String(Boolean(vistaFerias.yo)) },
      vistaFerias.buscando ? "📍 Buscando…" : vistaFerias.sinUbicacion ? "📍 No se pudo saber dónde estás" : "📍 Cerca mío")
      : null;
    return el("div", { class: "esp-controles feria-controles" },
      el("div", { class: "esp-fila", role: "group", "aria-label": "Qué día" }, el("span", { class: "esp-fila-titulo" }, "Día"), dias),
      el("div", { class: "esp-fila", role: "group", "aria-label": "Qué hay" }, el("span", { class: "esp-fila-titulo" }, "Qué hay"), hay),
      el("div", { class: "esp-arriba" }, modos, cerca));
  }

  function dibujarFerias() {
    const contenedor = document.querySelector("[data-programa-ferias]");
    if (!contenedor || !datos.ferias) return;
    // Los días con alguna feria abierta (para los chips) y lo que hay en alguna (para "Qué hay").
    const diasConAlgo = new Set();
    for (const f of datos.ferias.ferias) for (const [i] of porId.get(f.base)?.funciones || []) diasConAlgo.add(i.slice(0, 10));
    for (const id of [...(datos.ferias.ess || []), ...datos.ferias.otras]) {
      for (const [i] of porId.get(id)?.funciones || []) diasConAlgo.add(i.slice(0, 10));
    }
    const hayPresentes = new Set([...datos.ferias.ferias.flatMap((f) => f.hay || []),
      ...((datos.ferias.ess || []).length ? datos.ferias.hay_ess || [] : [])]);
    if (vistaFerias.dia !== "todo" && !diasConAlgo.has(vistaFerias.dia)) vistaFerias.dia = "todo";

    const { dias, ferias, ess, otras } = feriasElegidas();
    let tarjetas = ferias.map((f) => [f, tarjetaDeFeria(f, dias)]).filter(([, t]) => t);
    const cerca = Boolean(vistaFerias.yo);
    const lejania = (lugarId) => distanciaA(lugarId) ?? Infinity;
    if (cerca) {
      tarjetas = tarjetas.sort((a, b) => lejania(a[0].lugar) - lejania(b[0].lugar));
      ess.sort((a, b) => lejania(a[0].lugar) - lejania(b[0].lugar) || a[1][0].localeCompare(b[1][0]));
      otras.sort((a, b) => lejania(a[0].lugar) - lejania(b[0].lugar) || a[1][0].localeCompare(b[1][0]));
    }
    const cuantas = tarjetas.length;
    const queHay = vistaFerias.hay ? ` con ${(datos.ferias.que_hay[vistaFerias.hay] || "").toLowerCase()}` : "";
    const cuando = !dias ? "" : dias[0] === hoy ? " hoy" : ` el ${tituloDia(dias[0]).toLowerCase()}`;
    const resumen = `${plural(cuantas, "feria")}${queHay}${dias ? ` ${cuantas === 1 ? "abierta" : "abiertas"}${cuando}` : ""}`
      + (cerca ? ", de la más cerca a la más lejos." : dias ? "." : ": arriba, las que tienen espectáculos.");

    const arriba = [controlesFerias(diasConAlgo, hayPresentes), el("p", { class: "esp-resumen", "aria-live": "polite" }, resumen)];
    if (vistaFerias.modo === "mapa") {
      contenedor.replaceChildren(...arriba, ...vistaMapaFerias(tarjetas.map(([f]) => f), ess, otras, dias));
      dibujarMapaFerias(tarjetas.map(([f]) => f), ess, otras).catch(() => {
        mapaFerias.nodo.textContent = "No se pudo cargar el mapa.";
      });
      return;
    }
    const essVista = dias || cerca ? ess : ess.slice(0, ESS_A_LA_VISTA);
    const essResto = dias || cerca ? [] : ess.slice(ESS_A_LA_VISTA);
    contenedor.replaceChildren(...[
      ...arriba,
      el("div", { class: `feria-lista${cerca ? " por-distancia" : ""}` }, ...tarjetas.map(([, t]) => t)),
      ess.length ? el("section", { class: "esp-lugar feria-otras feria-ess" },
        el("header", {}, el("h5", {}, "Ferias de Economía Social y Solidaria"),
          el("p", { class: "esp-dir" }, "Las organiza la Intendencia con colectivos de emprendedores, en plazas y parques de todo Montevideo."),
          (datos.ferias.hay_ess || []).length ? el("ul", { class: "feria-hay", "aria-label": "Qué hay" },
            ...datos.ferias.hay_ess.map((c) => el("li", { class: c === vistaFerias.hay ? "elegido" : "" },
              (datos.ferias.que_hay || {})[c] || c))) : null),
        el("ul", { class: "esp-actividades" }, ...essVista.map(filaEss)),
        essResto.length ? el("details", { class: "feria-resto" },
          el("summary", {}, `Ver todas las fechas (${essResto.length} más)`),
          el("ul", { class: "esp-actividades" }, ...essResto.map(filaEss))) : null) : null,
      otras.length ? el("section", { class: "esp-lugar feria-otras" },
        el("header", {}, el("h5", {}, "Más ferias y actividades navideñas")),
        el("ul", { class: "esp-actividades" }, ...otras.map(filaOtra))) : null,
      tarjetas.length || otras.length || ess.length ? null : el("p", { class: "especial-sin-programa" },
        vistaFerias.hay ? "Con eso, esos días no hay ninguna abierta." : "Esos días no hay ninguna abierta."),
    ].filter(Boolean));
  }

  // El mapa: un punto por lugar (una feria, una plaza de las de Economía Social, otra actividad), con el color de
  // su grupo. Tocar un punto (o un nombre de la lista de abajo) abre su tarjeta debajo del mapa.
  function puntosDeFerias(ferias, ess, otras) {
    const puntos = new Map();
    const sumar = (lugarId, grupo, cosa) => {
      const lugar = datos.lugares[lugarId];
      if (!lugar || lugar.lat == null) return;
      if (!puntos.has(lugarId)) puntos.set(lugarId, { grupo, ferias: [], filas: [] });
      const p = puntos.get(lugarId);
      if (grupo === "feria") p.grupo = "feria";
      if (cosa.feria) p.ferias.push(cosa.feria);
      else p.filas.push(cosa.fila);
    };
    for (const f of ferias) sumar(f.lugar, "feria", { feria: f });
    for (const fila of ess) sumar(fila[0].lugar, "ess", { fila: [...fila, "ess"] });
    for (const fila of otras) sumar(fila[0].lugar, "otra", { fila: [...fila, "otra"] });
    return puntos;
  }

  function vistaMapaFerias(ferias, ess, otras, dias) {
    const puntos = puntosDeFerias(ferias, ess, otras);
    if (!mapaFerias.nodo) mapaFerias.nodo = el("div", { class: "mapa esp-mapa esp-mapa-programa feria-mapa" });
    const nombre = (id) => (puntos.get(id).ferias[0]?.nombre || datos.lugares[id]?.nombre || "");
    const ids = [...puntos.keys()].sort((a, b) => (vistaFerias.yo ? (distanciaA(a) - distanciaA(b)) : nombre(a).localeCompare(nombre(b), "es")));
    if (vistaFerias.lugarMapa && !puntos.has(vistaFerias.lugarMapa)) vistaFerias.lugarMapa = null;
    const grupos = new Set([...puntos.values()].map((p) => p.grupo));
    const leyenda = el("div", { class: "esp-mapa-leyenda" }, ...GRUPOS_FERIA.filter(([g]) => grupos.has(g))
      .map(([, color, texto]) => el("span", { class: "esp-mapa-leyenda-item" }, el("span", { class: `punto-leyenda color-${color}` }), texto)));
    const color = (id) => GRUPOS_FERIA.find(([g]) => g === puntos.get(id).grupo)[1];
    const lista = el("ul", { class: "esp-mapa-lista feria-mapa-lista" }, ...ids.map((id) => el("li", {},
      el("button", { type: "button", class: "esp-mapa-lugar", "data-feria-lugar": id, "aria-pressed": String(vistaFerias.lugarMapa === id) },
        el("span", { class: "esp-mapa-cuantas", "aria-hidden": "true" }, el("i", { class: `color-${color(id)}` })), nombre(id),
        distanciaA(id) != null ? el("small", {}, ` · ${aDistancia(distanciaA(id))}`) : null))));
    const panel = el("div", { class: "esp-mapa-panel feria-mapa-panel", "aria-live": "polite" });
    mapaFerias.panel = panel;
    mapaFerias.lista = lista;
    mapaFerias.puntos = puntos;
    mapaFerias.dias = dias;
    mapaFerias.color = color;
    return [
      el("p", { class: "esp-mapa-sub" }, ids.length ? "Tocá un punto para ver qué hay ahí." : "Con esos filtros no hay ninguna en el mapa."),
      mapaFerias.nodo, leyenda, panel,
      ids.length ? el("h4", { class: "esp-mapa-titulo-lista" }, vistaFerias.yo ? "De la más cerca a la más lejos" : "Todas las del mapa") : null,
      lista,
    ].filter(Boolean);
  }

  function elegirEnMapaFerias(id, { mover = false } = {}) {
    vistaFerias.lugarMapa = id;
    const { panel, lista, puntos, dias } = mapaFerias;
    for (const [otro, marcador] of mapaFerias.marcadores) marcador.getElement()?.classList.toggle("elegido", otro === id);
    for (const b of lista.querySelectorAll("[data-feria-lugar]")) b.setAttribute("aria-pressed", String(b.dataset.feriaLugar === id));
    const p = id && puntos.get(id);
    if (!p) {
      panel.replaceChildren();
      return;
    }
    const lugar = datos.lugares[id] || {};
    const filas = p.filas.map((fila) => (fila[2] === "ess" ? filaEss(fila) : filaOtra(fila)));
    panel.replaceChildren(...[
      ...p.ferias.map((f) => tarjetaDeFeria(f, dias)),
      filas.length ? el("section", { class: "esp-lugar feria-otras" },
        el("header", {}, el("h5", {}, lugar.nombre || ""),
          el("p", { class: "esp-dir" }, lugar.direccion && lugar.direccion !== lugar.nombre ? `${lugar.direccion} · ` : "",
            el("a", { href: comoLlegar(lugar), target: "_blank", rel: "noopener" }, "Cómo llegar ↗"))),
        el("ul", { class: "esp-actividades" }, ...filas)) : null,
      el("button", { type: "button", class: "esp-enlace esp-mapa-cerrar", "data-feria-cerrar": "" }, "Cerrar")].filter(Boolean));
    if (mover) {
      mapaFerias.mapa?.panTo([lugar.lat, lugar.lon]);
      mapaFerias.nodo.scrollIntoView({ behavior: suave(), block: "start" });
    } else {
      panel.scrollIntoView({ behavior: suave(), block: "nearest" });
    }
    contarUso("ferias-mapa-lugar");
  }

  async function dibujarMapaFerias() {
    await cargarLeaflet();
    const m = mapaFerias;
    if (!m.mapa) {
      m.mapa = L.map(m.nodo, { wheelPxPerZoomLevel: 90, dragging: !TACTIL }).setView([-34.895, -56.17], 12);
      if (TACTIL) activarDosDedos(m.nodo);
      else activarZoomConRueda(m.nodo);
      L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 19, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
      }).addTo(m.mapa);
      m.capa = L.layerGroup().addTo(m.mapa);
    }
    m.mapa.invalidateSize();
    m.capa.clearLayers();
    m.marcadores.clear();
    const ids = [...m.puntos.keys()];
    for (const id of ids) {
      const lugar = datos.lugares[id];
      const p = m.puntos.get(id);
      const rotulo = p.ferias[0]?.nombre || lugar.nombre;
      const lado = p.grupo === "feria" ? 30 : 22;
      const marcador = L.marker([lugar.lat, lugar.lon], {
        icon: L.divIcon({ className: "punto-programa punto-feria", html: `<span><i class="color-${m.color(id)}"></i></span>`, iconSize: [lado, lado], iconAnchor: [lado / 2, lado / 2] }),
        title: rotulo, alt: rotulo, keyboard: true, zIndexOffset: p.grupo === "feria" ? 300 : 0,
      }).bindTooltip(rotulo, { direction: "top", offset: [0, -lado / 2] }).addTo(m.capa);
      marcador.on("click", () => elegirEnMapaFerias(id));
      m.marcadores.set(id, marcador);
    }
    if (vistaFerias.yo) {
      if (m.yo) m.yo.setLatLng(vistaFerias.yo);
      // Un marcador (y no un círculo) para que quede arriba de los puntos de las ferias.
      else m.yo = L.marker(vistaFerias.yo, { icon: L.divIcon({ className: "yo-feria", iconSize: [20, 20], iconAnchor: [10, 10] }),
        zIndexOffset: 1000, title: "Estás acá", alt: "Estás acá", interactive: false });
      m.yo.addTo(m.capa);
    }
    // Encuadrar todo cuando el mapa ya tiene tamaño (si la pestaña recién se abrió, puede medir 0 un momento).
    const encuadrar = () => {
      if (!m.nodo.clientHeight) return false;
      m.mapa.invalidateSize();
      const todos = ids.map((id) => [datos.lugares[id].lat, datos.lugares[id].lon]);
      if (vistaFerias.yo) todos.push(vistaFerias.yo);
      if (todos.length) m.mapa.fitBounds(todos, { padding: [28, 28], maxZoom: 15 });
      return true;
    };
    if (m.primera || m.reencuadrar) {
      if (encuadrar()) m.primera = m.reencuadrar = false;
      else if ("ResizeObserver" in window && !m.observador) {
        m.observador = new ResizeObserver(() => { if (encuadrar()) { m.primera = m.reencuadrar = false; m.observador.disconnect(); m.observador = null; } });
        m.observador.observe(m.nodo);
      }
    }
    elegirEnMapaFerias(vistaFerias.lugarMapa, {});
  }

  function buscarmeParaFerias() {
    vistaFerias.buscando = true;
    vistaFerias.sinUbicacion = false;
    dibujarFerias();
    navigator.geolocation.getCurrentPosition((pos) => {
      vistaFerias.yo = [pos.coords.latitude, pos.coords.longitude];
      vistaFerias.buscando = false;
      mapaFerias.reencuadrar = true;
      contarUso("ferias-cerca");
      dibujarFerias();
    }, () => {
      vistaFerias.buscando = false;
      vistaFerias.sinUbicacion = true;
      dibujarFerias();
    }, { enableHighAccuracy: false, timeout: 10000, maximumAge: 60000 });
  }

  document.getElementById("ferias")?.addEventListener("click", (e) => {
    // Un día de una feria: lo suma o lo saca el manejador general del plan; después se actualiza el "Mi plan" de arriba.
    const dia = e.target.closest("[data-dia-plan]");
    if (dia) {
      setTimeout(() => {
        const tarjeta = dia.closest(".feria");
        const feria = datos.ferias.ferias.find((f) => `feria-${f.id}` === tarjeta?.id);
        const base = feria && porId.get(feria.base);
        const boton = tarjeta?.querySelector(".feria-botones [data-feria-plan]");
        if (base && boton) marcarPlanDeFeria(boton, base, base.funciones.filter(([i]) => i.slice(0, 10) >= hoy));
      });
      return;
    }
    const boton = e.target.closest("[data-feria-dia], [data-feria-hay], [data-feria-modo], [data-feria-cerca], [data-feria-lugar], [data-feria-cerrar], [data-feria-plan], [data-feria-invitar]");
    if (!boton) return;
    const d = boton.dataset;
    if (d.feriaInvitar) {
      const feria = datos.ferias.ferias.find((f) => f.id === d.feriaInvitar);
      if (feria) invitarAFeria(feria);
      contarUso("ferias-invitar");
      return;
    }
    if (d.feriaPlan) {
      if (vistaFerias.elegir.has(d.feriaPlan)) vistaFerias.elegir.delete(d.feriaPlan);
      else {
        vistaFerias.elegir.add(d.feriaPlan);
        contarUso("ferias-plan-elegir");
      }
      const tarjeta = boton.closest(".feria");
      const feria = datos.ferias.ferias.find((f) => f.id === d.feriaPlan);
      const nueva = feria && tarjetaDeFeria(feria, diasDeFerias());
      if (tarjeta && nueva) {
        tarjeta.replaceWith(nueva);
        nueva.querySelector(vistaFerias.elegir.has(d.feriaPlan) ? ".feria-dia-plan" : ".feria-botones [data-feria-plan]")?.focus();
      }
      return;
    }
    if (d.feriaDia) {
      vistaFerias.dia = d.feriaDia;
      mapaFerias.reencuadrar = true;
      contarUso(`ferias-dia-${["todo", hoy, sumarDias(hoy, 1)].includes(d.feriaDia) ? (d.feriaDia === "todo" ? "todo" : d.feriaDia === hoy ? "hoy" : "manana") : "otro"}`);
    } else if ("feriaHay" in d) {
      vistaFerias.hay = d.feriaHay || null;
      mapaFerias.reencuadrar = true;
      if (vistaFerias.hay) contarUso(`ferias-hay-${vistaFerias.hay}`);
    } else if (d.feriaModo) {
      vistaFerias.modo = d.feriaModo;
      contarUso(`ferias-modo-${vistaFerias.modo}`);
    } else if ("feriaCerca" in d) {
      if (vistaFerias.yo) {
        vistaFerias.yo = null;
        mapaFerias.yo?.remove();
      } else {
        buscarmeParaFerias();
        return;
      }
    } else if (d.feriaLugar) {
      elegirEnMapaFerias(d.feriaLugar, { mover: true });
      return;
    } else if ("feriaCerrar" in d) {
      elegirEnMapaFerias(null);
      return;
    }
    dibujarFerias();
  });

  // Desde la hora o el mapa, "ver este lugar": va a su renglón o su tarjeta y lo marca un momento.
  function irALugar(jornada, programa, lugarId) {
    const v = vistaDe(jornada.id);
    v.modo = "lugares";
    dibujarJornada(jornada, programa);
    let destino = document.getElementById(`esp-lugar-${lugarId}`);
    if (!destino) { // los filtros lo dejaban afuera: se sacan
      Object.assign(v, { barrios: [], tipos: [], texto: "" });
      dibujarJornada(jornada, programa);
      destino = document.getElementById(`esp-lugar-${lugarId}`);
    }
    if (!destino) return;
    const barrioPlegado = destino.closest("details.esp-barrio:not([open])");
    if (barrioPlegado) {
      barrioPlegado.open = true;
      v.plegadas.delete(barrioPlegado.dataset.espBloque);
    }
    destino.scrollIntoView({ behavior: suave(), block: "center", inline: "center" });
    destino.classList.add("resaltada");
    setTimeout(() => destino.classList.remove("resaltada"), 1600);
  }

  // En la agenda: una tarjeta por especial y por día, que lleva a su programa.
  function tarjetaDeEspecial({ jornada, cantidad, lugares }) {
    return el("li", { class: "evento tarjeta-especial" },
      el("button", { type: "button", class: "especial-atajo", "data-seccion": "especiales" },
        el("span", { class: "insignia insignia-especial" }, "Especial"),
        el("strong", {}, jornada.nombre),
        el("span", {}, `${cuantas(cantidad)} en ${cuantosLugares(lugares.size, jornada.lugares)}`),
        el("span", {}, "Armá tu recorrido de la noche."),
        el("span", { class: "ir" }, "Ver el programa →")));
  }

  const seccionEspeciales = document.getElementById("especiales");
  if (seccionEspeciales) {
    seccionEspeciales.addEventListener("click", (e) => {
      const programa = e.target.closest("[data-programa-especial]");
      const jornada = programa && jornadas.find((j) => j.id === programa.dataset.programaEspecial);
      if (!jornada) return;
      if (e.target.closest(".esp-desc-caja")) return; // la abre el listener de las descripciones (más arriba)
      const v = vistaDe(jornada.id);
      const panelSe = e.target.closest("[data-esp-abrir-filtros], [data-esp-cerrar-filtros]");
      if (panelSe) {
        v.panelAbierto = "espAbrirFiltros" in panelSe.dataset;
        document.body.classList.toggle("filtros-abiertos", v.panelAbierto);
        dibujarJornada(jornada, programa);
        programa.querySelector(v.panelAbierto ? ".esp-panel .cerrar-filtros" : ".esp-abrir-filtros")?.focus({ preventScroll: true });
        return;
      }
      // Plegar o desplegar una hora: se recuerda, para que no se abra sola al cambiar un filtro.
      const resumenHora = e.target.closest(".esp-bloque > summary, .esp-barrio > summary");
      if (resumenHora) {
        const bloque = resumenHora.parentElement;
        setTimeout(() => {
          if (bloque.open) v.plegadas.delete(bloque.dataset.espBloque);
          else v.plegadas.add(bloque.dataset.espBloque);
        }, 0);
        return;
      }
      const boton = e.target.closest("button");
      if (!boton) {
        if (!e.target.closest(".eg-ficha")) cerrarFicha();
        return;
      }
      const d = boton.dataset;
      let enfocar = null;
      if (d.agregarFuncion) {
        // El "＋" lo resuelve el manejador general (corre después de este): acá se actualiza lo del recorrido.
        if (!plan.has(d.agregarFuncion)) contarUso("sumar-al-recorrido", jornada);
        setTimeout(() => {
          for (const otro of programa.querySelectorAll(".agregar-plan")) etiquetarRecorrido(otro);
          for (const fila of programa.querySelectorAll(".esp-act, .eg-act")) {
            const suyo = fila.querySelector(".agregar-plan") || null;
            if (suyo) fila.classList.toggle("en-plan", suyo.classList.contains("en-plan"));
          }
          const bloque = programa.querySelector(`.eg-act[data-esp-ficha="${CSS.escape(d.agregarFuncion.split("|")[0])}"]`);
          bloque?.classList.toggle("en-plan", plan.has(d.agregarFuncion));
          const elegidas = jornada.actividades.filter(enRecorrido).length;
          const botonMio = programa.querySelector(".esp-mio");
          if (botonMio) botonMio.textContent = textoMio(elegidas, jornada);
          if (v.modo === "mio") dibujarResultadosJornada(jornada, programa);
          mapasPrograma.get(jornada.id)?.marcarRecorrido?.();
          barraRecorrido(jornada, programa);
        }, 0);
        return;
      }
      if (d.espFicha) { abrirFicha(jornada, boton); return; }
      if ("espCerrarFicha" in d) { cerrarFicha(); return; }
      if ("espWhatsappRecorrido" in d) {
        contarUso("recorrido-whatsapp", jornada);
        compartirRecorrido(jornada, jornada.actividades.filter(enRecorrido).sort(ordenNoche), "whatsapp");
        return;
      }
      if ("espPdfRecorrido" in d) {
        contarUso("recorrido-pdf", jornada);
        imprimirRecorrido(jornada, jornada.actividades.filter(enRecorrido).sort(ordenNoche));
        return;
      }
      if ("espCompartirRecorrido" in d || "espCopiarRecorrido" in d) {
        contarUso("espCopiarRecorrido" in d ? "recorrido-enlace" : "recorrido-compartir", jornada);
        const lista = jornada.actividades.filter(enRecorrido).sort(ordenNoche);
        compartirRecorrido(jornada, lista, "espCopiarRecorrido" in d ? "copiar" : "compartir")
          .then((aviso) => { if (aviso) mostrarGlobito(boton, aviso); });
        return;
      }
      if (d.espModo) { v.modo = d.espModo; enfocar = `[data-esp-modo="${d.espModo}"]`; contarUso(`modo-${d.espModo}`, jornada); }
      else if ("espZona" in d) {
        v.barrios = d.espZona && !(v.barrios.length === 1 && v.barrios[0] === d.espZona) ? [d.espZona] : [];
        v.verTodas = false;
        enfocar = d.espZona ? `[data-esp-zona="${CSS.escape(d.espZona)}"]` : null;
        if (d.espZona) contarUso("mapa-zona", jornada);
      }
      else if ("espVerTodas" in d) { v.verTodas = true; contarUso("mapa-ver-todas", jornada); }
      else if ("espBarrio" in d) { v.barrios = d.espBarrio ? alternar(v.barrios, d.espBarrio) : []; enfocar = `[data-esp-barrio="${CSS.escape(d.espBarrio)}"]`; }
      else if ("espTipo" in d) { v.tipos = d.espTipo ? alternar(v.tipos, d.espTipo) : []; enfocar = `[data-esp-tipo="${d.espTipo}"]`; }
      else if ("espBorrar" in d) Object.assign(v, { barrios: [], tipos: [], texto: "" });
      else if (d.espForma) { v.formaCelu = d.espForma; enfocar = `[data-esp-forma="${d.espForma}"]`; contarUso(`celu-${d.espForma}`, jornada); }
      else if (d.espLugar) { irALugar(jornada, programa, d.espLugar); return; }
      else if (d.espDia) { v.dia = d.espDia; enfocar = `[data-esp-dia="${d.espDia}"]`; contarUso(d.espDia === "todos" ? "dia-todos" : "dia", jornada); }
      else if (d.espVerEnMapa) {
        Object.assign(v, { modo: "mapa", lugarMapa: d.espVerEnMapa, moverAlLugar: true });
        contarUso("ver-en-mapa", jornada);
      }
      else return;
      const desdeLaBarra = Boolean(boton.closest(".esp-barra-recorrido"));
      dibujarJornada(jornada, programa);
      if (desdeLaBarra) programa.scrollIntoView({ behavior: suave(), block: "start" });
      else if (enfocar) programa.querySelector(enfocar)?.focus({ preventScroll: true });
    });
    seccionEspeciales.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        cerrarFicha();
        const programa = e.target.closest("[data-programa-especial]");
        const jornada = programa && jornadas.find((j) => j.id === programa.dataset.programaEspecial);
        if (jornada && vistaDe(jornada.id).panelAbierto) {
          vistaDe(jornada.id).panelAbierto = false;
          document.body.classList.remove("filtros-abiertos");
          dibujarJornada(jornada, programa);
          programa.querySelector(".esp-abrir-filtros")?.focus();
        }
      }
    });
    let esperaEsp = null;
    seccionEspeciales.addEventListener("input", (e) => {
      if (!e.target.matches("[data-esp-buscar]")) return;
      const programa = e.target.closest("[data-programa-especial]");
      const jornada = jornadas.find((j) => j.id === programa.dataset.programaEspecial);
      vistaDe(jornada.id).texto = e.target.value;
      clearTimeout(esperaEsp);
      esperaEsp = setTimeout(() => dibujarResultadosJornada(jornada, programa), 200);
    });
  }

  // --- Planeá tu mes: un calendario que se va llenando con lo que elegís -----------------------
  function opcionesDelMes() {
    // { dia: Map(id -> [funciones]) } con lo que cumple los filtros en el mes del plan.
    // Solo lo que todavía no empezó: los días pasados no, y de hoy, las funciones con hora que ya arrancaron tampoco.
    const porDia = new Map();
    const ahora = Date.now();
    for (const evento of eventos) {
      if (!coincide(evento)) continue;
      for (const funcion of evento.funciones) {
        const dia = funcion[0].slice(0, 10);
        if (!dia.startsWith(estado.planMes) || dia < hoy) continue;
        if (dia === hoy && !funcion[1] && Date.parse(funcion[0]) < ahora) continue;
        if (!porDia.has(dia)) porDia.set(dia, new Map());
        const delDia = porDia.get(dia);
        if (!delDia.has(evento.id)) delDia.set(evento.id, []);
        delDia.get(evento.id).push(funcion);
      }
    }
    return porDia;
  }

  function dibujarCalendarioPlan(opciones) {
    const [anio, mes] = estado.planMes.split("-").map(Number);
    document.getElementById("pc-titulo").textContent = mayuscula(nombreMes(estado.planMes));
    document.querySelector("[data-plan-mes='-1']").disabled = estado.planMes <= hoy.slice(0, 7);
    const primero = `${estado.planMes}-01`;
    const elegidasPorDia = new Map();
    for (const p of elegidasOrdenadas()) {
      const dia = p.inicio.slice(0, 10);
      if (!elegidasPorDia.has(dia)) elegidasPorDia.set(dia, []);
      elegidasPorDia.get(dia).push(p);
    }

    const celdas = [];
    for (let i = 0; i < (diaSemana(primero) + 6) % 7; i++) celdas.push(el("div", { class: "pc-dia fuera" }));
    for (const dia of rango(primero, new Date(Date.UTC(anio, mes, 0)).getUTCDate())) {
      const elegidas = elegidasPorDia.get(dia) || [];
      const cantidad = opciones.get(dia)?.size || 0;
      const pasado = dia < hoy;
      celdas.push(el("div", {
        class: ["pc-dia", pasado && "pasado", dia === hoy && "hoy", elegidas.length && "con-plan",
          diaSemana(dia) % 6 === 0 && "finde"].filter(Boolean).join(" "),
      },
      elegidas.length
        ? el("button", {
          type: "button", class: "pc-numero", "data-ver-plan-dia": dia,
          "aria-label": `${tituloDia(dia)}: ${plural(elegidas.length, "evento")} en tu plan. Ver o quitar`,
        }, String(Number(dia.slice(8))))
        : el("span", { class: "pc-numero" }, String(Number(dia.slice(8)))),
      ...elegidas.map((p) => {
        const evento = porId.get(p.id);
        return el("span", { class: `pc-elegida cat-${evento.categoria}${p.entradas ? " con-entradas" : ""}` },
          p.entradas ? el("span", { class: "pc-ticket", "aria-label": "con entradas" }, "🎟️ ") : null,
          el("b", {}, p.sinHora ? "" : p.inicio.slice(11, 16)), ` ${evento.titulo}`,
          el("button", { type: "button", class: "pc-quitar", "data-quitar": clavePlan(p.id, p.inicio), "aria-label": `Quitar ${evento.titulo}` }, "×"));
      }),
      !pasado && cantidad
        ? el("button", { type: "button", class: "pc-opciones", "data-ver-dia": dia, "aria-label": `Ver ${cantidad} opciones del ${tituloDia(dia)}` },
          `${elegidas.length ? "+ " : ""}${cantidad}`, el("span", { class: "pc-palabra" }, " opciones"))
        : null));
    }
    document.getElementById("pc-grilla").replaceChildren(...celdas);
    document.getElementById("pc-ayuda").hidden = !elegidasPorDia.size;
    cantidadOpciones = new Map([...opciones].map(([dia, ids]) => [dia, ids.size]));
    dibujarDetallePlan();
  }

  // El día del plan que se está mirando (al tocarlo en el calendario), y cuántas opciones hay por día.
  let diaDetalle = null;
  let cantidadOpciones = new Map();

  function dibujarDetallePlan() {
    const panel = document.getElementById("pc-detalle");
    const elegidas = diaDetalle ? elegidasOrdenadas().filter((p) => p.inicio.startsWith(diaDetalle)) : [];
    if (!elegidas.length) {
      diaDetalle = null;
      panel.hidden = true;
      return;
    }
    panel.hidden = false;
    panel.replaceChildren(
      el("div", { class: "pc-detalle-cabezal" },
        el("h3", {}, `Tu plan del ${tituloDia(diaDetalle).toLowerCase()}`),
        el("button", { type: "button", class: "quitar", "data-cerrar-detalle": "", "aria-label": "Cerrar" }, "×")),
      el("ul", {}, ...elegidas.map((p) => {
        const evento = porId.get(p.id);
        return el("li", {},
          el("span", { class: "pc-detalle-hora" }, p.sinHora ? sinHoraTexto(evento) : p.inicio.slice(11, 16)),
          el("span", { class: "mi-plan-evento" },
            el("a", { href: evento.url, target: "_blank", rel: "noopener" }, evento.titulo),
            el("small", {}, nombreLugar(evento))),
          botonEntradas(p, evento),
          el("button", { type: "button", class: "quitar-texto", "data-quitar": clavePlan(p.id, p.inicio), "aria-label": `Quitar ${evento.titulo} de mi plan` }, "Quitar"));
      })),
      cantidadOpciones.get(diaDetalle)
        ? el("button", { type: "button", class: "boton-secundario", "data-ver-dia": diaDetalle }, `Ver las ${cantidadOpciones.get(diaDetalle)} opciones de ese día`)
        : null);
  }

  // Las opciones de un día, en la lista de abajo del calendario: se abre y la página baja hasta ahí.
  function irAlDia(dia) {
    const seccion = document.getElementById(`dia-${dia}`);
    if (!seccion) return;
    seccion.open = true;
    abiertosPlan.add(dia);
    seccion.scrollIntoView({ behavior: suave(), block: "start" });
  }

  function abrirDetallePlan(dia) {
    diaDetalle = dia;
    dibujarDetallePlan();
    const panel = document.getElementById("pc-detalle");
    panel.scrollIntoView({ behavior: suave(), block: "nearest" });
    panel.querySelector("h3").setAttribute("tabindex", "-1");
    panel.querySelector("h3").focus({ preventScroll: true });
  }

  // Google Calendar no importa varios eventos por enlace: con uno solo se abre directo; con más, la lista
  // del plan, donde cada función tiene su enlace.
  function abrirEnGoogle() {
    const elegidas = elegidasOrdenadas();
    if (elegidas.length === 1) {
      window.open(enlaceGoogle(porId.get(elegidas[0].id), elegidas[0]), "_blank", "noopener");
      return;
    }
    const lista = document.getElementById("mi-plan-detalle");
    lista.open = true;
    lista.scrollIntoView({ behavior: suave(), block: "start" });
    lista.querySelector("a.google")?.focus({ preventScroll: true });
  }

  function dibujarMiPlan() {
    const elegidas = elegidasOrdenadas();
    document.getElementById("cuenta-plan").textContent = elegidas.length;
    document.getElementById("mi-plan-vacio").hidden = elegidas.length > 0;
    document.getElementById("mi-plan-acciones").hidden = elegidas.length === 0;
    document.getElementById("mi-plan-detalle").hidden = elegidas.length === 0;
    // Con el plan vacío el calendario va compacto, y crece cuando se suma algo.
    document.querySelector(".plan-cal").classList.toggle("compacto", elegidas.length === 0);
    document.querySelector("[data-vaciar-plan]").hidden = elegidas.length === 0;
    document.getElementById("compartir-whatsapp").href = `https://wa.me/?text=${encodeURIComponent(textoPlan())}`;
    document.getElementById("mi-plan-lista").replaceChildren(...elegidas.map((p) => {
      const evento = porId.get(p.id);
      return el("li", {},
        el("time", { datetime: p.inicio }, textoFuncion([p.inicio, p.sinHora])),
        el("span", { class: "mi-plan-evento" },
          el("a", { href: evento.url, target: "_blank", rel: "noopener" }, evento.titulo),
          el("small", {}, nombreLugar(evento))),
        el("a", { class: "google", href: enlaceGoogle(evento, p), target: "_blank", rel: "noopener" }, "Google Calendar ↗"),
        botonEntradas(p, evento),
        el("button", { type: "button", class: "quitar-texto", "data-quitar": clavePlan(p.id, p.inicio), "aria-label": `Quitar ${evento.titulo} de mi plan` }, "Quitar"));
    }));
  }

  // Desplegables de la lista del plan; recuerdan si estaban abiertos entre un redibujo y otro.
  const abiertosPlan = new Set();
  function desplegable(clave, clase, resumen, ...contenido) {
    const detalles = el("details", { class: clase }, el("summary", {}, ...resumen), ...contenido);
    detalles.open = abiertosPlan.has(clave);
    detalles.addEventListener("toggle", () => {
      if (detalles.open) abiertosPlan.add(clave);
      else abiertosPlan.delete(clave);
    });
    return detalles;
  }

  function dibujarPlan() {
    dibujarMiPlan();
    const opciones = opcionesDelMes();
    dibujarCalendarioPlan(opciones);
    // Debajo del calendario, lo que hay para elegir. Cada día es un desplegable y, adentro, cada tipo de
    // evento otro; las filas van por hora. Lo abierto queda abierto al sumar o quitar algo del plan.
    const dias = [...opciones.keys()].sort();
    const secciones = dias.map((dia) => {
      const porTipo = new Map();
      const filas = [...opciones.get(dia)]
        .sort((a, b) => a[1][0][0].localeCompare(b[1][0][0]))
        .map(([id, funciones]) => {
        const evento = porId.get(id);
        const elegido = funciones.some(([inicio]) => plan.has(clavePlan(id, inicio)));
        const fila = el("li", { class: `plan-fila cat-${evento.categoria}${elegido ? " elegida" : ""}` },
          el("div", { class: "plan-horarios" }, ...funciones.map(([inicio, sinHora]) => {
            const enPlan = plan.has(clavePlan(id, inicio));
            return el("button", {
              type: "button", class: `horario${enPlan ? " en-plan" : ""}`, "data-plan": clavePlan(id, inicio),
              "aria-pressed": String(enPlan), title: enPlan ? "Quitar de mi plan" : "Agregar a mi plan",
            }, `${enPlan ? "✓" : "＋"} ${sinHora ? sinHoraTexto(evento) : inicio.slice(11, 16)}`);
          })),
          el("div", { class: "plan-info" },
            el("a", { href: evento.url, target: "_blank", rel: "noopener" }, evento.titulo),
            el("small", {}, [nombreLugar(evento), evento.precioTexto].filter(Boolean).join(" · "))));
        if (!porTipo.has(evento.categoria)) porTipo.set(evento.categoria, []);
        porTipo.get(evento.categoria).push(fila);
        return fila;
      });
      const grupos = [...porTipo.entries()]
        .sort((a, b) => b[1].length - a[1].length)
        .map(([categoria, filasTipo]) => desplegable(`${dia}|${categoria}`, "plan-tipo",
          [el("span", {}, datos.categorias[categoria] || categoria), el("small", {}, String(filasTipo.length))],
          el("ul", {}, ...filasTipo)));
      const enPlan = [...opciones.get(dia)].filter(([id, funciones]) => funciones.some(([i]) => plan.has(clavePlan(id, i)))).length;
      const seccion = desplegable(dia, "plan-dia",
        [el("span", { class: "plan-dia-titulo" }, tituloDia(dia)),
          el("small", {}, `${plural(filas.length, "opción")}`.replace("opcións", "opciones") + (enPlan ? ` · ${enPlan} en tu plan` : ""))],
        ...grupos,
        el("button", { type: "button", class: "volver-calendario", "data-volver-calendario": "" }, "↑ Ver mi mes"));
      seccion.id = `dia-${dia}`;
      return seccion;
    });
    document.getElementById("plan-dias").replaceChildren(
      ...(secciones.length ? secciones : [el("p", { class: "vacio" }, "No hay eventos en este mes con estos filtros.")]));

    const cantidadEventos = new Set(dias.flatMap((d) => [...opciones.get(d).keys()])).size;
    document.getElementById("resumen").replaceChildren(el("strong", {}, String(cantidadEventos)),
      ` eventos para elegir en ${nombreMes(estado.planMes)} · ${plural(plan.size, "función")} en tu plan`.replace("funcións", "funciones"));
  }

  // --- Exportar: archivo .ics y enlaces a Google Calendar ---------------------------------------
  const DURACION_MS = 2 * 60 * 60 * 1000; // las fuentes no informan cuándo termina: 2 horas estimadas
  const utcIcs = (fecha) => fecha.toISOString().replace(/[-:]/g, "").replace(/\.\d{3}/, ""); // 20261114T233000Z
  const diaIcs = (dia) => dia.replace(/-/g, ""); // 20261114

  // Fin real si la fuente lo informa (el Sodre, por ejemplo); si no, una duración estimada.
  const finInformado = (p) => porId.get(p.id)?.funciones.find(([i]) => i === p.inicio)?.[2] || null;

  function horarios(p) {
    if (p.sinHora) {
      const dia = p.inicio.slice(0, 10);
      return { todoElDia: true, inicio: diaIcs(dia), fin: diaIcs(sumarDias(dia, 1)) };
    }
    const inicio = new Date(p.inicio);
    const fin = finInformado(p) ? new Date(finInformado(p)) : new Date(inicio.getTime() + DURACION_MS);
    return { todoElDia: false, inicio: utcIcs(inicio), fin: utcIcs(fin) };
  }

  function lugarCompleto(evento) {
    const lugar = datos.lugares[evento.lugar] || {};
    return [lugar.nombre, lugar.direccion, "Montevideo"].filter(Boolean).join(", ");
  }

  const detalle = (evento, p) => `Entradas e información: ${evento.url}\n${p && finInformado(p) ? "" : "Duración estimada. "}Agregado desde La Gestoría Cultural.`;

  // En el calendario, el nombre dice si ya tenés entradas: "EMI (confirmado)" o "EMI (tentativo)".
  const tituloCalendario = (evento, p) => `${evento.titulo} (${p.entradas ? "confirmado" : "tentativo"})`;

  function enlaceGoogle(evento, p) {
    const h = horarios(p);
    const parametros = new URLSearchParams({
      action: "TEMPLATE", text: tituloCalendario(evento, p), dates: `${h.inicio}/${h.fin}`,
      details: detalle(evento, p), location: lugarCompleto(evento), ctz: ZONA,
    });
    return `https://calendar.google.com/calendar/render?${parametros}`;
  }

  // Texto según RFC 5545: se escapan \ ; , y saltos de línea, y las líneas largas se pliegan a 75 bytes.
  const escaparIcs = (texto) => texto.replace(/\\/g, "\\\\").replace(/;/g, "\\;").replace(/,/g, "\\,").replace(/\r?\n/g, "\\n");
  function plegar(linea) {
    const codificador = new TextEncoder();
    const partes = [];
    let actual = "";
    let bytes = 0;
    for (const caracter of linea) {
      const tamano = codificador.encode(caracter).length;
      if (bytes + tamano > 75) {
        partes.push(actual);
        actual = " ";
        bytes = 1;
      }
      actual += caracter;
      bytes += tamano;
    }
    partes.push(actual);
    return partes.join("\r\n");
  }

  function generarIcs() {
    const sello = utcIcs(new Date());
    const lineas = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//La Gestoria Cultural//Planea tu mes//ES",
      "CALSCALE:GREGORIAN", "METHOD:PUBLISH", "X-WR-CALNAME:Mi plan cultural"];
    for (const p of elegidasOrdenadas()) {
      const evento = porId.get(p.id);
      const h = horarios(p);
      lineas.push(
        "BEGIN:VEVENT",
        `UID:${p.id}-${h.inicio}@lagestoriacultural`,
        `DTSTAMP:${sello}`,
        h.todoElDia ? `DTSTART;VALUE=DATE:${h.inicio}` : `DTSTART:${h.inicio}`,
        h.todoElDia ? `DTEND;VALUE=DATE:${h.fin}` : `DTEND:${h.fin}`,
        `SUMMARY:${escaparIcs(tituloCalendario(evento, p))}`,
        `LOCATION:${escaparIcs(lugarCompleto(evento))}`,
        `DESCRIPTION:${escaparIcs(detalle(evento, p))}`,
        `URL:${evento.url}`,
        // Los calendarios distinguen lo tentativo de lo confirmado (con entradas).
        `STATUS:${p.entradas ? "CONFIRMED" : "TENTATIVE"}`,
        "END:VEVENT",
      );
    }
    lineas.push("END:VCALENDAR");
    return lineas.map(plegar).join("\r\n") + "\r\n";
  }

  function descargarIcs() {
    const enlace = el("a", {
      href: URL.createObjectURL(new Blob([generarIcs()], { type: "text/calendar;charset=utf-8" })),
      download: "mi-plan-cultural.ics",
    });
    document.body.appendChild(enlace);
    enlace.click();
    enlace.remove();
    setTimeout(() => URL.revokeObjectURL(enlace.href), 1000);
  }
  window.__generarIcs = generarIcs; // para pruebas

  // --- Exportar sin calendario digital: texto para WhatsApp y versión para imprimir ------------
  function textoPlan() {
    const elegidas = elegidasOrdenadas();
    const meses = [...new Set(elegidas.map((p) => p.inicio.slice(0, 7)))];
    const lineas = [`🎭 *Mi plan cultural*${meses.length === 1 ? ` · ${nombreMes(meses[0])}` : ""}`];
    for (const p of elegidas) {
      const evento = porId.get(p.id);
      lineas.push(
        "",
        `📅 *${mayuscula(textoFuncion([p.inicio, p.sinHora]))}*`,
        evento.titulo,
        `📍 ${[nombreLugar(evento), evento.precioTexto].filter(Boolean).join(" · ")}`,
        `🎟️ ${evento.url}`,
      );
    }
    lineas.push("", `Armado en La Gestoría Cultural: ${URL_SITIO}`);
    return lineas.join("\n");
  }

  async function copiarTexto() {
    const texto = textoPlan();
    try {
      await navigator.clipboard.writeText(texto);
    } catch (_) {
      // Navegadores sin permiso de portapapeles: se copia desde un campo de texto temporal.
      const campo = el("textarea", { readonly: "", class: "copia-oculta" });
      campo.value = texto;
      document.body.appendChild(campo);
      campo.select();
      document.execCommand("copy");
      campo.remove();
    }
    const aviso = document.getElementById("aviso-copiado");
    aviso.hidden = false;
    setTimeout(() => { aviso.hidden = true; }, 2000);
  }

  function armarImprimible() {
    const porMes = new Map();
    for (const p of elegidasOrdenadas()) {
      const mes = p.inicio.slice(0, 7);
      if (!porMes.has(mes)) porMes.set(mes, []);
      porMes.get(mes).push(p);
    }
    const hojas = [...porMes].map(([mes, elegidas]) => {
      const [anio, numeroMes] = mes.split("-").map(Number);
      const primero = `${mes}-01`;
      const porDia = new Map();
      for (const p of elegidas) {
        const dia = p.inicio.slice(0, 10);
        if (!porDia.has(dia)) porDia.set(dia, []);
        porDia.get(dia).push(p);
      }
      const celdas = [];
      for (let i = 0; i < (diaSemana(primero) + 6) % 7; i++) celdas.push(el("div", { class: "imp-dia imp-fuera" }));
      for (const dia of rango(primero, new Date(Date.UTC(anio, numeroMes, 0)).getUTCDate())) {
        celdas.push(el("div", { class: `imp-dia${porDia.has(dia) ? " imp-con-plan" : ""}` },
          el("span", { class: "imp-numero" }, String(Number(dia.slice(8)))),
          ...(porDia.get(dia) || []).map((p) => {
            const evento = porId.get(p.id);
            return el("p", { class: "imp-evento" },
              el("strong", {}, `${p.entradas ? "🎟️ " : ""}${p.sinHora ? "" : `${p.inicio.slice(11, 16)} `}`), evento.titulo,
              el("small", {}, nombreLugar(evento)));
          })));
      }
      const detalleMes = elegidas.map((p) => {
        const evento = porId.get(p.id);
        const lugar = datos.lugares[evento.lugar] || {};
        return el("li", {},
          el("span", { class: "imp-cuando" }, mayuscula(textoFuncion([p.inicio, p.sinHora])) + (p.entradas ? " · 🎟️ con entradas" : "")),
          el("span", {}, el("strong", {}, evento.titulo), ` · ${[lugar.nombre, lugar.direccion].filter(Boolean).join(", ")}`,
            evento.precioTexto ? ` · ${evento.precioTexto}` : ""));
      });
      return el("section", { class: "imp-hoja" },
        el("header", { class: "imp-cabezal" },
          el("h1", {}, `Mi plan cultural · ${mayuscula(nombreMes(mes))}`),
          el("span", {}, "La Gestoría Cultural")),
        el("div", { class: "imp-semana" }, ...["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"].map((d) => el("span", {}, d))),
        el("div", { class: "imp-grilla" }, ...celdas),
        el("ol", { class: "imp-detalle" }, ...detalleMes));
    });
    document.getElementById("imprimible").replaceChildren(...hojas);
  }

  function imprimir() {
    armarImprimible();
    document.body.classList.add("imprimiendo");
    window.addEventListener("afterprint", () => document.body.classList.remove("imprimiendo"), { once: true });
    window.print();
  }
  window.__armarImprimible = armarImprimible; // para pruebas

  // --- Texto de presentación de cada sección ----------------------------------------------------
  const INTROS = {
    gratis: ["Gratis", "Todo lo que no cuesta un peso. Algunas actividades piden inscripción previa: revisá la fuente."],
    promos: ["Promos", "Eventos con 2x1 o descuentos para socios de clubes, bancos y programas de beneficios, según lo que marca cada ticketera."],
    festivales: ["Festivales", "Festivales, fiestas grandes y noches de tres bandas o más."],
    mapa: ["Mapa", "Dónde pasa lo que estás buscando. Tocá una sala para ver sus eventos."],
    plan: ["Planeá tu mes", "Armá tu propia agenda cultural de Montevideo: tocá un día, sumá lo que te guste y llevalo a tu calendario."],
  };

  // La pestaña del especial no lleva intro: su presentación ya está en el encabezado del especial.
  function dibujarIntro() {
    const intro = document.getElementById("intro");
    const texto = INTROS[estado.seccion];
    intro.hidden = !texto;
    if (!texto) return;
    intro.replaceChildren(el("h2", {}, texto[0]), el("p", {}, texto[1]));
  }

  // --- Controles --------------------------------------------------------------------------------
  function marcarActivo(grupo, atributo, valor) {
    for (const boton of document.querySelectorAll(`#${grupo} button:not(.ver-mas)`)) {
      const activo = (boton.dataset[atributo] ?? null) === valor;
      boton.classList.toggle("activo", activo);
      boton.setAttribute("aria-pressed", String(activo));
    }
  }

  // Quien pidió menos movimiento en su sistema no ve desplazamientos animados.
  const menosMovimiento = window.matchMedia("(prefers-reduced-motion: reduce)");
  const suave = () => (menosMovimiento.matches ? "auto" : "smooth");

  function dibujarSubrubros() {
    const contenedor = document.getElementById("subrubros");
    const categoria = unaCategoria();
    const opciones = datos.subcategorias[categoria];
    contenedor.hidden = !opciones;
    if (!opciones) return;
    const nombre = datos.categorias[categoria];
    const otros = datos.subcategoriasOtros[categoria] || "Otros";
    const botones = [["", `Todo ${nombre.toLowerCase()}`], ...Object.entries(opciones), ["otros", otros]];
    const nota = datos.subcategoriasExperimentales.includes(categoria)
      ? el("p", { class: "nota-experimental" }, "✦ Experimental: el género se deduce solo y a veces le erra.")
      : null;
    contenedor.replaceChildren(...botones.map(([clave, texto]) => el("button", {
      type: "button", "data-sub": clave, class: estado.sub === clave ? "activo" : "", "aria-pressed": String(estado.sub === clave),
    }, texto)), ...(nota ? [nota] : []));
  }

  // "Más" (barra de abajo del celular): despliega Gratis, Promos, Festivales, Especiales y "¿Qué es?".
  const pestanas = document.getElementById("pestanas");
  const SECCIONES_EN_MAS = ["gratis", "promos", "festivales", "especiales", "ferias"];
  function alternarMas(abrir = !pestanas.classList.contains("mas-abierto")) {
    pestanas.classList.toggle("mas-abierto", abrir);
    document.querySelector(".boton-mas").setAttribute("aria-expanded", String(abrir));
  }
  document.addEventListener("click", (e) => {
    if (pestanas.classList.contains("mas-abierto") && !pestanas.contains(e.target)) alternarMas(false);
  });

  // En el celular, con un especial (o las ferias navideñas), su pestaña está en la barra y "Mapa" pasa a "Más".
  const especialEnBarra = () => pestanas.classList.contains("con-especial") && window.matchMedia("(max-width: 860px)").matches;
  function dibujarControles() {
    const enBarra = document.querySelector(".pestana-especial")?.dataset.seccion;
    const enMas = especialEnBarra() ? ["mapa", ...SECCIONES_EN_MAS.filter((s) => s !== enBarra)] : SECCIONES_EN_MAS;
    document.querySelector(".boton-mas").classList.toggle("activa", enMas.includes(estado.seccion));
    for (const boton of document.querySelectorAll(".secciones button[data-seccion]")) {
      const activa = boton.dataset.seccion === estado.seccion;
      boton.classList.toggle("activa", activa);
      boton.setAttribute("aria-pressed", String(activa));
    }
    for (const boton of document.querySelectorAll(".atajos button")) {
      boton.classList.toggle("activo", boton.dataset.periodo === estado.periodo);
      boton.setAttribute("aria-pressed", String(boton.dataset.periodo === estado.periodo));
    }
    for (const boton of document.querySelectorAll(".solo-en button")) {
      const activo = estado.donde.includes(boton.dataset.donde);
      boton.classList.toggle("activo", activo);
      boton.setAttribute("aria-pressed", String(activo));
    }
    for (const boton of document.querySelectorAll("#rubros button:not(.ver-mas)")) {
      // "Todos" se prende sin ningún rubro elegido ("Dónde pasa" va aparte); los demás, si están en la lista.
      const tipo = boton.dataset.etiqueta ? `etiqueta:${boton.dataset.etiqueta}` : `categoria:${boton.dataset.categoria}`;
      const activo = boton.dataset.categoria === "" ? !categoriasElegidas().length : estado.tipos.includes(tipo);
      boton.classList.toggle("activo", activo);
      boton.setAttribute("aria-pressed", String(activo));
    }
    for (const boton of document.querySelectorAll("#excluidos button")) {
      const excluido = estado.excluir.includes(boton.dataset.excluir);
      boton.classList.toggle("excluido", excluido);
      boton.setAttribute("aria-pressed", String(excluido));
    }
    const cuentaExcluir = document.getElementById("cuenta-excluir");
    cuentaExcluir.hidden = !estado.excluir.length;
    cuentaExcluir.textContent = estado.excluir.length;
    marcarActivo("ordenes", "orden", estado.orden);
    marcarActivo("presupuestos", "presupuesto", estado.seccion === "gratis" ? "gratis" : estado.presupuesto);
    marcarActivo("programas", "programa", estado.programa);
    document.getElementById("campo-promos").hidden = estado.seccion !== "promos";
    document.getElementById("sala").value = estado.sala;
    document.getElementById("buscar").value = estado.texto;
    dibujarSubrubros();
  }

  function dibujarContenido() {
    const s = estado.seccion;
    if (s === "plan") dibujarPlan();
    else {
      dibujarMiPlan();
      if (s === "mapa") {
        dibujarMapa().catch(() => { document.getElementById("mapa").textContent = "No se pudo cargar el mapa."; });
      } else if (s === "especiales") {
        dibujarEspeciales();
      } else if (s === "ferias") {
        dibujarFerias();
      } else {
        dibujarCarriles();
      }
    }
  }

  function dibujar() {
    const enMapa = estado.seccion === "mapa";
    const enPlan = estado.seccion === "plan";
    const enEspeciales = estado.seccion === "especiales" || estado.seccion === "ferias";
    dibujarControles();
    dibujarIntro();
    dibujarActivos();
    // En el plan, el mes se elige en el calendario grande; el chico del costado sobra.
    document.getElementById("campo-fecha").hidden = enPlan;
    // El orden es el de la lista de eventos por día: en el mapa y en el plan no aplica.
    document.getElementById("campo-orden").hidden = enMapa || enPlan;
    if (!enPlan) dibujarCalendario();
    document.getElementById("bienvenida").hidden = bienvenidaVista || estado.seccion !== "agenda";
    document.getElementById("mapa").hidden = !enMapa;
    document.getElementById("mapa-leyenda").hidden = !enMapa;
    document.getElementById("plan").hidden = !enPlan;
    // La pestaña "Especiales" puede estar apagada (sin su sección en la página).
    const seccionEspeciales = document.getElementById("especiales");
    if (seccionEspeciales) seccionEspeciales.hidden = estado.seccion !== "especiales";
    const seccionFerias = document.getElementById("ferias");
    if (seccionFerias) seccionFerias.hidden = estado.seccion !== "ferias";
    // Los especiales tienen sus propias fechas: los filtros no se aplican y el panel se esconde.
    document.querySelector(".principal").classList.toggle("sin-filtros", enEspeciales);
    // En el plan, el mes se elige en su calendario: los atajos de fecha (Hoy, Mañana…) no aplican.
    document.querySelector(".principal").classList.toggle("en-plan", enPlan);
    document.getElementById("carriles").hidden = enMapa || enPlan || enEspeciales;
    document.getElementById("vacio").hidden = true;
    dibujarContenido();
    // El botón del pie del panel dice cuántos eventos quedan con estos filtros.
    const cantidad = document.querySelector("#resumen strong")?.textContent;
    document.querySelector(".ver-eventos").textContent = cantidad ? `Ver ${cantidad} eventos` : "Ver los eventos";
  }

  // --- Panel de filtros del celular: se abre desde la izquierda, como un diálogo -------------------
  const panelFiltros = document.getElementById("filtros");
  const velo = document.getElementById("velo");
  const botonFiltros = document.querySelector("[data-abrir-filtros]");
  const fondo = () => [document.querySelector(".cabezal"), document.getElementById("resultados"), document.querySelector(".pie-pagina")];

  function abrirFiltros() {
    panelFiltros.classList.add("abierto");
    panelFiltros.setAttribute("role", "dialog");
    panelFiltros.setAttribute("aria-modal", "true");
    velo.hidden = false;
    document.body.classList.add("filtros-abiertos");
    // Lo de atrás queda inerte: ni el teclado ni el lector de pantalla salen del panel.
    for (const parte of fondo()) parte?.setAttribute("inert", "");
    botonFiltros.setAttribute("aria-expanded", "true");
    panelFiltros.querySelector(".cerrar-filtros").focus();
  }

  function cerrarFiltros(devolverFoco = true) {
    if (!panelFiltros.classList.contains("abierto")) return;
    panelFiltros.classList.remove("abierto");
    panelFiltros.removeAttribute("role");
    panelFiltros.removeAttribute("aria-modal");
    velo.hidden = true;
    document.body.classList.remove("filtros-abiertos");
    for (const parte of fondo()) parte?.removeAttribute("inert");
    botonFiltros.setAttribute("aria-expanded", "false");
    if (devolverFoco) botonFiltros.focus();
  }

  velo.addEventListener("click", () => cerrarFiltros());
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    if (pestanas.classList.contains("mas-abierto")) {
      alternarMas(false);
      document.querySelector(".boton-mas").focus();
    } else cerrarFiltros();
  });

  function cambiar(cambios) {
    estado = { ...estado, ...cambios };
    if ("excluir" in cambios) guardarExcluir();
    dibujar();
  }

  // Delegación de clics: cada botón dice qué cambia con sus data-atributos.
  document.addEventListener("click", (evento) => {
    const boton = evento.target.closest("button");
    if (!boton || boton.disabled) return;
    const d = boton.dataset;
    if ("cerrarBienvenida" in d) cerrarBienvenida();
    else if (d.plegarCarril) {
      const seccion = boton.closest(".carril");
      const plegado = seccion.classList.toggle("plegado");
      if (plegado) carrilesPlegados.add(d.plegarCarril);
      else carrilesPlegados.delete(d.plegarCarril);
      boton.setAttribute("aria-expanded", String(!plegado));
    } else if (d.compartir) {
      const [id, inicio] = d.compartir.split("|");
      compartir(id, inicio);
    } else if ("verTodos" in d) {
      boton.closest(".carril").classList.remove("recortado");
      boton.remove();
    } else if ("masSecciones" in d) {
      alternarMas();
    } else if ("verMas" in d) {
      // "Más tipos" / "Más programas": muestra u oculta los botones plegados.
      const lista = boton.parentElement;
      const abierta = lista.classList.toggle("abierta");
      boton.setAttribute("aria-expanded", String(abierta));
      boton.textContent = abierta ? "Menos" : boton.dataset.textoMas;
    } else if ("abrirFiltros" in d) abrirFiltros();
    else if ("cerrarFiltros" in d) cerrarFiltros();
    else if (d.borrar) cambiar(borrar(d.borrar));
    else if (d.excluir) {
      const ya = estado.excluir.includes(d.excluir);
      cambiar({ excluir: ya ? estado.excluir.filter((c) => c !== d.excluir) : [...estado.excluir, d.excluir] });
    }
    else if (d.desplazar) {
      const pista = boton.closest(".carril").querySelector(".carril-pista");
      pista.scrollBy({ left: Number(d.desplazar) * pista.clientWidth * 0.9, behavior: suave() });
    } else if (d.agregarFuncion) {
      const [id, inicio] = d.agregarFuncion.split("|");
      alternarPlan(id, inicio);
      for (const otro of document.querySelectorAll(`[data-agregar-funcion="${CSS.escape(d.agregarFuncion)}"]`)) marcarBotonPlan(otro, id, inicio);
      dibujarMiPlan();
    } else if (d.plan) {
      const [id, inicio] = d.plan.split("|");
      alternarPlan(id, inicio);
      dibujarPlan();
    } else if (d.verPlanDia) {
      abrirDetallePlan(d.verPlanDia);
    } else if ("cerrarDetalle" in d) {
      diaDetalle = null;
      dibujarDetallePlan();
    } else if (d.entradas) {
      const elegida = plan.get(d.entradas);
      if (elegida) {
        elegida.entradas = !elegida.entradas;
        guardarPlan();
        const enDetalle = Boolean(boton.closest("#pc-detalle"));
        dibujarContenido();
        // Al redibujar se pierde el foco: vuelve al mismo botón, para seguir con el teclado.
        const nuevo = document.querySelector(`${enDetalle ? "#pc-detalle" : "#mi-plan-lista"} [data-entradas="${CSS.escape(d.entradas)}"]`);
        nuevo?.focus();
        if (nuevo) mostrarGlobito(nuevo, elegida.entradas ? "🎟️ Tengo entradas" : "Sin entradas todavía");
      }
    } else if (d.quitar) {
      plan.delete(d.quitar);
      guardarPlan();
      dibujarContenido();
    } else if ("vaciarPlan" in d) {
      if (window.confirm("¿Vaciar todo tu plan?")) {
        plan.clear();
        guardarPlan();
        dibujarContenido();
      }
    } else if (d.verDia) irAlDia(d.verDia); else if ("volverCalendario" in d) {
      document.querySelector(".plan-cal").scrollIntoView({ behavior: suave(), block: "start" });
    } else if (d.planMes) cambiar({ planMes: sumarMeses(estado.planMes, Number(d.planMes)) });
    else if (d.exportar === "ics") descargarIcs();
    else if (d.exportar === "google") abrirEnGoogle();
    else if (d.exportar === "imprimir") imprimir();
    else if (d.exportar === "copiar") copiarTexto();
    else if (d.seccion) {
      alternarMas(false);
      const cambios = { seccion: d.seccion };
      if (d.seccion !== "promos") cambios.programa = "";
      cambiar(cambios);
    } else if (d.periodo) cambiar({ periodo: d.periodo, dia: null });
    else if (d.dia) {
      const mismo = estado.periodo === "dia" && estado.dia === d.dia;
      cambiar(mismo ? { periodo: "todo", dia: null } : { periodo: "dia", dia: d.dia });
    } else if (d.mes) cambiar({ mes: sumarMeses(estado.mes, Number(d.mes)) });
    else if (d.donde) {
      // Cada tipo de lugar se prende y se apaga solo; se pueden combinar (bares y salas chicas).
      cambiar({ donde: estado.donde.includes(d.donde) ? estado.donde.filter((c) => c !== d.donde) : [...estado.donde, d.donde] });
    } else if ("categoria" in d || d.etiqueta) {
      // Cada tipo se prende y se apaga solo (se pueden combinar); "Todos" apaga los rubros, no el "Solo en".
      if (d.categoria === "") cambiar({ tipos: estado.tipos.filter((t) => t.startsWith("etiqueta:")), sub: "" });
      else {
        const tipo = d.etiqueta ? `etiqueta:${d.etiqueta}` : `categoria:${d.categoria}`;
        const tipos = estado.tipos.includes(tipo) ? estado.tipos.filter((t) => t !== tipo) : [...estado.tipos, tipo];
        // Sumar o sacar una etiqueta (Bares) no cambia el rubro: el género elegido sigue.
        cambiar({ tipos, sub: d.etiqueta ? estado.sub : "" });
      }
    }
    else if ("sub" in d) cambiar({ sub: d.sub });
    else if ("presupuesto" in d) {
      const salirDeGratis = estado.seccion === "gratis" && d.presupuesto !== "gratis";
      cambiar({ presupuesto: d.presupuesto, seccion: salirDeGratis ? "agenda" : estado.seccion });
    } else if ("programa" in d) cambiar({ programa: d.programa });
    else if ("orden" in d && d.orden in ORDENES) {
      try { localStorage.setItem(CLAVE_ORDEN, d.orden); } catch (_) { /* idem */ }
      cambiar({ orden: d.orden });
    }
    else if (d.sala) cambiar({ sala: d.sala, seccion: estado.seccion === "mapa" ? "agenda" : estado.seccion });
    // El ciclo de una tarjeta filtra la agenda por ese ciclo (con todas sus fechas).
    else if (d.ciclo) cambiar({ ciclo: d.ciclo, periodo: "todo", dia: null, seccion: ["mapa", "plan"].includes(estado.seccion) ? "agenda" : estado.seccion });
  });
  document.getElementById("sala").addEventListener("change", (e) => cambiar({ sala: e.target.value }));
  // En la compu, el número del día abre lo elegido y "N opciones" lleva a las opciones. En el celular los botones
  // quedan chicos: toda la celda es un solo toque. Con algo elegido abre "Tu plan del día" (que también lleva a
  // las opciones); sin nada elegido, va directo a las opciones.
  document.getElementById("pc-grilla").addEventListener("click", (e) => {
    const celda = e.target.closest(".pc-dia");
    if (!celda || celda.classList.contains("pasado") || celda.classList.contains("fuera")) return;
    const conPlan = celda.querySelector("[data-ver-plan-dia]");
    if (angosta.matches || !e.target.closest("button")) {
      if (conPlan) abrirDetallePlan(conPlan.dataset.verPlanDia);
      else if (celda.querySelector("[data-ver-dia]")) irAlDia(celda.querySelector("[data-ver-dia]").dataset.verDia);
      else return;
      e.stopPropagation(); // ya se resolvió acá: que no lo tome también el manejador general
    }
  });

  // La búsqueda redibuja al dejar de tipear, para no rearmar los carriles con cada letra.
  let esperaBusqueda = null;
  document.getElementById("buscar").addEventListener("input", (e) => {
    estado.texto = e.target.value;
    clearTimeout(esperaBusqueda);
    esperaBusqueda = setTimeout(() => {
      dibujarActivos();
      if (estado.seccion !== "plan") dibujarCalendario();
      dibujarContenido();
    }, 200);
  });

  // En el celular, calendario y filtros arrancan plegados; en pantallas grandes, siempre abiertos.
  const angosta = window.matchMedia("(max-width: 860px)");
  const ajustarPlegables = () => {
    // Los filtros van siempre desplegados: en el celular viven en el panel lateral, que ya se abre y se cierra.
    for (const plegable of document.querySelectorAll(".plegable")) plegable.open = true;
    if (!angosta.matches) cerrarFiltros(false);
  };
  angosta.addEventListener("change", ajustarPlegables);
  ajustarPlegables();

  // Un recorrido que llegó por enlace (#recorrido=…): se suma al plan y se abre.
  cargarRecorridoCompartido();
  abrirEspecialPorEnlace();
  dibujar();
})();
