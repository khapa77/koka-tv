var Koka = window.Koka || {};

Koka.Router.add('player', (function () {
  var mounted = false;
  var root = null;
  var id = null;
  var video = null;
  var quality = '1080';
  var activeQuality = '';
  var osd = null;
  var titleEl = null;
  var subEl = null;
  var barFill = null;
  var timeEl = null;
  var hintEl = null;
  var statusEl = null;
  var timer = null;
  var pollTimer = null;
  var position = 0;
  var duration = 0;
  var failed = false;
  var started = false;
  var gen = 0;
  var videoReq = null;
  var prepareReq = null;
  var jobReq = null;
  var subsReq = null;
  var subsXhr = null;
  var sponsorReq = null;
  var segments = [];

  function urlFor(path) {
    if (!path) return '';
    if (path.indexOf('http://') === 0 || path.indexOf('https://') === 0) return path;
    return Koka.Api.base() + path;
  }

  function qualityFromUrl(url) {
    var match = String(url || '').match(/\/(\d+)\.mp4(?:\?|$)/);
    return match ? match[1] : '';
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

  function saveProgress() {
    if (!id || !started) return;
    var pos = Koka.Player.position() || position;
    var dur = Koka.Player.duration() || duration;
    if (pos <= 0 || dur <= 0) return;
    Koka.Api.progress(id, pos, dur, null, null);
  }

  function startTimer() {
    if (timer) clearInterval(timer);
    timer = setInterval(function () { saveProgress(); }, 10000);
  }

  function stopTimer() {
    if (timer) { clearInterval(timer); timer = null; }
  }

  function loadSubs(lang, fallback) {
    if (subsReq) { subsReq.abort(); subsReq = null; }
    subsReq = Koka.Api.subtitles(id, lang, function (res) {
      subsReq = null;
      if (!mounted) return;
      if (subsXhr) { try { subsXhr.abort(); } catch (e) {} }
      subsXhr = Koka.Subtitles.load(urlFor(res.url), function () {});
    }, function () {
      subsReq = null;
      if (!mounted) return;
      if (fallback && lang !== 'en') loadSubs('en', false);
    });
  }

  function loadExtras() {
    segments = [];
    Koka.Subtitles.clear();
    if (Koka.store.get('subtitles') === '1') {
      loadSubs(Koka.store.get('subtitle_lang') || 'ru', true);
    }
    if (Koka.store.get('sponsor') === '1' && sponsorReq === null) {
      sponsorReq = Koka.Api.sponsor(id, function (res) {
        sponsorReq = null;
        if (!mounted) return;
        segments = res.items || [];
      }, function () {
        sponsorReq = null;
        if (!mounted) return;
        segments = [];
      });
    }
  }

  function skipSponsor(ms) {
    for (var i = 0; i < segments.length; i++) {
      var seg = segments[i];
      if (seg.skipped) continue;
      if (ms >= seg.start_ms && ms < seg.end_ms - 400) {
        seg.skipped = true;
        Koka.Player.seek(seg.end_ms);
        return;
      }
    }
  }

  function start(url, at) {
    var myGen = gen;
    activeQuality = qualityFromUrl(url) || activeQuality;
    showStatus('Буферизация…', true);
    Koka.Player.open(url, at || 0, {
      ready: function (total) {
        if (myGen !== gen) return;
        hideStatus();
        started = true;
        duration = total || duration;
        updateTime(Koka.Player.position() || at, duration);
        startTimer();
      },
      time: function (ms) {
        if (myGen !== gen) return;
        started = true;
        hideStatus();
        updateTime(ms, Koka.Player.duration());
        Koka.Subtitles.update(ms);
        skipSponsor(ms);
      },
      buffering: function (on) {
        if (myGen !== gen) return;
        if (on) showStatus('Буферизация…', true);
        else hideStatus();
      },
      recovering: function (n) {
        if (myGen !== gen) return;
        showStatus('Восстановление (' + n + '/3)…', true);
      },
      fatal: function (reason) {
        if (myGen !== gen) return;
        fail('Воспроизведение остановлено: ' + reason);
      },
      ended: function () {
        if (myGen !== gen) return;
        saveProgress();
        stopTimer();
        Koka.Router.back();
      }
    });
  }

  function poll(jobId, q, at) {
    var myGen = gen;
    if (pollTimer) { clearTimeout(pollTimer); pollTimer = null; }
    jobReq = Koka.Api.job(jobId, function (job) {
      if (myGen !== gen || !mounted) return;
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
      var eta = job.eta_s ? (' · ~' + Math.ceil(job.eta_s) + ' с') : '';
      showStatus('Подготовка ' + q + 'p: ' + pct + '%' + eta, true);
      pollTimer = setTimeout(function () {
        pollTimer = null;
        if (myGen === gen && mounted) poll(jobId, q, at);
      }, 1000);
    }, function (err) {
      if (myGen !== gen || !mounted) return;
      fail('Хаб недоступен: ' + err.message);
    });
  }

  function chooseQuality(target) {
    if (!video || !video.qualities || !video.qualities.length) return String(target);
    var chosen = null;
    var lowest = null;
    for (var i = 0; i < video.qualities.length; i++) {
      var item = video.qualities[i];
      var height = parseInt(item.height, 10) || 0;
      if (!lowest || height < lowest.height) lowest = item;
      if (height <= target && (!chosen || height > chosen.height)) chosen = item;
    }
    if (!chosen) chosen = lowest;
    return chosen ? String(chosen.height) : String(target);
  }

  function prepare(q, at) {
    var myGen = gen;
    quality = chooseQuality(parseInt(q, 10) || 1080);
    if (prepareReq) { prepareReq.abort(); prepareReq = null; }
    showStatus('Подготовка ' + quality + 'p…', true);
    prepareReq = Koka.Api.prepare(id, quality, function (res) {
      if (myGen !== gen || !mounted) return;
      if (res.state === 'ready' && res.url) {
        activeQuality = res.quality ? String(res.quality) : activeQuality;
        start(urlFor(res.url), at);
        return;
      }
      poll(res.job_id, res.quality || quality, at);
    }, function (err) {
      if (myGen !== gen || !mounted) return;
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
        Koka.Router.replace('player', { id: id });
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
    var at = Koka.Player.position() || position;
    started = false;
    Koka.Player.dispose();
    prepare(q, at);
  }

  function menu() {
    var opts = [];
    opts.push({ label: Koka.Player.state() === 'PLAYING' ? 'Пауза' : 'Продолжить', action: 'toggle' });
    opts.push({ label: 'Качество', value: (activeQuality || quality) + 'p', action: 'quality' });
    var tracks = audioTracks();
    if (tracks.length > 1) {
      opts.push({ label: 'Звук',
                  value: (tracks[0].extra_info && tracks[0].extra_info.language) || '',
                  action: 'audio' });
    }
    opts.push({ label: (video && video.favorite) ? 'Убрать из избранного' : 'В избранное',
                action: 'favorite' });
    opts.push({ label: 'Выход', action: 'exit' });

    Koka.Overlay.show('Меню', opts, function (opt) {
      if (opt.action === 'toggle') { Koka.Player.toggle(); return; }
      if (opt.action === 'exit') { Koka.Router.back(); return; }
      if (opt.action === 'favorite') {
        var wasFavorite = !!(video && video.favorite);
        var done = function () {
          if (video) video.favorite = !wasFavorite;
          Koka.UI.toast(wasFavorite ? 'Удалено из избранного' : 'Добавлено в избранное');
        };
        var failed = function (err) {
          Koka.UI.toast('Не удалось: ' + err.message, 3000);
        };
        if (wasFavorite) Koka.Api.removeFavorite(id, done, failed);
        else Koka.Api.addFavorite(id, done, failed);
        return;
      }
      if (opt.action === 'quality') {
        var qs = [];
        if (video && video.qualities) {
          for (var i = 0; i < video.qualities.length; i++) {
            qs.push({ label: video.qualities[i].label,
                      value: video.qualities[i].vcodec,
                      height: video.qualities[i].height });
          }
        }
        if (!qs.length) return;
        Koka.Overlay.show('Качество', qs, function (pick) {
          if (String(pick.height) !== String(activeQuality)) changeQuality(pick.height);
        }, function () {});
        return;
      }
      if (opt.action === 'audio') {
        var list = [];
        var tracks = audioTracks();
        for (var j = 0; j < tracks.length; j++) {
          list.push({ label: (tracks[j].extra_info && tracks[j].extra_info.language) || ('Дорожка ' + j),
                      index: tracks[j].index });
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
    if (code === 19) { Koka.Player.pause(); return true; }          /* MediaPause */
    if (code === 415) { Koka.Player.resume(); return true; }        /* MediaPlay */
    if (code === 413) { saveProgress(); Koka.Player.stop(); Koka.Router.back(); return true; } /* MediaStop */
    if (code === 37 || code === 412) { Koka.Player.seekBy(-10000); return true; } /* Left / Rewind */
    if (code === 39 || code === 417) { Koka.Player.seekBy(10000); return true; } /* Right / FF */
    if (code === 38) { menu(); return true; }
    return false;
  }

  function mount(rootEl, params) {
    mounted = true;
    gen += 1;
    var myGen = gen;
    failed = false;
    started = false;
    activeQuality = '';
    root = rootEl;
    position = 0;
    duration = 0;
    id = params.id;
    document.body.classList.add('player-mode');
    buildOsd();
    showStatus('Загрузка…', true);

    videoReq = Koka.Api.video(id, function (data) {
      if (myGen !== gen || !mounted) return;
      video = data;
      titleEl.textContent = video.title || '';
      subEl.textContent = video.channel || '';
      loadExtras();
      quality = Koka.store.get('quality') || KokaConfig.defaultQuality;
      if (video.playback && video.playback.state === 'ready') {
        start(urlFor(video.playback.url), startPosition());
      } else {
        prepare(quality, startPosition());
      }
    }, function (err) {
      if (myGen !== gen || !mounted) return;
      fail('Не удалось получить видео: ' + err.message);
    });
  }

  function unmount() {
    mounted = false;
    gen += 1;
    if (videoReq) { videoReq.abort(); videoReq = null; }
    if (prepareReq) { prepareReq.abort(); prepareReq = null; }
    if (jobReq) { jobReq.abort(); jobReq = null; }
    if (subsReq) { subsReq.abort(); subsReq = null; }
    if (subsXhr) { try { subsXhr.abort(); } catch (e) {} subsXhr = null; }
    if (sponsorReq) { sponsorReq.abort(); sponsorReq = null; }
    if (pollTimer) { clearTimeout(pollTimer); pollTimer = null; }
    stopTimer();
    saveProgress();
    Koka.Subtitles.clear();
    segments = [];
    Koka.Player.dispose();
    document.body.classList.remove('player-mode');
  }

  return { mount: mount, unmount: unmount, onKey: onKey };
})());
