// Aviso para salir del navegador de Instagram (o de Facebook): más de la mitad de las visitas llegan desde ahí, y ese
// navegador es poco confiable para sacar entradas y guarda el plan aparte (no en Safari ni en Chrome), así que lo armado
// se pierde. No se puede forzar la salida: en el iPhone Instagram bloquea todos los trucos (x-safari-https:// incluido)
// y solo sale con su menú •••; en Android, un enlace intent:// abre Chrome. Así que se recomienda, sin redirigir solo:
// - un aviso arriba al entrar (se puede cerrar; no vuelve en esa sesión);
// - una hoja abajo la primera vez que se suma algo al plan, y antes del primer enlace afuera (entradas, la fuente).
// La dirección de la página lleva el plan (?plan=…, lo lee app.js): al abrirla en Safari o Chrome, el plan llega armado.
// Cuenta en GoatCounter (anónimo, sin cookies) las visitas desde estos navegadores y los botones del aviso.
(function () {
  "use strict";

  const ua = navigator.userAgent || "";
  const app = /Instagram/i.test(ua) ? "Instagram" : /FBAN|FBAV|FB_IAB/.test(ua) ? "Facebook" : "";
  if (!app) return;
  const android = /Android/i.test(ua);
  const sistema = android ? "android" : "iphone";

  function contar(que) {
    let intentos = 0;
    const probar = () => {
      try {
        if (window.goatcounter?.count) {
          window.goatcounter.count({ path: `navegador/${que}`, title: `Navegador: ${que}`, event: true });
          return;
        }
      } catch (_) { return; }
      if (++intentos < 20) setTimeout(probar, 500); // el contador carga async
    };
    probar();
  }
  contar(`${app.toLowerCase()}-${sistema}`);

  const sesion = {
    get(clave) { try { return sessionStorage.getItem(`lgc-nav-${clave}`); } catch (_) { return null; } },
    set(clave) { try { sessionStorage.setItem(`lgc-nav-${clave}`, "1"); } catch (_) { /* nada */ } },
  };

  // La dirección del sitio (sin https://) con el plan adentro, para llevarlo al otro navegador.
  function enlace() {
    let plan = [];
    try { plan = JSON.parse(localStorage.getItem("lgc-plan") || "[]"); } catch (_) { /* sin plan */ }
    const params = new URLSearchParams(location.search);
    params.delete("plan");
    if (Array.isArray(plan) && plan.length) params.set("plan", JSON.stringify(plan));
    const query = params.toString();
    return `${location.host}${location.pathname}${query ? `?${query}` : ""}`;
  }
  const enChrome = () => `intent://${enlace()}#Intent;scheme=https;package=com.android.chrome;end`;

  function el(etiqueta, atributos = {}, ...hijos) {
    const nodo = document.createElement(etiqueta);
    for (const [clave, valor] of Object.entries(atributos)) nodo.setAttribute(clave, valor);
    nodo.append(...hijos.filter(Boolean));
    return nodo;
  }

  const comoSalir = () => android
    ? `Tocá ⋮ arriba a la derecha y elegí «Abrir en Chrome», o usá el botón.`
    : `Tocá ••• arriba a la derecha y elegí «Abrir en el navegador externo».`;

  // La ✕ de arriba a la derecha, para cerrar el aviso o la hoja.
  const cruz = () => el("button", { type: "button", class: "nav-ig-x", "aria-label": "Cerrar" }, "✕");

  // En Android, un botón que abre Chrome directo (en el iPhone no hay forma: solo el menú de Instagram).
  function botones(extra) {
    const fila = el("div", { class: "nav-ig-botones" });
    if (android) {
      const abrir = el("a", { class: "nav-ig-principal", href: enChrome() }, "Abrir en Chrome");
      abrir.addEventListener("click", () => { abrir.href = enChrome(); contar("abrio-chrome"); });
      fila.append(abrir);
    }
    if (extra) fila.append(extra);
    return fila.children.length ? fila : null;
  }

  // El aviso de arriba, al entrar.
  function aviso() {
    if (sesion.get("cerrado")) return;
    const cerrar = cruz();
    const caja = el("aside", { class: "nav-ig", role: "note", "aria-label": `Estás en el navegador de ${app}` }, cerrar,
      el("p", {}, el("strong", {}, `¡Hola! Estás en el navegador de ${app}. `),
        "Para una mejor experiencia (y poder guardar tu plan, gestionar entradas, etc.), te recomendamos abrir La Gestoría en Chrome, Safari o tu navegador de preferencia. ",
        el("span", { class: "nav-ig-como" }, comoSalir())),
      botones());
    cerrar.addEventListener("click", () => { caja.remove(); sesion.set("cerrado"); contar("cerro-aviso"); });
    document.body.prepend(caja);
  }

  // La hoja de abajo, en los momentos que importan. seguir: el enlace que se iba a abrir (para "Seguir acá igual").
  let hoja = null;
  function mostrarHoja(titulo, seguir) {
    hoja?.remove();
    const cerrar = cruz();
    const igual = seguir ? el("a", { class: "nav-ig-seguir", href: seguir, target: "_blank", rel: "noopener" }, "Seguir acá igual") : null;
    hoja = el("aside", { class: "nav-ig nav-ig-hoja", role: "dialog", "aria-label": titulo }, cerrar,
      el("p", {}, el("strong", {}, `Ojo: ${titulo.charAt(0).toLowerCase()}${titulo.slice(1)}`), " ", comoSalir()), botones(igual));
    for (const boton of [cerrar, igual]) boton?.addEventListener("click", () => { hoja?.remove(); hoja = null; });
    document.body.append(hoja);
  }

  // El plan va siempre en la dirección de esta página (?plan=…): así, al tocar «Abrir en el navegador externo», Safari
  // abre la página con el plan adentro y app.js lo suma allá. Se actualiza al cargar y después de cada toque.
  function planEnLaDireccion() {
    try {
      const nueva = `${location.protocol}//${enlace()}${location.hash}`;
      if (nueva !== location.href) history.replaceState(history.state, "", nueva);
    } catch (_) { /* nada */ }
  }
  addEventListener("load", () => setTimeout(planEnLaDireccion, 100)); // después de que app.js lea y limpie ?plan=
  document.addEventListener("click", () => setTimeout(planEnLaDireccion, 100));

  const afuera = /^https?:\/\//i;
  const sinAviso = /(^|\.)(instagram\.com|facebook\.com|google\.com|openstreetmap\.(org|de)|goatcounter\.com)$/i;
  document.addEventListener("click", (e) => {
    const boton = e.target.closest?.(".agregar-plan");
    if (boton && !sesion.get("hoja-plan") && !boton.classList.contains("en-plan")) {
      sesion.set("hoja-plan");
      setTimeout(() => mostrarHoja(`Tu plan queda guardado solo en el navegador de ${app}.`), 600);
      return;
    }
    const a = e.target.closest?.("a[href]");
    if (!a || a.closest(".nav-ig") || !afuera.test(a.href) || sesion.get("hoja-enlace")) return;
    let host = "";
    try { host = new URL(a.href).hostname; } catch (_) { return; }
    if (host === location.hostname || sinAviso.test(host)) return;
    e.preventDefault();
    sesion.set("hoja-enlace");
    mostrarHoja(`Para sacar entradas, mejor en ${android ? "Chrome" : "Safari"}.`, a.href);
  }, true);

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", aviso);
  else aviso();
})();
