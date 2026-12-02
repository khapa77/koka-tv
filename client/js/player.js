var Koka = window.Koka || {};

/* AVPlay wrapper for Tizen 3.0 (webapis.avplay 1.0).
   Order matters: open -> setListener -> setDisplayRect -> seekTo (IDLE) ->
   prepareAsync -> play. prepare() would block the UI thread. */
Koka.Player = (function () {
  var av = null;
  var objectEl = null;
  var state = 'NONE';
  var url = '';
  var position = 0;
  var duration = 0;
  var lastTick = 0;
  var retries = 0;
  var hooks = {};
  var watchdog = null;

  function now() { return (new Date()).getTime(); }

  function api() {
    if (!av) {
      if (window.webapis && window.webapis.avplay) av = window.webapis.avplay;
    }
    return av;
  }

  function ensureObject() {
    if (objectEl) return;
    var layer = document.getElementById('video-layer');
    objectEl = document.createElement('object');
    objectEl.setAttribute('type', 'application/avplayer');
    objectEl.id = 'avplayer';
    objectEl.style.width = '1920px';
    objectEl.style.height = '1080px';
    layer.appendChild(objectEl);
  }

  function listen() {
    api().setListener({
      onbufferingstart: function () { if (hooks.buffering) hooks.buffering(true); },
      onbufferingcomplete: function () { if (hooks.buffering) hooks.buffering(false); },
      oncurrentplaytime: function (ms) {
        lastTick = now();
        position = ms;
        if (hooks.time) hooks.time(ms);
      },
      onstreamcompleted: function () {
        try { api().stop(); } catch (e) {}
        state = 'IDLE';
        stopWatchdog();
        if (hooks.ended) hooks.ended();
      },
      onerror: function (type) {
        if (hooks.error) hooks.error(type);
        recover('onerror');
      },
      onevent: function () {},
      onsubtitlechange: function () {},
      ondrmevent: function () {}
    });
  }

  function startWatchdog() {
    stopWatchdog();
    lastTick = now();
    watchdog = setInterval(function () {
      if (state !== 'PLAYING') return;
      if (now() - lastTick > 15000) recover('stall');
    }, 5000);
  }

  function stopWatchdog() {
    if (watchdog) { clearInterval(watchdog); watchdog = null; }
  }

  function open(u, startMs, newHooks) {
    doOpen(u, startMs, newHooks, false);
  }

  function doOpen(u, startMs, newHooks, keepRetries) {
    hooks = newHooks || {};
    url = u;
    position = startMs || 0;
    if (!keepRetries) retries = 0;
    ensureObject();
    if (!api()) {
      if (hooks.fatal) hooks.fatal('AVPlay is not available (missing $WEBAPIS/webapis/webapis.js)');
      return;
    }

    try { api().stop(); } catch (e) {}
    try { api().close(); } catch (e) {}
    state = 'NONE';

    api().open(url);                 /* -> IDLE */
    listen();
    api().setDisplayRect(0, 0, 1920, 1080);
    try { api().setDisplayMethod('PLAYER_DISPLAY_MODE_LETTER_BOX'); } catch (e) {}
    if (position > 0) {
      try { api().seekTo(position); } catch (e) {}   /* IDLE: start offset */
    }

    state = 'IDLE';
    api().prepareAsync(function () {
      state = 'READY';
      try { duration = api().getDuration(); } catch (e) { duration = 0; }
      api().play();
      state = 'PLAYING';
      startWatchdog();
      if (hooks.ready) hooks.ready(duration);
    }, function (err) {
      state = 'IDLE';
      if (hooks.error) hooks.error(err);
      recover('prepare');
    });
  }

  function recover(reason) {
    if (retries >= 3) {
      stopWatchdog();
      if (hooks.fatal) hooks.fatal(reason);
      return;
    }
    retries += 1;
    var at = position || 0;
    if (hooks.recovering) hooks.recovering(retries);
    setTimeout(function () { doOpen(url, at, hooks, true); }, 1000 * retries);
  }

  function pause() {
    if (state !== 'PLAYING') return;
    try { api().pause(); state = 'PAUSED'; } catch (e) {}
  }

  function resume() {
    if (state !== 'PAUSED') return;
    try { api().play(); state = 'PLAYING'; lastTick = now(); } catch (e) {}
  }

  function toggle() {
    if (state === 'PLAYING') pause();
    else if (state === 'PAUSED') resume();
  }

  function seek(ms) {
    if (!api()) return;
    var target = Math.max(0, Math.min(ms, duration > 0 ? duration - 1000 : ms));
    try { api().seekTo(target); position = target; } catch (e) {}
  }

  function seekBy(delta) {
    seek((position || 0) + delta);
  }

  function tracks() {
    if (!api()) return [];
    try { return api().getTotalTrackInfo() || []; } catch (e) { return []; }
  }

  function selectAudio(index) {
    if (!api()) return;
    try { api().setSelectTrack('AUDIO', index); } catch (e) {}
  }

  function stop() {
    stopWatchdog();
    if (!api()) return;
    try { api().stop(); } catch (e) {}
    state = 'IDLE';
    position = 0;
  }

  function dispose() {
    stop();
    if (!api()) return;
    try { api().close(); } catch (e) {}
    state = 'NONE';
    if (objectEl && objectEl.parentNode) objectEl.parentNode.removeChild(objectEl);
    objectEl = null;
    if (hooks.ended) hooks.ended = null;
    hooks = {};
  }

  return {
    open: open, pause: pause, resume: resume, toggle: toggle,
    seek: seek, seekBy: seekBy, stop: stop, dispose: dispose,
    position: function () { return position; },
    duration: function () { return duration; },
    state: function () { return state; },
    tracks: tracks, selectAudio: selectAudio
  };
})();
