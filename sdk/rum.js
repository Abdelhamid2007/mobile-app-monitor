/* mobile-app-monitor RUM SDK. One tag, no build step, no dependency.
 *
 *   <script src="https://VOTRE-PLATEFORME/rum/v1/rum.js"></script>
 *   <script>MAMRum.init({ key: "rum_...", endpoint: "https://VOTRE-PLATEFORME", release: "2.3.0" });</script>
 *
 * Sends: one "view" per page load (with Web Vitals), "action" for clicks, "resource" for fetch/XHR
 * (with a W3C traceparent header on allowed origins), "error" for JS errors and unhandled rejections.
 * Session: session_id in localStorage, renewed after 30 min idle or 4 h; logout() and switchUser()
 * flush what is queued, then rotate session_id and clear user_id at once.
 */
(function (global) {
  "use strict";
  var VERSION = "1.0.0";
  var IDLE_MS = 30 * 60 * 1000, MAX_MS = 4 * 60 * 60 * 1000, FLUSH_MS = 5000, MAX_QUEUE = 100;
  var STORE = "mam_rum_session";
  var cfg = null, queue = [], session = null, viewId = null, userId = null, timer = null, vitals = {}, started = false;
  var origFetch = global.fetch, OrigXHR = global.XMLHttpRequest;

  function hex(n) {
    var a = new Uint8Array(n), s = "";
    (global.crypto || global.msCrypto).getRandomValues(a);
    for (var i = 0; i < n; i++) s += ("0" + a[i].toString(16)).slice(-2);
    return s;
  }
  function uid() { return hex(16); }
  function now() { return Date.now(); }
  function save() { try { localStorage.setItem(STORE, JSON.stringify(session)); } catch (e) { /* private mode */ } }
  function load() { try { return JSON.parse(localStorage.getItem(STORE) || "null"); } catch (e) { return null; } }

  function newSession() {
    session = { id: uid(), started: now(), last: now() };
    save();
    return session;
  }
  function currentSession() {
    var t = now();
    if (!session) session = load();
    if (!session || t - session.last > IDLE_MS || t - session.started > MAX_MS) newSession();
    session.last = t;
    save();
    return session.id;
  }

  function base(type, extra) {
    var ev = {
      event_id: uid(), session_id: currentSession(), view_id: viewId, type: type, timestamp: now(),
      url: String(global.location && global.location.href || ""), sdk_version: VERSION
    };
    if (userId) ev.user_id = userId;
    if (cfg.release) ev.release = cfg.release;
    for (var k in extra) if (Object.prototype.hasOwnProperty.call(extra, k)) ev[k] = extra[k];
    return ev;
  }
  function push(type, extra) {
    if (!cfg) return null;
    var ev = base(type, extra || {});
    queue.push(ev);
    if (queue.length >= MAX_QUEUE) flush();
    return ev;
  }

  function collectUrl() { return cfg.endpoint.replace(/\/$/, "") + "/rum/v1/collect?key=" + encodeURIComponent(cfg.key); }
  function flush(useBeacon) {
    if (!cfg || !queue.length) return;
    var batch = queue.splice(0, queue.length);
    var body = JSON.stringify({ sdk: { version: VERSION }, events: batch });
    if (useBeacon && global.navigator && navigator.sendBeacon) {
      try { if (navigator.sendBeacon(collectUrl(), new Blob([body], { type: "text/plain" }))) return; } catch (e) { /* fall back */ }
    }
    if (origFetch) {
      origFetch.call(global, collectUrl(), { method: "POST", body: body, keepalive: true, credentials: "omit",
        headers: { "Content-Type": "text/plain" } })["catch"](function () { /* the page must never break */ });
    }
  }

  // Page load and Web Vitals
  function observe(type, cb) {
    try {
      var po = new PerformanceObserver(function (list) { list.getEntries().forEach(cb); });
      po.observe({ type: type, buffered: true });
    } catch (e) { /* not supported */ }
  }
  function startVitals() {
    var nav = performance.getEntriesByType && performance.getEntriesByType("navigation")[0];
    if (nav) vitals.ttfb = Math.max(0, Math.round(nav.responseStart));
    observe("paint", function (e) { if (e.name === "first-contentful-paint") vitals.fcp = Math.round(e.startTime); });
    observe("largest-contentful-paint", function (e) { vitals.lcp = Math.round(e.startTime); });
    var cls = 0;
    observe("layout-shift", function (e) { if (!e.hadRecentInput) { cls += e.value; vitals.cls = Math.round(cls * 10000) / 10000; } });
    observe("event", function (e) { if (e.interactionId) vitals.inp = Math.max(vitals.inp || 0, Math.round(e.duration)); });
    observe("first-input", function (e) { vitals.fid = Math.round(e.processingStart - e.startTime); });
  }
  function sendView(final) {
    var v = {};
    for (var k in vitals) v[k] = vitals[k];
    var nav = performance.getEntriesByType && performance.getEntriesByType("navigation")[0];
    push("view", { vitals: v, name: global.document && document.title || "", final: !!final,
      duration: nav ? Math.max(0, Math.round(nav.loadEventEnd || nav.domContentLoadedEventEnd || 0)) : undefined });
  }

  // Clicks
  function describe(el) {
    if (!el || !el.tagName) return "";
    var label = el.getAttribute && (el.getAttribute("data-rum-name") || el.getAttribute("aria-label")) ||
      (el.innerText || el.value || "").trim().slice(0, 60);
    return el.tagName.toLowerCase() + (el.id ? "#" + el.id : "") + (label ? " \"" + label + "\"" : "");
  }
  function onClick(e) {
    var el = e.target && e.target.closest ? e.target.closest("a,button,input,[role=button],[data-rum-name]") || e.target : e.target;
    push("action", { name: "click", target: describe(el) });
  }

  // Resources: fetch and XHR, with trace propagation on allowed origins
  function traceAllowed(url) {
    try {
      var u = new URL(url, global.location.href);
      if (u.href.indexOf(cfg.endpoint.replace(/\/$/, "") + "/rum/") === 0) return false;
      if (u.origin === global.location.origin) return true;
      return (cfg.traceOrigins || []).some(function (o) { return u.origin === o || (o instanceof RegExp && o.test(u.origin)); });
    } catch (e) { return false; }
  }
  function isOwnCall(url) { return String(url).indexOf("/rum/v1/collect") !== -1; }
  function patchFetch() {
    if (!origFetch) return;
    global.fetch = function (input, init) {
      var url = typeof input === "string" ? input : (input && input.url) || String(input);
      if (!cfg || isOwnCall(url)) return origFetch.apply(this, arguments);
      var method = (init && init.method) || (input && input.method) || "GET", t0 = now(), traceId = null;
      if (traceAllowed(url)) {
        traceId = hex(16);
        var headers = new Headers((init && init.headers) || (input && input.headers) || {});
        headers.set("traceparent", "00-" + traceId + "-" + hex(8) + "-01");
        init = Object.assign({}, init || {}, { headers: headers });
      }
      return origFetch.call(this, input, init).then(function (res) {
        push("resource", { name: url, kind: "fetch", method: method.toUpperCase(), status: res.status, duration: now() - t0, trace_id: traceId || undefined });
        return res;
      }, function (err) {
        push("resource", { name: url, kind: "fetch", method: method.toUpperCase(), status: 0, duration: now() - t0, trace_id: traceId || undefined });
        throw err;
      });
    };
  }
  function patchXHR() {
    if (!OrigXHR) return;
    var open = OrigXHR.prototype.open, send = OrigXHR.prototype.send;
    OrigXHR.prototype.open = function (method, url) { this._mam = { method: String(method).toUpperCase(), url: String(url) }; return open.apply(this, arguments); };
    OrigXHR.prototype.send = function () {
      var x = this, info = x._mam;
      if (cfg && info && !isOwnCall(info.url)) {
        var t0 = now();
        if (traceAllowed(info.url)) { info.trace = hex(16); try { x.setRequestHeader("traceparent", "00-" + info.trace + "-" + hex(8) + "-01"); } catch (e) { /* ignore */ } }
        x.addEventListener("loadend", function () {
          push("resource", { name: info.url, kind: "xhr", method: info.method, status: x.status, duration: now() - t0, trace_id: info.trace || undefined });
        });
      }
      return send.apply(this, arguments);
    };
  }

  // Errors
  function onError(e) {
    push("error", { message: String(e.message || "Error"), source: e.filename ? e.filename + ":" + e.lineno + ":" + e.colno : "",
      stack: e.error && e.error.stack ? String(e.error.stack) : "" });
  }
  function onRejection(e) {
    var r = e.reason;
    push("error", { message: "Unhandled rejection: " + String(r && r.message || r), stack: r && r.stack ? String(r.stack) : "" });
  }

  var MAMRum = {
    version: VERSION,
    init: function (options) {
      if (!options || !options.key || !options.endpoint) throw new Error("MAMRum.init: key et endpoint sont obligatoires");
      cfg = { key: options.key, endpoint: options.endpoint, release: options.release, traceOrigins: options.traceOrigins || [] };
      if (options.userId) userId = String(options.userId);
      if (started) return MAMRum;
      started = true;
      viewId = uid();
      currentSession();
      startVitals();
      sendView(false);
      global.addEventListener("click", onClick, true);
      global.addEventListener("error", onError);
      global.addEventListener("unhandledrejection", onRejection);
      global.addEventListener("visibilitychange", function () {
        if (document.visibilityState === "hidden") { sendView(true); flush(true); }
      });
      global.addEventListener("pagehide", function () { flush(true); });
      patchFetch();
      patchXHR();
      timer = setInterval(flush, options.flushInterval || FLUSH_MS);
      return MAMRum;
    },
    setUser: function (id) { userId = id ? String(id) : null; },
    logout: function () {
      flush();             // what was queued belongs to the old session
      userId = null;
      newSession();
      viewId = uid();
      vitals = {};
      sendView(false);     // the next events live in the new session
    },
    switchUser: function (id) { MAMRum.logout(); MAMRum.setUser(id); },
    addAction: function (name, data) { return push("action", { name: String(name), data: data }); },
    addError: function (err) { return push("error", { message: String(err && err.message || err), stack: err && err.stack ? String(err.stack) : "" }); },
    flush: function () { flush(false); },
    getSessionId: function () { return session ? session.id : null; },
    getViewId: function () { return viewId; },
    getUserId: function () { return userId; }
  };
  global.MAMRum = MAMRum;
})(window);
