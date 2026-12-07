// One orchestrated moment: signed reports travel along the connectors into the trust ring.
// Skipped when the visitor prefers reduced motion; the illustration is complete without it.
(function () {
  if (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  var start = function () {
    var travellers = document.querySelectorAll('.net__traveller');
    travellers.forEach(function (t, i) {
      window.setTimeout(function () {
        t.querySelectorAll('animate, animateMotion').forEach(function (a) {
          if (typeof a.beginElement === 'function') a.beginElement();
        });
      }, 400 + i * 220);
    });
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else start();
})();
