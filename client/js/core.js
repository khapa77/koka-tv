var Koka = window.Koka || {};

Koka.log = function () {
  try { console.log.apply(console, arguments); } catch (e) {}
};

Koka.el = function (tag, cls, text) {
  var node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined && text !== null) node.appendChild(document.createTextNode(String(text)));
  return node;
};

Koka.clear = function (node) {
  while (node.firstChild) node.removeChild(node.firstChild);
};

Koka.fmtTime = function (ms) {
  var total = Math.max(0, Math.floor((ms || 0) / 1000));
  var h = Math.floor(total / 3600);
  var m = Math.floor((total % 3600) / 60);
  var s = total % 60;
  function pad(n) { return n < 10 ? '0' + n : '' + n; }
  return h > 0 ? h + ':' + pad(m) + ':' + pad(s) : m + ':' + pad(s);
};

Koka.store = {
  get: function (key) {
    try { return window.localStorage.getItem('koka.' + key); } catch (e) { return null; }
  },
  set: function (key, value) {
    try { window.localStorage.setItem('koka.' + key, value); } catch (e) {}
  }
};

/* XHR wrapper: Chromium M47 has no guaranteed fetch(), so everything goes
   through XMLHttpRequest with a timeout and a single error shape. */
Koka.request = function (opts) {
  var xhr = new XMLHttpRequest();
  var done = false;

  function fail(status, code, message) {
    if (done) return;
    done = true;
    if (opts.error) opts.error({ status: status, code: code, message: message });
  }

  xhr.open(opts.method || 'GET', opts.url, true);
  xhr.timeout = opts.timeout || 10000;
  if (opts.body !== undefined && opts.body !== null) {
    xhr.setRequestHeader('Content-Type', 'application/json');
  }
  xhr.onreadystatechange = function () {
    if (xhr.readyState !== 4) return;
    if (xhr.status >= 200 && xhr.status < 300) {
      var data = null;
      try { data = xhr.responseText ? JSON.parse(xhr.responseText) : null; } catch (e) { data = xhr.responseText; }
      if (done) return;
      done = true;
      if (opts.ok) opts.ok(data);
    } else {
      var parsed = null;
      try { parsed = JSON.parse(xhr.responseText); } catch (e) {}
      var code = parsed && parsed.error && parsed.error.code ? parsed.error.code : 'E_HTTP';
      var msg = parsed && parsed.error && parsed.error.message ? parsed.error.message : ('HTTP ' + xhr.status);
      fail(xhr.status, code, msg);
    }
  };
  xhr.ontimeout = function () { fail(0, 'E_TIMEOUT', 'timeout'); };
  xhr.onerror = function () { fail(0, 'E_NET', 'network error'); };
  xhr.send(opts.body !== undefined && opts.body !== null ? JSON.stringify(opts.body) : null);
};
