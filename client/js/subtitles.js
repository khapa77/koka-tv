var Koka = window.Koka || {};

/* WebVTT overlay.  Tizen 3.0 AVPlay does not reliably load .vtt through
   setExternalSubtitlePath, so cues are rendered over the video and driven by
   oncurrentplaytime. */
Koka.Subtitles = (function () {
  var box = null;
  var cues = [];
  var lastCue = null;
  var enabled = false;

  function parseTime(value) {
    var m = String(value || '').match(/^(\d+):(\d{2}):(\d{2})[.,](\d{3})$/);
    if (!m) return 0;
    return ((parseInt(m[1], 10) * 3600 + parseInt(m[2], 10) * 60 +
             parseInt(m[3], 10)) * 1000) + parseInt(m[4], 10);
  }

  function parse(text) {
    var out = [];
    var lines = String(text || '').replace(/\r/g, '').split('\n');
    var i = 0;
    while (i < lines.length) {
      var line = lines[i];
      var m = line.match(/^(\d+:\d{2}:\d{2}[.,]\d{3})\s*-->\s*(\d+:\d{2}:\d{2}[.,]\d{3})/);
      if (!m) { i += 1; continue; }
      var start = parseTime(m[1]);
      var end = parseTime(m[2]);
      i += 1;
      var body = [];
      while (i < lines.length && lines[i] !== '') {
        body.push(lines[i]);
        i += 1;
      }
      if (end > start) out.push({ start: start, end: end, text: body.join('\n') });
      i += 1;
    }
    out.sort(function (a, b) { return a.start - b.start; });
    return out;
  }

  function ensureBox() {
    if (box) return;
    box = Koka.el('div', 'subs-overlay');
    document.body.appendChild(box);
  }

  function render(ms) {
    if (!enabled || !box) return;
    var found = null;
    for (var i = 0; i < cues.length; i++) {
      if (ms >= cues[i].start && ms <= cues[i].end) { found = cues[i]; break; }
      if (cues[i].start > ms) break;
    }
    if (found === lastCue) return;
    lastCue = found;
    Koka.clear(box);
    if (found) box.appendChild(document.createTextNode(found.text));
  }

  function load(url, done) {
    var xhr = new XMLHttpRequest();
    xhr.open('GET', url, true);
    xhr.timeout = 15000;
    xhr.onreadystatechange = function () {
      if (xhr.readyState !== 4) return;
      if (xhr.status >= 200 && xhr.status < 300) {
        cues = parse(xhr.responseText || '');
        enabled = cues.length > 0;
        ensureBox();
      } else {
        cues = [];
        enabled = false;
      }
      if (done) done(enabled);
    };
    xhr.ontimeout = function () { cues = []; enabled = false; if (done) done(false); };
    xhr.onerror = function () { cues = []; enabled = false; if (done) done(false); };
    xhr.send(null);
    return { abort: function () { try { xhr.abort(); } catch (e) {} } };
  }

  function update(ms) { if (enabled) render(ms); }

  function clear() {
    cues = [];
    lastCue = null;
    enabled = false;
    if (box) {
      if (box.parentNode) box.parentNode.removeChild(box);
      box = null;
    }
  }

  return { load: load, update: update, clear: clear, parse: parse };
})();
