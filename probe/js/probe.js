var results = [];
var media = [
  { label: 'MP4 1080p AVC', key: 'mp4_1080', expect: 'ok',
    detail: 'H.264 High@4.1 + AAC, progressive' },
  { label: 'MP4 720p AVC', key: 'mp4_720', expect: 'ok',
    detail: 'fallback quality' },
  { label: 'HLS fMP4', key: 'hls', expect: 'ok',
    detail: 'EXT-X-MAP, no PLAYLIST-TYPE' },
  { label: 'VP9 WebM', key: 'vp9', expect: 'fail',
    detail: 'must be rejected: no VP9 in 17TV_STANDARD' }
];

var selected = 0;
var running = false;
var lastLog = '';
var av = null;

function esc(text) {
  return String(text === undefined || text === null ? '' : text);
}

function add(name, status, detail) {
  var found = false;
  for (var i = 0; i < results.length; i++) {
    if (results[i].name === name) {
      results[i].status = status;
      results[i].detail = detail;
      found = true;
    }
  }
  if (!found) results.push({ name: name, status: status, detail: detail });
  render();
  log();
}

function log() {
  var payload = { ts: (new Date()).getTime(), results: results, media: media, lastKey: lastLog };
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

function testPlatform() {
  var version = 'n/a';
  try { version = webapis.avplay.getVersion(); } catch (e) { version = 'error: ' + e; }
  add('AVPlay version', version === 'n/a' ? 'FAIL' : 'PASS', version);

  try {
    var info = webapis.avplay.getCodecInfo();
    add('AVPlay codec info', 'PASS', JSON.stringify(info).slice(0, 180));
  } catch (e) {
    add('AVPlay codec info', 'SKIP', 'not supported: ' + e);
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

  request('GET', ProbeConfig.hub + '/api/v1/health', function (text) {
    var health = null;
    try { health = JSON.parse(text); } catch (e) {}
    add('Hub health', health && health.ok ? 'PASS' : 'FAIL',
      health ? ('yt-dlp: ' + (health.yt_dlp || 'нет') + ', POT: ' + (health.pot ? 'да' : 'нет')) : text.slice(0, 120));
  }, function (err) {
    add('Hub health', 'FAIL', err);
  });

  if (ProbeConfig.https) {
    request('GET', ProbeConfig.https + '/api/v1/health', function () {
      add('TLS handshake', 'PASS', 'https ok');
    }, function (err) {
      add('TLS handshake', 'FAIL', err);
    });
  } else {
    add('TLS handshake', 'SKIP', 'set ProbeConfig.https');
  }
}

function stopPlayer() {
  if (!av) return;
  try { av.stop(); } catch (e) {}
  try { av.close(); } catch (e) {}
}

function playMedia(item, done) {
  var url = ProbeConfig.hub + ProbeConfig[item.key];
  var startedAt = (new Date()).getTime();
  var advanced = false;
  var errored = false;
  var finished = false;

  stopPlayer();
  try {
    av = webapis.avplay;
    av.open(url);
    av.setListener({
      onbufferingstart: function () {},
      onbufferingcomplete: function () {},
      oncurrentplaytime: function (ms) { if (ms > 500) advanced = true; },
      onstreamcompleted: function () { finish('completed'); },
      onerror: function (type) { errored = true; finish('error ' + type); },
      onevent: function () {},
      onsubtitlechange: function () {},
      ondrmevent: function () {}
    });
    av.setDisplayRect(1240, 140, 620, 349);
    av.setDisplayMethod('PLAYER_DISPLAY_MODE_LETTER_BOX');
    av.prepareAsync(function () {
      try { av.play(); } catch (e) {}
    }, function (err) {
      errored = true;
      finish('prepare failed ' + err);
    });
  } catch (e) {
    errored = true;
    finish('open failed ' + e);
  }

  var timer = setTimeout(function () { finish('timeout'); }, 9000);

  function finish(reason) {
    if (finished) return;
    finished = true;
    clearTimeout(timer);
    var elapsed = (new Date()).getTime() - startedAt;
    var ok;
    if (item.expect === 'ok') ok = advanced && !errored;
    else ok = errored;
    add('playback: ' + item.label, ok ? 'PASS' : 'FAIL',
      reason + ', ' + elapsed + ' ms, position advanced: ' + (advanced ? 'yes' : 'no'));
    stopPlayer();
    if (done) done();
  }
}

function runSelected() {
  if (running) return;
  var index = selected;
  if (index >= results.length) {
    var m = media[index - results.length];
    running = true;
    add('playback: ' + m.label, 'SKIP', 'running…');
    setTimeout(function () {
      playMedia(m, function () { running = false; });
    }, 50);
  }
}

function onKey(event) {
  var code = event.keyCode;
  lastLog = code;

  var total = results.length + media.length;
  if (code === 38) { selected = (selected - 1 + total) % total; render(); }
  else if (code === 40) { selected = (selected + 1) % total; render(); }
  else if (code === 13) { runSelected(); }
  else if (code === 10009) {
    try { if (window.tizen && tizen.application) tizen.application.getCurrentApplication().exit(); } catch (e) {}
  }

  var keys = document.getElementById('keys');
  if (keys) keys.textContent = 'keydown: ' + code + ' · selected: ' + selected;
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
