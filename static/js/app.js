/* Staff app: sidebar on small screens, light/dark switch, chart colours. */
(function () {
  var root = document.documentElement;

  // ----- Light / dark mode (remembered per browser) -----
  function setTheme(theme) {
    root.setAttribute("data-bs-theme", theme);
    try { localStorage.setItem("erims-theme", theme); } catch (e) {}
    document.dispatchEvent(new CustomEvent("erims:theme"));
  }
  document.querySelectorAll("[data-theme-toggle]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      setTheme(root.getAttribute("data-bs-theme") === "dark" ? "light" : "dark");
    });
  });

  // ----- Sidebar on phones -----
  var sidebar = document.getElementById("sidebar");
  var scrim = document.querySelector(".sidebar-scrim");
  function toggleSidebar(open) {
    if (!sidebar) return;
    sidebar.classList.toggle("is-open", open);
    if (scrim) scrim.classList.toggle("is-open", open);
  }
  document.querySelectorAll("[data-open-sidebar]").forEach(function (b) { b.addEventListener("click", function () { toggleSidebar(true); }); });
  document.querySelectorAll("[data-close-sidebar]").forEach(function (b) { b.addEventListener("click", function () { toggleSidebar(false); }); });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape") toggleSidebar(false); });

  // ----- Shared chart palette read from CSS tokens -----
  window.erimsColors = function () {
    var s = getComputedStyle(root);
    function v(name) { return s.getPropertyValue(name).trim(); }
    return {
      good: v("--good"), signal: v("--signal"), bad: v("--bad"), tarp: v("--tarp"), ink: v("--ink"),
      muted: v("--muted"), line: v("--line"), text: v("--text"), surface: v("--surface"),
      series: [v("--tarp"), "#6b4fbb", v("--signal"), "#11676a", "#d9731c", "#64748b", v("--good")]
    };
  };
  window.erimsChartDefaults = function () {
    if (!window.Chart) return;
    var c = window.erimsColors();
    Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
    Chart.defaults.color = c.muted;
    Chart.defaults.borderColor = c.line;
    Chart.defaults.plugins.legend.labels.boxWidth = 10;
    Chart.defaults.plugins.legend.labels.boxHeight = 10;
    Chart.defaults.maintainAspectRatio = false;
  };
  // ----- Map background (used by every Leaflet map) -----
  // CARTO's free basemaps (OpenStreetMap data). OpenStreetMap's own tile servers block
  // requests that arrive without a Referer header, which Django's default
  // same-origin referrer policy causes.
  var tileLayers = [];
  function tileUrl() {
    var style = root.getAttribute("data-bs-theme") === "dark" ? "dark_all" : "light_all";
    return "https://{s}.basemaps.cartocdn.com/" + style + "/{z}/{x}/{y}{r}.png";
  }
  window.erimsTiles = function (map) {
    var layer = L.tileLayer(tileUrl(), {
      maxZoom: 19,
      subdomains: "abcd",
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors &copy; <a href="https://carto.com/attributions">CARTO</a>'
    }).addTo(map);
    tileLayers.push(layer);
    return layer;
  };
  document.addEventListener("erims:theme", function () {
    tileLayers.forEach(function (layer) { layer.setUrl(tileUrl()); });
  });

  // Redraw charts when the theme changes so their colours follow.
  document.addEventListener("erims:theme", function () {
    if (window.erimsRenderCharts) window.erimsRenderCharts();
  });
})();
