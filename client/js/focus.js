var Koka = window.Koka || {};

/* Spatial D-pad focus. Geometry, not DOM order: a candidate must lie in the
   direction of travel, and the off-axis distance is weighted twice. */
Koka.Focus = (function () {
  var items = [];
  var current = null;

  function box(el) {
    var r = el.getBoundingClientRect();
    return {
      x: r.left, y: r.top, w: r.width, h: r.height,
      cx: r.left + r.width / 2, cy: r.top + r.height / 2
    };
  }

  function visible(item) {
    if (!item.el) return false;
    if (item.el.offsetWidth === 0 && item.el.offsetHeight === 0) return false;
    return item.el.offsetParent !== null;
  }

  function ensureVisible(el) {
    var node = el.parentNode;
    while (node && node !== document.body) {
      var style = window.getComputedStyle(node);
      var ox = style.overflowX;
      var oy = style.overflowY;
      var nr = node.getBoundingClientRect();
      var er = el.getBoundingClientRect();
      if ((ox === 'auto' || ox === 'scroll') && (er.right > nr.right || er.left < nr.left)) {
        if (er.left < nr.left) node.scrollLeft -= (nr.left - er.left + 30);
        else node.scrollLeft += (er.right - nr.right + 30);
      }
      if ((oy === 'auto' || oy === 'scroll') && (er.bottom > nr.bottom || er.top < nr.top)) {
        if (er.top < nr.top) node.scrollTop -= (nr.top - er.top + 30);
        else node.scrollTop += (er.bottom - nr.bottom + 30);
      }
      node = node.parentNode;
    }
  }

  function set(item) {
    if (current && current.el) current.el.classList.remove('focused');
    current = item;
    if (item && item.el) {
      item.el.classList.add('focused');
      ensureVisible(item.el);
    }
  }

  function register(el, onEnter) {
    if (!el) return;
    items.push({ el: el, onEnter: onEnter });
  }

  function reset() {
    items = [];
    current = null;
  }

  function move(dir) {
    if (!current) { first(); return; }
    var a = box(current.el);
    var best = null;
    var bestScore = Infinity;
    for (var i = 0; i < items.length; i++) {
      var it = items[i];
      if (it === current || !visible(it)) continue;
      var b = box(it.el);
      var dx = b.cx - a.cx;
      var dy = b.cy - a.cy;
      var primary;
      var secondary;
      if (dir === 39) { if (dx <= 1) continue; primary = dx; secondary = Math.abs(dy); }
      else if (dir === 37) { if (dx >= -1) continue; primary = -dx; secondary = Math.abs(dy); }
      else if (dir === 40) { if (dy <= 1) continue; primary = dy; secondary = Math.abs(dx); }
      else { if (dy >= -1) continue; primary = -dy; secondary = Math.abs(dx); }
      var score = primary + secondary * 2;
      if (score < bestScore) { bestScore = score; best = it; }
    }
    if (best) set(best);
  }

  function first() {
    for (var i = 0; i < items.length; i++) {
      if (visible(items[i])) { set(items[i]); return; }
    }
  }

  function activate() {
    if (current && current.onEnter) current.onEnter();
  }

  function focusElement(el) {
    for (var i = 0; i < items.length; i++) {
      if (items[i].el === el) { set(items[i]); return; }
    }
  }

  function index() {
    for (var i = 0; i < items.length; i++) {
      if (items[i] === current) return i;
    }
    return -1;
  }

  function focusIndex(i) {
    if (i >= 0 && i < items.length && visible(items[i])) { set(items[i]); return true; }
    first();
    return false;
  }

  function unregisterWithin(container) {
    var kept = [];
    for (var i = 0; i < items.length; i++) {
      if (container && container.contains(items[i].el)) {
        if (items[i] === current) current = null;
      } else {
        kept.push(items[i]);
      }
    }
    items = kept;
  }

  return {
    register: register,
    reset: reset,
    move: move,
    first: first,
    activate: activate,
    focusElement: focusElement,
    index: index,
    focusIndex: focusIndex,
    unregisterWithin: unregisterWithin,
    current: function () { return current; }
  };
})();
