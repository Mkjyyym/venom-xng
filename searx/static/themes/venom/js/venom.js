/* Venom XNG — floating chat button + slide-in panel (injects on every page). */
(function () {
  "use strict";

  var SPIDER_SVG =
    "<svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"0 0 64 64\" aria-hidden=\"true\"><g fill=\"#f5f5f5\"><polygon points=\"37.88,20.41 50.26,12.97 49.24,11.03 36.12,17.09\"/><polygon points=\"49.08,12.86 58.56,19.25 58.94,18.75 50.42,11.14\"/><polygon points=\"37.66,25.62 52.95,25.59 53.05,23.41 37.84,21.88\"/><polygon points=\"52.03,25.01 59.72,37.9 60.28,37.6 53.97,23.99\"/><polygon points=\"36.01,29.84 49.67,37.43 50.83,35.57 37.99,26.66\"/><polygon points=\"49.18,36.74 53.7,53.07 54.3,52.93 51.32,36.26\"/><polygon points=\"34.1,31.63 40.54,42.02 42.46,40.98 37.4,29.87\"/><polygon points=\"40.44,41.25 37.45,57.18 38.05,57.32 42.56,41.75\"/><polygon points=\"27.88,17.09 14.76,11.03 13.74,12.97 26.12,20.41\"/><polygon points=\"13.58,11.14 5.06,18.75 5.44,19.25 14.92,12.86\"/><polygon points=\"26.16,21.88 10.95,23.41 11.05,25.59 26.34,25.62\"/><polygon points=\"10.03,23.99 3.72,37.6 4.28,37.9 11.97,25.01\"/><polygon points=\"26.01,26.66 13.17,35.57 14.33,37.43 27.99,29.84\"/><polygon points=\"12.68,36.26 9.7,52.93 10.3,53.07 14.82,36.74\"/><polygon points=\"26.6,29.87 21.54,40.98 23.46,42.02 29.9,31.63\"/><polygon points=\"21.44,41.75 25.95,57.32 26.55,57.18 23.56,41.25\"/><ellipse cx=\"32.0\" cy=\"21.25\" rx=\"6.0\" ry=\"5.25\"/><ellipse cx=\"32.0\" cy=\"36.5\" rx=\"10.0\" ry=\"12.25\"/></g></svg>";

  function el(tag, cls, html) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (html !== undefined) e.innerHTML = html;
    return e;
  }

  var panel = null;
  var overlay = null;
  var iframe = null;

  function closePanel() {
    if (!panel) return;
    panel.remove();
    panel = null;
    if (overlay) {
      overlay.remove();
      overlay = null;
    }
    iframe = null;
    document.body.style.removeProperty("overflow");
  }

  function openPanel() {
    if (panel) return;
    overlay = el("div", "venom-chat-overlay");
    overlay.addEventListener("click", closePanel);
    document.body.appendChild(overlay);
    document.body.style.setProperty("overflow", "hidden");

    panel = el("div", "venom-chat-panel");
    panel.setAttribute("role", "dialog");
    panel.setAttribute("aria-label", "Venom chat");

    var bar = el(
      "div",
      "venom-panel-bar",
      '<span class="venom-panel-title">' + SPIDER_SVG + "VENOM CHAT</span>" +
        '<span class="venom-panel-actions">' +
        '<button type="button" class="venom-panel-close" aria-label="close">×</button>' +
        "</span>"
    );
    panel.appendChild(bar);

    iframe = document.createElement("iframe");
    iframe.src = "/chat?embed=1";
    iframe.title = "Venom chat";
    iframe.setAttribute("allow", "clipboard-write");
    panel.appendChild(iframe);

    bar.querySelector(".venom-panel-close").addEventListener("click", closePanel);
    document.body.appendChild(panel);
  }

  window.addEventListener("message", function (ev) {
    if (ev && ev.data && ev.data.type === "venom-chat-close") closePanel();
  });

  document.addEventListener("keydown", function (ev) {
    if (ev.key === "Escape") closePanel();
  });

  function init() {
    var fab = el(
      "button",
      "venom-chat-fab",
      SPIDER_SVG + '<span class="venom-fab-dot" hidden></span>'
    );
    fab.type = "button";
    fab.title = "Venom Chat — الدردشة";
    fab.setAttribute("aria-label", "Open Venom chat");
    fab.addEventListener("click", openPanel);
    document.body.appendChild(fab);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
