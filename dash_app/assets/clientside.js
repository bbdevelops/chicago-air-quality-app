/*
 * Browser-side helpers for clientside callbacks (dash_app/state.py, dash_app/pages/map.py).
 * Everything here is cosmetic or URL plumbing; all data work stays on the server.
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

    toggleSheet: function (_n, open) {
      return !open;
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
