var Koka = window.Koka || {};

Koka.Router = (function () {
  var screens = {};
  var stack = [];
  var root = null;

  function add(id, screen) { screens[id] = screen; }

  function current() {
    return stack.length ? stack[stack.length - 1].screen : null;
  }

  function go(id, params) {
    var screen = screens[id];
    if (!screen) { Koka.log('no screen', id); return; }
    var cur = current();
    if (cur && cur.unmount) cur.unmount();
    stack.push({ id: id, screen: screen, params: params || {} });
    if (!root) root = document.getElementById('screen');
    Koka.Focus.reset();
    Koka.clear(root);
    screen.mount(root, params || {});
    Koka.Focus.first();
  }

  function back() {
    if (stack.length <= 1) return false;
    var cur = stack.pop();
    if (cur.screen.unmount) cur.screen.unmount();
    var prev = stack[stack.length - 1];
    if (!root) root = document.getElementById('screen');
    Koka.Focus.reset();
    Koka.clear(root);
    prev.screen.mount(root, prev.params);
    Koka.Focus.first();
    return true;
  }

  function onKey(code) {
    var screen = current();
    return screen && screen.onKey ? screen.onKey(code) : false;
  }

  return { add: add, go: go, back: back, current: current, onKey: onKey,
           depth: function () { return stack.length; } };
})();
