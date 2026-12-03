var results = [];
var media = [
  { label: 'MP4 1080p AVC', key: 'mp4_1080', expect: 'ok', seekTo: 5000,
    detail: 'H.264 High@4.1 + AAC, seek to 5 s' },
  { label: 'MP4 720p AVC', key: 'mp4_720', expect: 'ok',
    detail: 'fallback quality' },
  { label: 'HLS fMP4', key: 'hls', expect: 'ok',
    detail: 'EXT-X-MAP, no PLAYLIST-TYPE' },
  { label: 'Two audio tracks', key: 'two_audio', expect: 'ok', tracks: 2,
    detail: 'getTotalTrackInfo must report two AUDIO streams' },
  { label: 'VP9 video only', key: 'vp9_video', expect: 'fail',
    detail: 'must be rejected: no VP9 in 17TV_STANDARD' },
  { label: 'VP9 + Opus', key: 'vp9', expect: 'fail',
    detail: 'container/codec rejection, separate from VP9-only' }
];

var selected = 0;
var running = false;
var lastLog = '';
var av = null;
var objectEl = null;
var pendingAsync = 0;

function esc(text) {
  return String(text === undefined || text === null ? '' : text);
}

function asyncStart() { pendingAsync += 1; render(); }
function asyncDone() { pendingAsync = Math.max(0, pendingAsync - 1); render(); }

function add(name, status, detail) {
  var found = false;
  var oldLen = results.length;
  for (var i = 0; i < results.length; i++) {
    if (results[i].name === name) {
      results[i].status = status;
      results[i].detail = detail;
      found = true;
    }
  }
  if (!found) {
    results.push({ name: name, status: status, detail: detail });
    /* Media rows are addressed after the results; adding a result shifts
       every media index by one.  Keep the current selection on its row. */
    if (selected >= oldLen) selected += 1;
  }
  render();
  log();
}

function log() {
  var payload = { ts: (new Date()).getTime(), results: results, media: media,
                  lastKey: lastLog, pendingAsync: pendingAsync };
  try { console.log('PROBE ' + JSON.stringify(payload)); } catch (e) {}
}

function render() {
  var list = document.getElementById('list');
  while (list.firstChild) list.removeChild(list.firstChild);

  for (var i = 0; i < results.length; i++) {
    var r = results[i];
    var row = document.createElement('div');
    row.className = 'row' + (i === selected ? ' focused' : '');
    var name = document.createElement('span');
    name.className = 'name';
    name.appendChild(document.createTextNode(r.name));
    var st = document.createElement('span');
    st.className = 'st ' + r.status.toLowerCase();
    st.appendChild(document.createTextNode(r.status));
    var det = document.createElement('span');
    det.className = 'det';
    det.appendChild(document.createTextNode(esc(r.detail)));
    row.appendChild(name);
    row.appendChild(st);
    row.appendChild(det);
    list.appendChild(row);
  }

  for (var j = 0; j < media.length; j++) {
    var m = media[j];
    var mr = document.createElement('div');
    mr.className = 'row' + ((results.length + j) === selected ? ' focused' : '');
    var mn = document.createElement('span');
    mn.className = 'name';
    mn.appendChild(document.createTextNode('▶ ' + m.label));
    var md = document.createElement('span');
    md.className = 'det';
    md.appendChild(document.createTextNode(m.detail));
    mr.appendChild(mn);
    mr.appendChild(md);
    list.appendChild(mr);
  }
}

function request(method, url, onOk, onErr) {
  var xhr = new XMLHttpRequest();
  xhr.open(method, url, true);
  xhr.timeout = 8000;
  xhr.onreadystatechange = function () {
    if (xhr.readyState !== 4) return;
    if (xhr.status >= 200 && xhr.status < 300) { if (onOk) onOk(xhr.responseText); }
    else if (onErr) onErr('HTTP ' + xhr.status);
  };
  xhr.ontimeout = function () { if (onErr) onErr('timeout'); };
  xhr.onerror = function () { if (onErr) onErr('network error'); };
  xhr.send(null);
}

/* A media URL must be deliverable before a codec result means anything:
   a 404/HTML page or a network error is not evidence that the TV lacks
   VP9.  HEAD first, then a one-byte Range GET for servers without HEAD. */
function preflight(url, done) {
  var finished = false;
  function finish(ok, detail) {
    if (finished) return;
    finished = true;
    done(ok, detail || '');
  }

  function probeGet() {
    var get = new XMLHttpRequest();
    get.open('GET', url, true);
    get.setRequestHeader('Range', 'bytes=0-0');
    get.timeout = 8000;
    get.onreadystatechange = function () {
      if (get.readyState !== 4 || finished) return;
      var type = String(get.getResponseHeader('Content-Type') || '').toLowerCase();
      var okType = !type || type.indexOf('video/') === 0 ||
                   type.indexOf('application/octet-stream') === 0 ||
                   type.indexOf('binary/octet-stream') === 0;
      if ((get.status === 200 || get.status === 206) && okType) finish(true, '');
      else finish(false, 'HTTP ' + get.status + (type ? ' ' + type : ''));
    };
    get.ontimeout = function () { finish(false, 'timeout'); };
    get.onerror = function () { finish(false, 'network error'); };
    get.send(null);
  }

  var head = new XMLHttpRequest();
  head.open('HEAD', url, true);
  head.timeout = 8000;
  head.onreadystatechange = function () {
    if (head.readyState !== 4 || finished) return;
    var type = String(head.getResponseHeader('Content-Type') || '').toLowerCase();
    var okType = !type || type.indexOf('video/') === 0 ||
                 type.indexOf('application/octet-stream') === 0 ||
                 type.indexOf('binary/octet-stream') === 0;
    if ((head.status === 200 || head.status === 206) && okType) finish(true, '');
    else if (head.status === 405 || head.status === 501) probeGet();
    else finish(false, 'HTTP ' + head.status + (type ? ' ' + type : ''));
  };
  head.ontimeout = function () { finish(false, 'timeout'); };
  head.onerror = function () { finish(false, 'network error'); };
  head.send(null);
}

function testPlatform() {
  var hasAv = !!(window.webapis && webapis.avplay);
  var version = 'n/a';
  if (hasAv) {
    try { version = webapis.avplay.getVersion(); }
    catch (e) { version = 'error: ' + e; }
  }
  var versionOk = hasAv && version && version !== 'n/a' &&
                  String(version).indexOf('error') !== 0;
  add('AVPlay version', versionOk ? 'PASS' : 'FAIL',
      hasAv ? String(version) : 'webapis.avplay is missing');

  if (hasAv) {
    try {
      var info = webapis.avplay.getCodecInfo();
      add('AVPlay codec info', 'PASS', JSON.stringify(info).slice(0, 180));
    } catch (e) {
      add('AVPlay codec info', 'SKIP', 'not available: ' + e);
    }
  } else {
    add('AVPlay codec info', 'SKIP', 'webapis.avplay is missing');
  }

  add('Promise', typeof Promise !== 'undefined' ? 'PASS' : 'FAIL', typeof Promise);
  add('fetch', typeof fetch !== 'undefined' ? 'PASS' : 'FAIL', typeof fetch);
  add('Object.assign', typeof Object.assign !== 'undefined' ? 'PASS' : 'FAIL', typeof Object.assign);
  add('localStorage', (function () {
    try { localStorage.setItem('probe', '1'); localStorage.removeItem('probe'); return true; }
    catch (e) { return false; }
  })() ? 'PASS' : 'FAIL', 'read/write');

  var grid = false;
  var flex = false;
  var gap = false;
  try {
    grid = window.CSS && CSS.supports ? CSS.supports('display', 'grid') : false;
    flex = window.CSS && CSS.supports ? CSS.supports('display', 'flex') : false;
    gap = window.CSS && CSS.supports ? CSS.supports('gap', '8px') : false;
  } catch (e) {}
  add('CSS grid', grid ? 'FAIL' : 'PASS', 'expected unsupported');
  add('CSS flex', flex ? 'PASS' : 'FAIL', 'expected supported');
  add('CSS flex gap', gap ? 'FAIL' : 'PASS', 'expected unsupported');

  asyncStart();
  request('GET', ProbeConfig.hub + '/api/v1/health', function (text) {
    var health = null;
    try { health = JSON.parse(text); } catch (e) {}
    add('Hub health', health && health.ok ? 'PASS' : 'FAIL',
      health ? ('ready: ' + (health.ready ? 'yes' : 'no') +
                ', yt-dlp: ' + (health.yt_dlp || 'нет') +
                ', POT: ' + (health.pot ? 'да' : 'нет')) : text.slice(0, 120));
    asyncDone();
  }, function (err) {
    add('Hub health', 'FAIL', err);
    asyncDone();
  });

  if (ProbeConfig.https) {
    asyncStart();
    request('GET', ProbeConfig.https + '/api/v1/health', function () {
      add('TLS handshake', ProbeConfig.httpsExpectFail ? 'FAIL' : 'PASS',
          ProbeConfig.httpsExpectFail ? 'unexpected success' : 'https ok; cipher not verified');
      asyncDone();
    }, function (err) {
      add('TLS handshake', ProbeConfig.httpsExpectFail ? 'PASS' : 'FAIL', err);
      asyncDone();
    });
  } else {
    add('TLS handshake', 'SKIP', 'set ProbeConfig.https');
  }
}

function ensureObject() {
  var host = document.getElementById('video');
  if (objectEl || !host) return;
  objectEl = document.createElement('object');
  objectEl.setAttribute('type', 'application/avplayer');
  objectEl.id = 'av-player';
  objectEl.style.width = '620px';
  objectEl.style.height = '349px';
  host.appendChild(objectEl);
}

function stopPlayer() {
  if (!av) return;
  try { av.stop(); } catch (e) {}
  try { av.close(); } catch (e) {}
}

function playMedia(item, done) {
  if (!window.webapis || !webapis.avplay) {
    add('playback: ' + item.label, 'SKIP', 'AVPlay is not available');
    if (done) done();
    return;
  }
  ensureObject();
  var url = ProbeConfig.hub + ProbeConfig[item.key];
  var startedAt = (new Date()).getTime();
  var bufferingDone = false;
  var maxMs = 0;
  var errored = false;
  var finished = false;
  var seekRequested = false;
  var seekOk = false;
  var trackCount = 0;
  var tracksRead = false;
  var preflightOk = false;
  var preflightDetail = '';
  var timer = null;

  stopPlayer();

  preflight(url, function (ok, detail) {
    if (finished) return;
    preflightDetail = detail || '';
    preflightOk = ok;
    if (!ok) {
      finish('preflight failed');
      return;
    }
    startPlayback();
  });

  function startPlayback() {
    timer = setTimeout(function () { finish('timeout'); }, 15000);
    try {
      av = webapis.avplay;
      av.open(url);
      av.setListener({
        onbufferingstart: function () {},
        onbufferingcomplete: function () { bufferingDone = true; },
        oncurrentplaytime: function (ms) {
          if (ms > maxMs) maxMs = ms;
          if (item.tracks && !tracksRead && ms > 1000) {
            tracksRead = true;
            try {
              var all = av.getTotalTrackInfo() || [];
              for (var i = 0; i < all.length; i++) {
                if (all[i].type === 'AUDIO') trackCount += 1;
              }
            } catch (e) { trackCount = 0; }
          }
          if (item.seekTo && !seekRequested && ms > 800) {
            seekRequested = true;
            try {
              av.seekTo(item.seekTo, function () { seekOk = true; },
                        function () { seekOk = false; });
            } catch (e) { seekOk = false; }
          }
        },
        onstreamcompleted: function () { finish('completed'); },
        onerror: function (type) { errored = true; finish('error ' + type); },
        onevent: function () {},
        onsubtitlechange: function () {},
        ondrmevent: function () {}
      });
      av.setDisplayRect(1240, 140, 620, 349);
      av.setDisplayMethod('PLAYER_DISPLAY_MODE_LETTER_BOX');
      av.prepareAsync(function () {
        try { av.play(); } catch (e) {
          errored = true;
          finish('play failed ' + e);
        }
      }, function (err) {
        errored = true;
        finish('prepare failed ' + err);
      });
    } catch (e) {
      errored = true;
      finish('open failed ' + e);
      return;
    }
  }

  function finish(reason) {
    if (finished) return;
    finished = true;
    if (timer) { clearTimeout(timer); timer = null; }
    var elapsed = (new Date()).getTime() - startedAt;
    var ok;
    if (!preflightOk) {
      ok = false;
    } else if (item.expect === 'ok') {
      ok = !errored && bufferingDone && maxMs >= (item.minMs || 3000);
      if (item.seekTo) ok = ok && seekOk && maxMs >= item.seekTo + 500;
      if (item.tracks) ok = ok && trackCount >= item.tracks;
    } else {
      ok = errored;
    }
    var detail = reason + ', ' + elapsed + ' ms, max position: ' + maxMs;
    if (item.tracks) detail += ', AUDIO tracks: ' + trackCount;
    if (item.seekTo) detail += ', seek ok: ' + (seekOk ? 'yes' : 'no');
    if (preflightDetail) detail += ', preflight: ' + preflightDetail;
    add('playback: ' + item.label, ok ? 'PASS' : 'FAIL', detail);
    stopPlayer();
    if (done) done();
  }
}

function runSelected() {
  if (running || pendingAsync > 0) return;
  var index = selected;
  if (index < results.length) return;
  var item = media[index - results.length];
  if (!item) return;
  running = true;
  add('playback: ' + item.label, 'SKIP', 'running…');
  setTimeout(function () {
    playMedia(item, function () { running = false; });
  }, 50);
}

function onKey(event) {
  var code = event.keyCode;
  lastLog = code;
  try { console.log('PROBEKEY ' + code); } catch (e) {}

  var total = results.length + media.length;
  if (code === 38) { selected = (selected - 1 + total) % total; render(); }
  else if (code === 40) { selected = (selected + 1) % total; render(); }
  else if (code === 13) { runSelected(); }
  else if (code === 10009) {
    try { if (window.tizen && tizen.application) tizen.application.getCurrentApplication().exit(); } catch (e) {}
  }

  var keys = document.getElementById('keys');
  if (keys) keys.textContent = 'keydown: ' + code + ' · selected: ' + selected +
                               ' · pending: ' + pendingAsync;
  event.preventDefault();
  return false;
}

window.onload = function () {
  try {
    if (window.tizen && tizen.tvinputdevice) {
      var names = ['MediaPlayPause', 'MediaPlay', 'MediaPause', 'MediaStop',
                   'MediaRewind', 'MediaFastForward'];
      for (var i = 0; i < names.length; i++) {
        try { tizen.tvinputdevice.registerKey(names[i]); } catch (e) {}
      }
    }
  } catch (e) {}

  document.addEventListener('keydown', onKey, false);
  testPlatform();
  render();
  log();
};
