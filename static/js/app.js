/* Interacciones generales. Sin dependencias (HTMX se carga aparte).
   Nada de JS en línea: todo se engancha por atributos data-* (CSP estricta). */
(function () {
  "use strict";
  var gettext = function (s) { return window.gettext ? window.gettext(s) : s; };

  /* ---------- Avisos (toasts) ---------- */
  function cerrarAviso(el) { if (el && el.parentNode) el.parentNode.removeChild(el); }

  function programarCierre(el) {
    if (el.dataset.programado) return;
    el.dataset.programado = "1";
    var ms = el.classList.contains("toast-error") || el.classList.contains("toast-warning") ? 9000 : 5000;
    setTimeout(function () { cerrarAviso(el); }, ms);
  }

  function avisar(texto, tipo) {
    var cont = document.getElementById("avisos");
    if (!cont) return;
    var el = document.createElement("div");
    el.className = "toast toast-" + (tipo || "info");
    el.setAttribute("role", tipo === "error" ? "alert" : "status");
    var span = document.createElement("span");
    span.textContent = texto;
    var btn = document.createElement("button");
    btn.type = "button";
    btn.setAttribute("aria-label", "Cerrar aviso");
    btn.dataset.cerrarAviso = "";
    btn.textContent = "✕";
    el.appendChild(span);
    el.appendChild(btn);
    cont.appendChild(el);
    programarCierre(el);
  }
  window.estudioAvisar = avisar;

  function iniciarAvisos(raiz) {
    (raiz || document).querySelectorAll(".toast").forEach(programarCierre);
  }

  /* ---------- Diálogo de confirmación ---------- */
  var dialogo, textoDialogo, botonSi, alConfirmar = null;

  function prepararDialogo() {
    dialogo = document.getElementById("dialogo-confirmar");
    if (!dialogo) return;
    textoDialogo = dialogo.querySelector("[data-texto]");
    botonSi = dialogo.querySelector("[data-si]");
    botonSi.addEventListener("click", function () {
      dialogo.close();
      if (alConfirmar) { var f = alConfirmar; alConfirmar = null; f(); }
    });
    dialogo.addEventListener("close", function () { alConfirmar = null; });
  }

  function confirmar(texto, etiquetaSi, accion) {
    if (!dialogo) { if (window.confirm(texto)) accion(); return; }
    textoDialogo.textContent = texto;
    botonSi.textContent = etiquetaSi || gettext("Sí, continuar");
    alConfirmar = accion;
    dialogo.showModal();
    botonSi.focus();
  }

  document.addEventListener("submit", function (e) {
    var form = e.target;
    var emisor = e.submitter;
    var texto = (emisor && emisor.dataset.confirmar) || form.dataset.confirmar;
    if (!texto || form.dataset.confirmado === "1") return;
    e.preventDefault();
    confirmar(texto, (emisor && emisor.dataset.confirmarSi) || form.dataset.confirmarSi, function () {
      form.dataset.confirmado = "1";
      if (emisor && emisor.name) {
        var oculto = document.createElement("input");
        oculto.type = "hidden"; oculto.name = emisor.name; oculto.value = emisor.value;
        form.appendChild(oculto);
      }
      if (form.requestSubmit && !emisor) form.requestSubmit(); else form.submit();
    });
  }, true);

  // hx-confirm de HTMX usa el mismo diálogo en vez de window.confirm
  document.addEventListener("htmx:confirm", function (e) {
    if (!e.detail.question) return;
    e.preventDefault();
    var el = e.detail.elt;
    confirmar(e.detail.question, el.dataset.confirmarSi, function () { e.detail.issueRequest(true); });
  });

  /* ---------- Clics delegados ---------- */
  document.addEventListener("click", function (e) {
    var t = e.target.closest("[data-cerrar-aviso],[data-copiar],[data-abrir],[data-cerrar],[data-imprimir]");
    if (!t) return;

    if (t.hasAttribute("data-cerrar-aviso")) { cerrarAviso(t.closest(".toast")); return; }

    if (t.hasAttribute("data-copiar")) {
      e.preventDefault();
      var objetivo = t.dataset.copiar ? document.querySelector(t.dataset.copiar) : null;
      var texto = t.dataset.copiarTexto || (objetivo ? (objetivo.value !== undefined && objetivo.tagName !== "DIV" ? objetivo.value : objetivo.innerText) : "");
      copiar(texto).then(function () {
        avisar(t.dataset.copiado || "Copiado al portapapeles.", "success");
        t.dispatchEvent(new CustomEvent("estudio:copiado", { bubbles: true }));
      }, function () { avisar(gettext("No se pudo copiar. Selecciona el texto y cópialo a mano."), "error"); });
      return;
    }

    if (t.hasAttribute("data-abrir")) {
      var d = document.getElementById(t.dataset.abrir);
      if (d && d.showModal) { e.preventDefault(); d.showModal(); }
      return;
    }
    if (t.hasAttribute("data-cerrar")) {
      var dlg = t.closest("dialog");
      if (dlg) { e.preventDefault(); dlg.close(); }
      return;
    }
    if (t.hasAttribute("data-imprimir")) { e.preventDefault(); window.print(); }
  });

  // Cerrar diálogos al pulsar fuera
  document.addEventListener("click", function (e) {
    if (e.target.tagName === "DIALOG" && e.target.open) e.target.close();
  });

  function copiar(texto) {
    if (navigator.clipboard && window.isSecureContext) return navigator.clipboard.writeText(texto);
    return new Promise(function (ok, ko) {
      var ta = document.createElement("textarea");
      ta.value = texto; ta.setAttribute("readonly", ""); ta.style.position = "fixed"; ta.style.opacity = "0";
      document.body.appendChild(ta); ta.select();
      try { document.execCommand("copy") ? ok() : ko(); } catch (err) { ko(err); }
      document.body.removeChild(ta);
    });
  }
  window.estudioCopiar = copiar;


  /* ---------- Selector de cliente (autocompletado) ---------- */
  document.addEventListener("click", function (e) {
    var elegir = e.target.closest("[data-elegir-cliente]");
    var cambiar = e.target.closest("[data-cambiar-cliente]");
    if (!elegir && !cambiar) return;
    var caja = (elegir || cambiar).closest("[data-selector-cliente]");
    if (!caja) return;
    var oculto = caja.querySelector('input[type="hidden"][name="cliente"]');
    var elegido = caja.querySelector("[data-cliente-elegido]");
    var buscador = caja.querySelector("[data-buscador-cliente]");
    var nuevo = caja.querySelector("[data-nuevo-cliente]");
    var resultados = caja.querySelector(".resultados-busqueda");
    if (elegir) {
      oculto.value = elegir.dataset.id;
      elegido.querySelector("[data-nombre]").textContent = elegir.dataset.nombre;
      var ini = elegido.querySelector("[data-iniciales]");
      if (ini) ini.textContent = elegir.dataset.nombre.split(/\s+/).slice(0, 2).map(function (p) { return p.charAt(0); }).join("").toUpperCase();
      elegido.classList.remove("oculto");
      buscador.classList.add("oculto");
      if (nuevo) { nuevo.classList.add("oculto"); nuevo.open = false; }
      if (resultados) resultados.innerHTML = "";
    } else {
      oculto.value = "";
      elegido.classList.add("oculto");
      buscador.classList.remove("oculto");
      if (nuevo) nuevo.classList.remove("oculto");
      var campo = buscador.querySelector("input");
      if (campo) { campo.value = ""; campo.focus(); }
    }
    oculto.dispatchEvent(new Event("change", { bubbles: true }));
  });

  /* ---------- Duración automática según el tipo de cita ---------- */
  document.addEventListener("change", function (e) {
    if (!e.target.matches('[data-formulario-cita] select[name="tipo"]')) return;
    var datos = document.getElementById("duraciones-tipo");
    var duracion = e.target.form.querySelector('input[name="duracion"]');
    if (!datos || !duracion) return;
    try {
      var mapa = JSON.parse(datos.textContent);
      if (mapa[e.target.value]) duracion.value = mapa[e.target.value];
    } catch (err) { /* sin datos */ }
  });

  /* ---------- Rellenar un campo con un ejemplo / enlaces con texto editable ---------- */
  document.addEventListener("click", function (e) {
    var r = e.target.closest("[data-rellenar]");
    if (r) {
      var campo = document.querySelector(r.dataset.rellenar);
      if (campo) { campo.value = r.dataset.texto; campo.focus(); if (campo.form && campo.form.requestSubmit) campo.form.requestSubmit(); }
      return;
    }
    var enlace = e.target.closest("a[data-texto-desde][data-base]");
    if (enlace) {
      var area = document.querySelector(enlace.dataset.textoDesde);
      if (area) enlace.href = enlace.dataset.base + encodeURIComponent(area.value);
    }
  });

  /* ---------- Autoenvío de filtros ---------- */
  document.addEventListener("change", function (e) {
    var el = e.target.closest("[data-autoenviar]");
    if (el && el.form) { if (el.form.requestSubmit) el.form.requestSubmit(); else el.form.submit(); }
  });

  /* ---------- Atajos de teclado (escritorio) ---------- */
  var atajos = { "/": "buscar", "n": "nueva-cita", "c": "nuevo-cliente", "m": "mensajes", "a": "agenda", "h": "inicio", "?": "ayuda" };
  document.addEventListener("keydown", function (e) {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    var el = document.activeElement;
    if (el && (el.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName))) return;
    if (document.querySelector("dialog[open]")) return;
    var accion = atajos[e.key];
    if (!accion) return;
    if (accion === "ayuda") { var a = document.getElementById("dialogo-ayuda"); if (a) { e.preventDefault(); ocultarTip(); a.showModal(); } return; }
    if (accion === "buscar") {
      var campo = document.querySelector("[data-atajo-buscar]");
      if (campo) { e.preventDefault(); campo.focus(); return; }
    }
    var destino = document.querySelector('[data-atajo="' + accion + '"]');
    if (destino && destino.href) { e.preventDefault(); window.location.href = destino.href; }
  });

  /* ---------- Información sobre herramientas (data-ayuda) ----------
     Explicación corta de un botón al dejar el ratón encima o al llegar con el teclado.
     En pantallas táctiles no se muestra: allí está el panel «Ayuda» (botón ?). */
  var tip = null, tipObjetivo = null, tipPendiente = null, tipTemporizador = null;
  var conRaton = !!(window.matchMedia && window.matchMedia("(hover: hover) and (pointer: fine)").matches);

  function ocultarTip() {
    clearTimeout(tipTemporizador);
    tipPendiente = null;
    if (tip) tip.hidden = true;
    if (tipObjetivo) tipObjetivo.removeAttribute("aria-describedby");
    tipObjetivo = null;
  }

  function mostrarTip(el) {
    tip = tip || document.getElementById("tip");
    if (!tip || !el.dataset.ayuda || !document.body.contains(el)) return;
    tip.textContent = el.dataset.ayuda;
    tip.hidden = false;
    var r = el.getBoundingClientRect(), t = tip.getBoundingClientRect(), m = 8;
    var arriba = r.bottom + m;
    if (arriba + t.height > window.innerHeight - m) arriba = Math.max(m, r.top - t.height - m);
    var izquierda = Math.min(Math.max(m, r.left + r.width / 2 - t.width / 2), window.innerWidth - t.width - m);
    tip.style.top = arriba + "px";
    tip.style.left = izquierda + "px";
    el.setAttribute("aria-describedby", "tip");
    tipObjetivo = el;
  }

  function programarTip(el, ms) {
    ocultarTip();
    tipPendiente = el;
    tipTemporizador = setTimeout(function () { tipPendiente = null; mostrarTip(el); }, ms);
  }

  document.addEventListener("mouseover", function (e) {
    if (!conRaton) return;
    var el = e.target.closest("[data-ayuda]");
    if (el && (el === tipObjetivo || el === tipPendiente)) return;
    if (!el) { if (tipObjetivo || tipPendiente) ocultarTip(); return; }
    programarTip(el, 450);
  });
  document.addEventListener("focusin", function (e) {
    var el = e.target.closest ? e.target.closest("[data-ayuda]") : null;
    if (el && el.matches(":focus-visible")) programarTip(el, 150); else ocultarTip();
  });
  document.addEventListener("focusout", ocultarTip);
  document.addEventListener("scroll", ocultarTip, true);
  document.addEventListener("click", ocultarTip, true);
  document.addEventListener("keydown", function (e) { if (e.key === "Escape") ocultarTip(); });

  // Lectores de pantalla: la misma explicación como descripción accesible
  function describir(raiz) {
    (raiz || document).querySelectorAll("[data-ayuda]:not([aria-description])").forEach(function (el) {
      el.setAttribute("aria-description", el.dataset.ayuda);
    });
  }

  /* ---------- Buscador del tutorial ---------- */
  function normalizar(t) { return (t || "").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, ""); }
  document.addEventListener("input", function (e) {
    var campo = e.target.closest ? e.target.closest("[data-filtrar-ayuda]") : null;
    if (!campo) return;
    var q = normalizar(campo.value.trim());
    var visibles = 0;
    document.querySelectorAll("[data-ayuda-item]").forEach(function (el) {
      var coincide = !q || normalizar(el.dataset.texto || el.textContent).indexOf(q) !== -1;
      el.classList.toggle("no-coincide", !coincide);
      if (coincide) visibles++;
      if (el.tagName === "DETAILS") el.open = !!q && coincide;
    });
    var vacio = document.querySelector("[data-ayuda-sin-resultados]");
    if (vacio) vacio.hidden = visibles > 0;
  });

  // Enlaces a una pantalla de la referencia: abren su desplegable
  function abrirReferencia(id) {
    var d = id ? document.getElementById(id) : null;
    if (d && d.tagName === "DETAILS") d.open = true;
  }
  document.addEventListener("click", function (e) {
    var enlace = e.target.closest("a[data-abrir-referencia]");
    if (enlace) abrirReferencia(enlace.hash.slice(1));
  });
  window.addEventListener("hashchange", function () { abrirReferencia(location.hash.slice(1)); });

  /* ---------- HTMX ---------- */
  document.addEventListener("htmx:responseError", function (e) {
    var s = e.detail.xhr ? e.detail.xhr.status : 0;
    if (s === 429) avisar("Demasiadas peticiones seguidas. Espera un momento.", "error");
    else if (s === 403) avisar("No tienes permiso para hacer eso.", "error");
    else if (s !== 401) avisar("Algo ha fallado. Vuelve a intentarlo.", "error");
  });
  document.addEventListener("htmx:sendError", function () { avisar(gettext("Sin conexión. Revisa tu red e inténtalo otra vez."), "error"); });
  document.addEventListener("htmx:afterSwap", function (e) { iniciarAvisos(e.detail.target); describir(e.detail.target); ocultarTip(); });
  // Avisos enviados por el servidor en la cabecera HX-Trigger: {"aviso": {"texto": "...", "tipo": "success"}}
  document.addEventListener("aviso", function (e) { if (e.detail && e.detail.texto) avisar(e.detail.texto, e.detail.tipo); });

  /* ---------- Notificaciones push ---------- */
  var pushClave = document.body.dataset.pushClave || "";
  var pushUrl = document.body.dataset.pushUrl || "";

  function pushSoportado() {
    return "serviceWorker" in navigator && "PushManager" in window && "Notification" in window && !!document.body.dataset.sw;
  }
  function esIOSSinInstalar() {
    var ios = /iPad|iPhone|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
    var instalada = window.navigator.standalone === true || (window.matchMedia && window.matchMedia("(display-mode: standalone)").matches);
    return ios && !instalada;
  }
  function bytesDeClave(b64) {
    var relleno = "=".repeat((4 - (b64.length % 4)) % 4);
    var bruto = atob((b64 + relleno).replace(/-/g, "+").replace(/_/g, "/"));
    var salida = new Uint8Array(bruto.length);
    for (var i = 0; i < bruto.length; i++) salida[i] = bruto.charCodeAt(i);
    return salida;
  }
  function claveDe(sus) {
    try {
      var k = sus.options && sus.options.applicationServerKey;
      if (!k) return "";
      return btoa(String.fromCharCode.apply(null, new Uint8Array(k))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
    } catch (err) { return ""; }
  }
  function csrf() {
    try { return JSON.parse(document.body.getAttribute("hx-headers") || "{}")["X-CSRFToken"] || ""; } catch (err) { return ""; }
  }
  function postJSON(url, datos) {
    return fetch(url, {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrf() },
      body: JSON.stringify(datos || {})
    }).then(function (r) { if (!r.ok) throw new Error(String(r.status)); return r.json(); });
  }
  function urlPush(nombre) { return pushUrl.replace(/suscribir\/$/, nombre + "/"); }
  function registroSW() {
    return navigator.serviceWorker.register(document.body.dataset.sw, { scope: "/" }).then(function () { return navigator.serviceWorker.ready; });
  }
  function suscripcionActual() { return registroSW().then(function (reg) { return reg.pushManager.getSubscription(); }); }
  function recordarSincronizada() { try { localStorage.setItem("push-sincronizada", String(Date.now())); } catch (err) { /* sin almacenamiento */ } }
  function sincronizadaHace() { try { return Date.now() - Number(localStorage.getItem("push-sincronizada") || 0); } catch (err) { return Infinity; } }

  function suscribirse() {
    return registroSW().then(function (reg) {
      return reg.pushManager.getSubscription().then(function (sus) {
        // Si el servidor cambió de clave (p. ej. nueva SECRET_KEY), la suscripción vieja ya no sirve.
        if (sus && claveDe(sus) && claveDe(sus) !== pushClave) return sus.unsubscribe().then(function () { return null; });
        return sus;
      }).then(function (sus) {
        return sus || reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: bytesDeClave(pushClave) });
      });
    }).then(function (sus) {
      return postJSON(pushUrl, sus.toJSON()).then(function () { recordarSincronizada(); return sus; });
    });
  }

  // En cada carga, sin molestar: si el permiso está concedido, la suscripción del navegador y la del
  // servidor siguen al día (clave nueva, base de datos restaurada, otra usuaria en el mismo móvil…).
  function mantenerPush() {
    if (!pushClave || !pushUrl || !pushSoportado() || Notification.permission !== "granted") return;
    suscripcionActual().then(function (sus) {
      if (sus && (claveDe(sus) !== pushClave || sincronizadaHace() > 864e5)) return suscribirse();
    }).catch(function () { /* se reintenta en la próxima carga */ });
  }

  function estadoPush() {
    if (!pushClave) return Promise.resolve("sin-clave");
    if (!pushSoportado()) return Promise.resolve(esIOSSinInstalar() ? "ios" : "no-soportado");
    if (Notification.permission === "denied") return Promise.resolve("bloqueado");
    return suscripcionActual().then(function (sus) {
      return sus && Notification.permission === "granted" && claveDe(sus) === pushClave ? "activo" : "inactivo";
    }).catch(function () { return "inactivo"; });
  }
  function pintarPush(panel, estado) {
    panel.querySelectorAll("[data-push-mensaje]").forEach(function (p) { p.hidden = p.dataset.pushMensaje !== estado; });
    panel.querySelector("[data-push-activar]").hidden = !(estado === "inactivo" || estado === "error");
    panel.querySelector("[data-push-probar]").hidden = estado !== "activo";
    panel.querySelector("[data-push-desactivar]").hidden = estado !== "activo";
  }
  function iniciarPanelPush() {
    var panel = document.querySelector("[data-push-panel]");
    if (!panel) return;
    function refrescar() { return estadoPush().then(function (estado) { pintarPush(panel, estado); }); }
    panel.querySelector("[data-push-activar]").addEventListener("click", function (ev) {
      var boton = ev.currentTarget;
      boton.disabled = true;
      Notification.requestPermission().then(function (permiso) {
        if (permiso !== "granted") return refrescar();
        return suscribirse().then(function () {
          avisar(gettext("Avisos activados en este dispositivo."), "success");
          return refrescar();
        });
      }).catch(function () { pintarPush(panel, "error"); }).then(function () { boton.disabled = false; });
    });
    panel.querySelector("[data-push-probar]").addEventListener("click", function () {
      suscripcionActual().then(function (sus) {
        return postJSON(urlPush("probar"), { endpoint: sus ? sus.endpoint : "" });
      }).then(function (r) {
        if (r.enviadas) avisar(gettext("Notificación de prueba enviada."), "success");
        else avisar(gettext("No se pudo enviar. Desactiva y vuelve a activar los avisos."), "error");
      }).catch(function () { avisar(gettext("No se pudo enviar la prueba."), "error"); });
    });
    panel.querySelector("[data-push-desactivar]").addEventListener("click", function () {
      suscripcionActual().then(function (sus) {
        if (!sus) return null;
        return postJSON(urlPush("baja"), { endpoint: sus.endpoint }).catch(function () { return null; })
          .then(function () { return sus.unsubscribe(); });
      }).then(refrescar, refrescar);
    });
    refrescar();
  }

  // Al cerrar sesión, este navegador deja de recibir avisos (por si el dispositivo es compartido).
  document.addEventListener("submit", function (e) {
    var form = e.target;
    if (!form.matches || !form.matches("form[data-salir]") || form.dataset.saliendo || !pushUrl || !pushSoportado()) return;
    e.preventDefault();
    form.dataset.saliendo = "1";
    var hecho = false;
    var salir = function () { if (!hecho) { hecho = true; form.submit(); } };
    setTimeout(salir, 1500);
    navigator.serviceWorker.getRegistration("/").then(function (reg) { return reg ? reg.pushManager.getSubscription() : null; })
      .then(function (sus) {
        if (!sus) return null;
        return postJSON(urlPush("baja"), { endpoint: sus.endpoint }).catch(function () { return null; })
          .then(function () { return sus.unsubscribe(); });
      }).catch(function () { return null; }).then(salir);
  });

  /* ---------- Arranque ---------- */
  function iniciar() {
    prepararDialogo();
    iniciarAvisos();
    describir();
    if (location.hash) abrirReferencia(location.hash.slice(1));
    if ("serviceWorker" in navigator && document.body.dataset.sw) {
      navigator.serviceWorker.register(document.body.dataset.sw, { scope: "/" }).catch(function () {});
    }
    iniciarPanelPush();
    mantenerPush();
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", iniciar); else iniciar();
})();
