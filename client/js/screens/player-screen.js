var Koka = window.Koka || {};

Koka.Router.add('player', (function () {
  var mounted = false;
  var root = null;
  var id = null;
  var video = null;
  var quality = '1080';
  var osd = null;
  var titleEl = null;
  var subEl = null;
  var barFill = null;
  var timeEl = null;
  var hintEl = null;
  var statusEl = null;
  var timer = null;
  var position = 0;
  var duration = 0;
  var failed = false;

  function urlFor(path) {
    if (!path) return '';
    if (path.indexOf('http://') === 0 || path.indexOf('https://') === 0) return path;
    return Koka.Api.base() + path;
  }

  function startPosition() {
    if (!video || !video.progress) return 0;
    var pos = video.progress.position_ms || 0;
    var dur = video.progress.duration_ms || video.duration_ms || 0;
    if (dur > 0 && pos / dur > 0.95) return 0;
    return pos > 5000 ? pos : 0;
  }

  function showStatus(text, spinner) {
    hideStatus();
    statusEl = Koka.UI.status(text, spinner);
    root.appendChild(statusEl);
  }

  function hideStatus() {
    if (statusEl && statusEl.parentNode) statusEl.parentNode.removeChild(statusEl);
    statusEl = null;
  }

  function buildOsd() {
    osd = Koka.el('div', 'osd');
    var top = Koka.el('div', 'osd-top');
    titleEl = Koka.el('div', 'osd-title', '');
    subEl = Koka.el('div', 'osd-sub', '');
    top.appendChild(titleEl);
    top.appendChild(subEl);
    osd.appendChild(top);

    var bottom = Koka.el('div', 'osd-bottom');
    var bar = Koka.el('div', 'bar');
    barFill = Koka.el('div', 'bar-fill');
    bar.appendChild(barFill);
    bottom.appendChild(bar);
    var line = Koka.el('div', 'osd-line');
    timeEl = Koka.el('span', null, '0:00');
    line.appendChild(timeEl);
    var right = Koka.el('span', 'right', '');
    right.id = 'osd-right';
    line.appendChild(right);
    bottom.appendChild(line);
    osd.appendChild(bottom);

    hintEl = Koka.el('div', 'hint', 'OK — пауза · ← → — 10 с · ↑ — меню · Back — выход');
    osd.appendChild(hintEl);
    root.appendChild(osd);
  }

  function updateTime(ms, total) {
    position = ms;
    if (total) duration = total;
    if (timeEl) {
      timeEl.textContent = Koka.fmtTime(ms) + ' / ' + Koka.fmtTime(duration);
    }
    if (barFill && duration > 0) {
      barFill.style.width = Math.round((ms / duration) * 100) + '%';
    }
  }

  function saveProgress(final) {
    if (!id) return;
    var pos = Koka.Player.position() || position;
    var dur = Koka.Player.duration() || duration;
    Koka.Api.progress(id, pos, dur, null, null);
  }

  function startTimer() {
    if (timer) clearInterval(timer);
    timer = setInterval(function () { saveProgress(false); }, 10000);
  }

  function stopTimer() {
    if (timer) { clearInterval(timer); timer = null; }
  }

  function start(url, at) {
    showStatus('Буферизация…', true);
    Koka.Player.open(url, at || 0, {
      ready: function (total) {
        hideStatus();
        duration = total || duration;
        updateTime(Koka.Player.position() || at, duration);
        startTimer();
      },
      time: function (ms) { hideStatus(); updateTime(ms, Koka.Player.duration()); },
      buffering: function (on) {
        if (on) showStatus('Буферизация…', true);
        else hideStatus();
      },
      recovering: function (n) { showStatus('Восстановление (' + n + '/3)…', true); },
      fatal: function (reason) { fail('Воспроизведение остановлено: ' + reason); },
      ended: function () {
        saveProgress(true);
        stopTimer();
        Koka.Router.back();
      }
    });
  }

  function poll(jobId, q, at) {
    Koka.Api.job(jobId, function (job) {
      if (!mounted) return;
      if (job.state === 'ready') {
        var path = job.url || ('/media/' + id + '/' + q + '.mp4');
        start(urlFor(path), at);
        return;
      }
      if (job.state === 'failed') {
        fail('Ошибка подготовки: ' + (job.error || 'unknown'));
        return;
      }
      var pct = Math.round((job.progress || 0) * 100);
      showStatus('Подготовка ' + q + 'p: ' + pct + '%', true);
      setTimeout(function () { poll(jobId, q, at); }, 1000);
    }, function (err) {
      fail('Хаб недоступен: ' + err.message);
    });
  }

  function prepare(q, at) {
    quality = String(q);
    if (video) {
      var found = null;
      for (var i = 0; i < video.qualities.length; i++) {
        if (String(video.qualities[i].height) === quality) found = video.qualities[i];
      }
      if (!found) {
        quality = String(video.qualities[0].height);
      }
    }
    showStatus('Подготовка ' + quality + 'p…', true);
    Koka.Api.prepare(id, quality, function (res) {
      if (!mounted) return;
      if (res.state === 'ready' && res.url) { start(urlFor(res.url), at); return; }
      poll(res.job_id, quality, at);
    }, function (err) {
      fail('Не удалось подготовить видео: ' + err.message);
    });
  }

  function fail(message) {
    failed = true;
    hideStatus();
    stopTimer();
    Koka.Overlay.show('Ошибка', [
      { label: 'Повторить' },
      { label: 'Выход' }
    ], function (opt) {
      if (opt.label === 'Повторить') {
        failed = false;
        Koka.Router.go('player', { id: id });
      } else {
        Koka.Router.back();
      }
    }, function () { Koka.Router.back(); });
    showStatus(message, false);
  }

  function audioTracks() {
    var all = Koka.Player.tracks();
    var out = [];
    for (var i = 0; i < all.length; i++) {
      if (all[i].type === 'AUDIO') out.push(all[i]);
    }
    return out;
  }

  function changeQuality(q) {
    var at = Koka.Player.position();
    Koka.Player.dispose();
    prepare(q, at);
  }

  function menu() {
    var opts = [];
    opts.push({ label: Koka.Player.state() === 'PLAYING' ? 'Пауза' : 'Продолжить', action: 'toggle' });
    opts.push({ label: 'Качество', value: quality + 'p', action: 'quality' });
    var tracks = audioTracks();
    if (tracks.length > 1) opts.push({ label: 'Звук', value: (tracks[0].extra_info && tracks[0].extra_info.language) || '', action: 'audio' });
    opts.push({ label: 'Выход', action: 'exit' });

    Koka.Overlay.show('Меню', opts, function (opt) {
      if (opt.action === 'toggle') { Koka.Player.toggle(); return; }
      if (opt.action === 'exit') { Koka.Router.back(); return; }
      if (opt.action === 'quality') {
        var qs = [];
        for (var i = 0; i < video.qualities.length; i++) {
          qs.push({ label: video.qualities[i].label, value: video.qualities[i].vcodec, height: video.qualities[i].height });
        }
        Koka.Overlay.show('Качество', qs, function (pick) {
          if (String(pick.height) !== quality) changeQuality(pick.height);
        }, function () {});
        return;
      }
      if (opt.action === 'audio') {
        var tracks = audioTracks();
        var list = [];
        for (var j = 0; j < tracks.length; j++) {
          list.push({ label: (tracks[j].extra_info && tracks[j].extra_info.language) || ('Дорожка ' + j), index: tracks[j].index });
        }
        Koka.Overlay.show('Аудиодорожка', list, function (pick) {
          Koka.Player.selectAudio(pick.index);
          Koka.UI.toast('Аудиодорожка выбрана');
        }, function () {});
      }
    }, function () {});
  }

  function onKey(code) {
    if (failed) return false;
    if (code === 10009) { Koka.Router.back(); return true; }
    if (code === 13 || code === 10252) { Koka.Player.toggle(); return true; }
    if (code === 37) { Koka.Player.seekBy(-10000); return true; }
    if (code === 39) { Koka.Player.seekBy(10000); return true; }
    if (code === 38) { menu(); return true; }
    return false;
  }

  function mount(rootEl, params) {
    mounted = true;
    failed = false;
    root = rootEl;
    position = 0;
    duration = 0;
    id = params.id;
    document.body.classList.add('player-mode');
    buildOsd();
    showStatus('Загрузка…', true);

    Koka.Api.video(id, function (data) {
      if (!mounted) return;
      video = data;
      titleEl.textContent = video.title || '';
      subEl.textContent = video.channel || '';
      quality = Koka.store.get('quality') || KokaConfig.defaultQuality;
      if (video.playback && video.playback.state === 'ready') {
        start(urlFor(video.playback.url), startPosition());
      } else {
        prepare(quality, startPosition());
      }
    }, function (err) {
      fail('Не удалось получить видео: ' + err.message);
    });
  }

  function unmount() {
    mounted = false;
    stopTimer();
    saveProgress(true);
    Koka.Player.dispose();
    document.body.classList.remove('player-mode');
  }

  return { mount: mount, unmount: unmount, onKey: onKey };
})());
