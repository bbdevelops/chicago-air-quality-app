/*
 * Browser-side helpers for clientside callbacks (dash_app/state.py, dash_app/pages/map.py).
 * Everything here is cosmetic, URL plumbing or a browser signal (device, WebGL); all data work stays on the server.
 */
(function () {
  "use strict";

  function noUpdate() {
    return window.dash_clientside.no_update;
  }

  function prefersLight() {
    return window.matchMedia && window.matchMedia("(prefers-color-scheme: light)").matches;
  }

  var listening = false;

  /* Device signal for the server's figure builders: a touch screen (charts scroll instead of zooming) and a
     phone-width viewport (compact chart layouts). Matches the CSS phone breakpoint (47.99em). */
  var TOUCH_QUERY = "(hover: none) and (pointer: coarse)";
  var COMPACT_QUERY = "(max-width: 47.99em)";
  var deviceListening = false;
  var lastDevice = null;

  function readDevice() {
    var mm = window.matchMedia;
    var touch = !!(mm && mm(TOUCH_QUERY).matches);
    var compact = !!(mm && mm(COMPACT_QUERY).matches);
    document.documentElement.setAttribute("data-touch", touch ? "true" : "false");
    return { touch: touch, compact: compact };
  }

  function sameDevice(a, b) {
    return !!a && !!b && a.touch === b.touch && a.compact === b.compact;
  }

  /* WebGL check for the map. MapLibre (inside Plotly's map traces) needs WebGL; without it the map stays blank, so
     the server draws a simplified SVG map instead. The check asks for a context with MapLibre's own attributes, so
     it fails when MapLibre would. It runs once per page and releases the context straight away. */
  var MAP_GL_ATTRIBUTES = {
    alpha: true, stencil: true, depth: true, antialias: false,
    preserveDrawingBuffer: false, failIfMajorPerformanceCaveat: false,
  };
  var webglState = null;  // null = not checked yet
  var webglSent = false;
  var SIMPLIFIED_KEY = "aq-map-simplified";  // sessionStorage: MapLibre already failed in this tab

  function simplifiedBefore() {
    try { return window.sessionStorage.getItem(SIMPLIFIED_KEY) === "1"; } catch (e) { return false; }
  }

  function probeWebgl() {
    try {
      var canvas = document.createElement("canvas");
      var gl = canvas.getContext("webgl2", MAP_GL_ATTRIBUTES) || canvas.getContext("webgl", MAP_GL_ATTRIBUTES);
      if (!gl) { return false; }
      var lose = gl.getExtension("WEBGL_lose_context");
      if (lose) { lose.loseContext(); }
      return true;
    } catch (e) {
      return false;
    }
  }

  function markWebgl(ok) {
    webglState = ok;
    document.documentElement.setAttribute("data-webgl", ok ? "true" : "false");
  }

  /* Safety net: MapLibre can still fail after the check passed (the browser refuses MapLibre's own canvas). Plotly
     leaves that as an unhandled promise rejection, and dcc.Graph chains every later redraw on the failed one, so
     the map could never be redrawn in place. Remember the result for this tab and reload once: the next load draws
     the simplified map straight away (the view is in the URL, so it survives the reload). */
  window.addEventListener("unhandledrejection", function (event) {
    var reason = event.reason;
    var text = String((reason && reason.message) || reason || "");
    if (text.indexOf("Failed to initialize WebGL") < 0) { return; }
    event.preventDefault();  // handled here, so no "Uncaught (in promise)" console error
    if (webglState === false) { return; }
    markWebgl(false);  // shows the notice even if the reload below cannot happen
    console.warn("Map: WebGL could not start; reloading with the simplified map.");
    try {
      window.sessionStorage.setItem(SIMPLIFIED_KEY, "1");
      if (simplifiedBefore()) { window.location.reload(); }
    } catch (e) { /* no session storage: never reload (that could loop) */ }
  });

  window.aq = {
    /* Current OS color scheme; also subscribes once so "Auto" follows OS changes live. */
    osScheme: function () {
      if (!listening && window.matchMedia) {
        listening = true;
        window.matchMedia("(prefers-color-scheme: light)").addEventListener("change", function (e) {
          window.dash_clientside.set_props("os-scheme", { data: e.matches ? "light" : "dark" });
        });
      }
      return prefersLight() ? "light" : "dark";
    },

    /* Effective theme = shared-link override (app-state) > saved preference > default (dark, standard). */
    resolveTheme: function (prefs, state, os) {
      prefs = prefs || {};
      state = state || {};
      var savedAppearance = prefs.appearance || "dark";
      var savedVision = prefs.vision || "standard";
      var appearance = state.appearance || savedAppearance;
      var vision = state.vision || savedVision;
      var osScheme = os || (prefersLight() ? "light" : "dark");
      var scheme = appearance === "auto" ? osScheme : appearance;
      var savedScheme = savedAppearance === "auto" ? osScheme : savedAppearance;

      var root = document.documentElement;
      root.setAttribute("data-vision", vision);
      try {
        // Read by the pre-render script on the next visit (no flash of the wrong theme).
        localStorage.setItem("aq-theme", JSON.stringify({ appearance: savedAppearance, vision: savedVision }));
        localStorage.setItem("mantine-color-scheme-value", savedScheme);
      } catch (e) { /* private mode */ }
      var meta = document.querySelector('meta[name="theme-color"]');
      if (meta) { meta.setAttribute("content", scheme === "dark" ? "#0a0a0a" : "#ffffff"); }

      return [{ scheme: scheme, vision: vision, appearance: appearance, id: scheme + "-" + vision }, scheme];
    },

    /* Sun icon while dark (click -> light), moon while light. */
    themeToggleIcon: function (theme) {
      var dark = !theme || theme.scheme !== "light";
      return {
        type: "Span",
        namespace: "dash_html_components",
        props: { className: "aq-icon aq-icon-" + (dark ? "sun" : "moon"), "aria-hidden": "true" },
      };
    },

    /* Mirror the state into the address bar without navigation or history spam. */
    syncUrl: function (query, path) {
      if (query === undefined || query === null || !path) { return noUpdate(); }
      var target = path + (query ? "?" + query : "") + window.location.hash;
      var current = window.location.pathname + window.location.search + window.location.hash;
      if (target !== current) {
        window.history.replaceState(window.history.state, "", target);
      }
      return query;
    },

    shareUrl: function (query, path) {
      if (query === undefined || query === null) { return ""; }
      return window.location.origin + (path || "/") + (query ? "?" + query : "");
    },

    /* Highlight the active nav item and tell the layout which view is showing. */
    navState: function (path, ids) {
      path = path || "/";
      var classes = (ids || []).map(function (id) {
        var active = id.path === "/" ? path === "/" : path.indexOf(id.path) === 0;
        return active ? "nav-link active" : "nav-link";
      });
      var view = path === "/" ? "map" : (path.replace(/^\//, "").split("/")[0] || "map");
      if (view === "map") {
        // Map just became visible again: let Plotly re-measure its container.
        setTimeout(function () { window.dispatchEvent(new Event("resize")); }, 50);
      }
      return [classes, "aq-main view-" + view];
    },

    /* Current device signal; subscribes once so rotating a phone re-renders the charts. Navigation re-runs this,
       so it only returns a value when something changed (no redundant chart re-renders). */
    device: function () {
      if (!deviceListening && window.matchMedia) {
        deviceListening = true;
        var push = function () {
          var next = readDevice();
          if (!sameDevice(next, lastDevice)) {
            lastDevice = next;
            window.dash_clientside.set_props("device", { data: next });
          }
        };
        [TOUCH_QUERY, COMPACT_QUERY].forEach(function (q) {
          window.matchMedia(q).addEventListener("change", push);
        });
      }
      var current = readDevice();
      if (sameDevice(current, lastDevice)) { return noUpdate(); }
      lastDevice = current;
      return current;
    },

    /* Can this browser start WebGL? Checked once; later navigations leave the store alone. */
    webgl: function () {
      if (webglState === null) { markWebgl(!simplifiedBefore() && probeWebgl()); }
      if (webglSent) { return noUpdate(); }
      webglSent = true;
      return webglState;
    },

    toggleSheet: function (_n, open) {
      if (!open) {
        // Opening: start at the top, where the selected neighborhood's card is.
        var scroller = document.querySelector(".panel > .panel-scroll");
        if (scroller) { scroller.scrollTop = 0; }
      }
      return !open;
    },

    /* Chart frame state (dash_app.components.chart_frame): "is-zoomed" shows "Reset zoom"; "is-unlocked" means
       drag-to-zoom is on (touch screens start locked so a swipe scrolls the page). The server resets the class
       whenever it sends a new figure. A Zoom press is detected by comparing n_clicks with the count stored on
       the frame element (Dash's "triggered" list is not reliable here: dcc.Graph rewrites its figure on zoom). */
    chartFrame: function (name, relayout, zoomClicks, cls) {
      var classes = (cls || "chart-frame").split(/\s+/).filter(Boolean);
      function has(c) { return classes.indexOf(c) >= 0; }
      function set(c, on) {
        classes = classes.filter(function (x) { return x !== c; });
        if (on) { classes.push(c); }
      }
      var frame = document.getElementById(name + "-frame");
      var clicks = zoomClicks || 0;
      if (frame && clicks !== Number(frame.getAttribute("data-zoom-clicks") || 0)) {
        frame.setAttribute("data-zoom-clicks", String(clicks));
        var unlocked = !has("is-unlocked");
        var gd = document.querySelector("#" + name + "-graph .js-plotly-plot");
        if (gd && window.Plotly) { window.Plotly.relayout(gd, { dragmode: unlocked ? "zoom" : false }); }
        set("is-unlocked", unlocked);
        return classes.join(" ");
      }
      if (!relayout) { return noUpdate(); }
      var keys = Object.keys(relayout);
      if (keys.some(function (k) { return /autorange$/.test(k) && relayout[k] === true; })) {
        set("is-zoomed", false);  // double-click / double-tap reset
      } else if (keys.some(function (k) { return /^[xy]axis\d*\.range/.test(k); })) {
        set("is-zoomed", true);
      } else {
        return noUpdate();  // e.g. autosize or our own dragmode change
      }
      return classes.join(" ");
    },

    /* Remember the map viewport (for share links) from Plotly's relayout events. */
    mapView: function (relayout, current) {
      if (!relayout) { return noUpdate(); }
      var center = relayout["map.center"];
      var zoom = relayout["map.zoom"];
      if (center === undefined && zoom === undefined) { return noUpdate(); }
      var out = Object.assign({}, current || {});
      if (center) { out.lat = center.lat; out.lon = center.lon; }
      if (zoom !== undefined) { out.zoom = zoom; }
      return out;
    },

    mapHeight: function (prefs) {
      if (prefs && prefs.map_height_mode === "custom" && prefs.map_height_px) {
        return { height: prefs.map_height_px + "px", flex: "0 0 auto" };
      }
      return {};
    },

    /* Tour: show the step card and outline the first visible target element. */
    tour: function (step, steps) {
      document.querySelectorAll(".tour-target").forEach(function (el) { el.classList.remove("tour-target"); });
      if (step === null || step === undefined || step < 0 || !steps || !steps[step]) {
        return [{ display: "none" }, "", "Next"];
      }
      var spec = steps[step];
      var candidates = spec.target.split("|");
      for (var i = 0; i < candidates.length; i++) {
        var el = document.getElementById(candidates[i]);
        if (el && el.getClientRects().length && el.getBoundingClientRect().width > 0) {
          el.classList.add("tour-target");
          break;
        }
      }
      var last = step === steps.length - 1;
      return [{ display: "block" }, "Step " + (step + 1) + " of " + steps.length + " — " + spec.text, last ? "Done" : "Next"];
    },
  };
})();
