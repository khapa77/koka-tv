var Koka = window.Koka || {};

Koka.Router = (function () {
  var screens = {};
  var stack = [];
  var root = null;

  function add(id, screen) { screens[id] = screen; }

  function current() {
    return stack.length ? stack[stack.length - 1].screen : null;
  }

  function saveFocus() {
    if (!stack.length) return;
    stack[stack.length - 1].focus = Koka.Focus.index();
  }

  function mountTop(params) {
    var entry = stack[stack.length - 1];
    if (!root) root = document.getElementById('screen');
    Koka.Focus.reset();
    Koka.clear(root);
    entry.screen.mount(root, params || entry.params || {});
    if (entry.focus >= 0) Koka.Focus.focusIndex(entry.focus);
    else Koka.Focus.first();
  }

  function go(id, params, replaceTop) {
    var screen = screens[id];
    if (!screen) { Koka.log('no screen', id); return; }
    var cur = current();
    if (!replaceTop) saveFocus();
    if (cur && cur.unmount) cur.unmount();
    if (replaceTop && stack.length) stack.pop();
    stack.push({ id: id, screen: screen, params: params || {}, focus: -1 });
    mountTop(params);
  }

  function replace(id, params) {
    go(id, params, true);
  }

  function back() {
    if (stack.length <= 1) return false;
    saveFocus();
    var cur = stack.pop();
    if (cur.screen.unmount) cur.screen.unmount();
    var prev = stack[stack.length - 1];
    mountTop(prev.params);
    return true;
  }

  function setParams(patch) {
    if (!stack.length) return;
    var params = stack[stack.length - 1].params || {};
    for (var key in patch) {
      if (Object.prototype.hasOwnProperty.call(patch, key)) params[key] = patch[key];
    }
    stack[stack.length - 1].params = params;
  }

  function onKey(code) {
    var screen = current();
    return screen && screen.onKey ? screen.onKey(code) : false;
  }

  function restoreFocus() {
    if (!stack.length) return false;
    var entry = stack[stack.length - 1];
    return entry.focus >= 0 ? Koka.Focus.focusIndex(entry.focus) : false;
  }

  return { add: add, go: go, replace: replace, back: back, setParams: setParams,
           current: current, onKey: onKey, restoreFocus: restoreFocus,
           depth: function () { return stack.length; } };
})();
