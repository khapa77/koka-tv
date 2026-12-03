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
   through XMLHttpRequest.  GET calls may retry network errors and 5xx, and
   the handle can be aborted when a screen goes away. */
Koka.request = function (opts) {
  var attempt = 0;
  var retries = opts.retries || 0;
  var settled = false;
  var aborted = false;
  var retrying = false;
  var xhr = null;

  function fail(status, code, message) {
    if (settled || aborted) return;
    settled = true;
    if (opts.error) opts.error({ status: status, code: code, message: message });
  }

  function maybeRetry() {
    if (retrying || attempt >= retries || aborted) return false;
    retrying = true;
    attempt += 1;
    setTimeout(function () {
      retrying = false;
      if (!settled && !aborted) send();
    }, 400 * attempt);
    return true;
  }

  function send() {
    xhr = new XMLHttpRequest();
    xhr.open(opts.method || 'GET', opts.url, true);
    /* yt-dlp extraction regularly takes longer than the old 10 s budget. */
    xhr.timeout = opts.timeout || 30000;
    if (opts.body !== undefined && opts.body !== null) {
      xhr.setRequestHeader('Content-Type', 'application/json');
    }
    if (opts.headers) {
      for (var name in opts.headers) {
        if (Object.prototype.hasOwnProperty.call(opts.headers, name)) {
          try { xhr.setRequestHeader(name, opts.headers[name]); } catch (e) {}
        }
      }
    }
    var token = (window.KokaConfig && KokaConfig.token) || Koka.store.get('token');
    if (token) {
      try { xhr.setRequestHeader('X-Koka-Token', token); } catch (e) {}
    }
    xhr.onreadystatechange = function () {
      if (xhr.readyState !== 4 || settled || aborted) return;
      if (xhr.status === 0 && retrying) return;
      if (xhr.status >= 200 && xhr.status < 300) {
        var data = null;
        try { data = xhr.responseText ? JSON.parse(xhr.responseText) : null; } catch (e) { data = xhr.responseText; }
        if (settled || aborted) return;
        settled = true;
        if (opts.ok) opts.ok(data);
        return;
      }
      var retryable = xhr.status === 0 || xhr.status >= 500;
      if (retryable && maybeRetry()) return;
      var parsed = null;
      try { parsed = JSON.parse(xhr.responseText); } catch (e) {}
      var code = parsed && parsed.error && parsed.error.code ? parsed.error.code : 'E_HTTP';
      var msg = parsed && parsed.error && parsed.error.message ? parsed.error.message : ('HTTP ' + xhr.status);
      fail(xhr.status, code, msg);
    };
    xhr.ontimeout = function () {
      if (retrying) return;
      if (maybeRetry()) return;
      fail(0, 'E_TIMEOUT', 'timeout');
    };
    xhr.onerror = function () {
      if (retrying) return;
      if (maybeRetry()) return;
      fail(0, 'E_NET', 'network error');
    };
    xhr.send(opts.body !== undefined && opts.body !== null ? JSON.stringify(opts.body) : null);
  }

  send();
  return {
    abort: function () {
      aborted = true;
      if (!settled) settled = true;
      try { if (xhr) xhr.abort(); } catch (e) {}
    }
  };
};
