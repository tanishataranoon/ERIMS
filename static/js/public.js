/* Public site: header state on scroll, count-up numbers, post cards easing in. */
(function () {
  var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  var header = document.querySelector("[data-pub-header]");
  if (header) {
    var onScroll = function () { header.classList.toggle("is-scrolled", window.scrollY > 40); };
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
  }

  if (!("IntersectionObserver" in window)) return;

  // Count the record numbers up from zero the first time they come into view.
  var fmt = new Intl.NumberFormat("en-IN");
  document.querySelectorAll("[data-count]").forEach(function (el) {
    var target = parseInt(el.getAttribute("data-count"), 10) || 0;
    el.textContent = fmt.format(reduce ? target : 0);
    if (reduce) return;
    var io = new IntersectionObserver(function (entries) {
      if (!entries[0].isIntersecting) return;
      io.disconnect();
      var start = null, duration = 1400;
      function tick(ts) {
        if (start === null) start = ts;
        var p = Math.min((ts - start) / duration, 1);
        var eased = 1 - Math.pow(1 - p, 3);
        el.textContent = fmt.format(Math.round(target * eased));
        if (p < 1) requestAnimationFrame(tick);
      }
      requestAnimationFrame(tick);
    }, { threshold: 0.4 });
    io.observe(el);
  });

  // Post cards ease in one after another.
  if (reduce) return;
  var cards = document.querySelectorAll(".post-grid .post-card");
  cards.forEach(function (card, i) {
    card.classList.add("reveal-card");
    card.style.transitionDelay = (i % 3) * 90 + "ms";
  });
  var cardObserver = new IntersectionObserver(function (entries) {
    entries.forEach(function (entry) {
      if (entry.isIntersecting) { entry.target.classList.add("is-in"); cardObserver.unobserve(entry.target); }
    });
  }, { threshold: 0.15 });
  cards.forEach(function (card) { cardObserver.observe(card); });
  // Safety net: never leave a card hidden (printing, screenshots, old browsers).
  setTimeout(function () { cards.forEach(function (card) { card.classList.add("is-in"); }); }, 3500);
})();
