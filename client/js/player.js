var Koka = window.Koka || {};

/* AVPlay wrapper for Tizen 3.0 (webapis.avplay 1.0).
   Order matters: open -> setListener -> setDisplayRect -> seekTo (IDLE) ->
   prepareAsync -> play.  seekTo is asynchronous: prepareAsync starts only
   after its callback (or a short fallback), as Samsung requires. */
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
  var retryTimer = null;
  var retryResetTimer = null;
  var generation = 0;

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

  function clearRetry() {
    if (retryTimer) { clearTimeout(retryTimer); retryTimer = null; }
  }

  function clearReset() {
    if (retryResetTimer) { clearTimeout(retryResetTimer); retryResetTimer = null; }
  }

  function listen(gen) {
    api().setListener({
      onbufferingstart: function () {
        if (gen !== generation) return;
        if (hooks.buffering) hooks.buffering(true);
      },
      onbufferingcomplete: function () {
        if (gen !== generation) return;
        if (hooks.buffering) hooks.buffering(false);
      },
      oncurrentplaytime: function (ms) {
        if (gen !== generation) return;
        lastTick = now();
        position = ms;
        if (hooks.time) hooks.time(ms);
      },
      onstreamcompleted: function () {
        if (gen !== generation) return;
        try { api().stop(); } catch (e) {}
        state = 'IDLE';
        stopWatchdog();
        if (hooks.ended) hooks.ended();
      },
      onerror: function (type) {
        if (gen !== generation) return;
        if (hooks.error) hooks.error(type);
        recover(gen, 'onerror');
      },
      onevent: function () {},
      onsubtitlechange: function () {},
      ondrmevent: function () {}
    });
  }

  function startWatchdog(gen) {
    stopWatchdog();
    lastTick = now();
    watchdog = setInterval(function () {
      if (gen !== generation || state !== 'PLAYING') return;
      if (now() - lastTick > 15000) recover(gen, 'stall');
    }, 5000);
  }

  function stopWatchdog() {
    if (watchdog) { clearInterval(watchdog); watchdog = null; }
  }

  function scheduleRetryReset(gen) {
    clearReset();
    retryResetTimer = setTimeout(function () {
      if (gen === generation) retries = 0;
    }, 30000);
  }

  function open(u, startMs, newHooks) {
    doOpen(u, startMs, newHooks, false);
  }

  function doOpen(u, startMs, newHooks, keepRetries) {
    var gen = ++generation;
    clearRetry();
    clearReset();
    stopWatchdog();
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
    listen(gen);
    api().setDisplayRect(0, 0, 1920, 1080);
    try { api().setDisplayMethod('PLAYER_DISPLAY_MODE_LETTER_BOX'); } catch (e) {}

    state = 'IDLE';
    var started = false;
    var prepareTimer = null;

    function startPrepare() {
      if (started || gen !== generation) return;
      started = true;
      prepareTimer = setTimeout(function () {
        if (gen === generation && state !== 'PLAYING') recover(gen, 'prepare-timeout');
      }, 20000);
      api().prepareAsync(function () {
        if (gen !== generation) return;
        clearTimeout(prepareTimer);
        state = 'READY';
        try { duration = api().getDuration(); } catch (e) { duration = 0; }
        try {
          api().play();
        } catch (e) {
          state = 'IDLE';
          if (hooks.fatal) hooks.fatal('play failed: ' + e);
          return;
        }
        state = 'PLAYING';
        startWatchdog(gen);
        scheduleRetryReset(gen);
        if (hooks.ready) hooks.ready(duration);
      }, function (err) {
        if (gen !== generation) return;
        clearTimeout(prepareTimer);
        state = 'IDLE';
        if (hooks.error) hooks.error(err);
        recover(gen, 'prepare');
      });
    }

    if (position > 0) {
      /* Samsung: do not call another API until seekTo's callback fires. */
      var fallback = setTimeout(function () {
        if (gen === generation) startPrepare();
      }, 2500);
      try {
        api().seekTo(position, function () {
          if (gen !== generation) return;
          clearTimeout(fallback);
          startPrepare();
        }, function () {
          if (gen !== generation) return;
          clearTimeout(fallback);
          startPrepare();
        });
      } catch (e) {
        clearTimeout(fallback);
        startPrepare();
      }
    } else {
      startPrepare();
    }
  }

  function recover(gen, reason) {
    if (gen !== generation) return;
    if (retries >= 3) {
      stopWatchdog();
      if (hooks.fatal) hooks.fatal(reason);
      return;
    }
    retries += 1;
    var at = position || 0;
    if (hooks.recovering) hooks.recovering(retries);
    clearRetry();
    retryTimer = setTimeout(function () {
      retryTimer = null;
      if (gen !== generation) return;
      doOpen(url, at, hooks, true);
    }, 1000 * retries);
  }

  function pause() {
    if (state !== 'PLAYING') return;
    try { api().pause(); state = 'PAUSED'; } catch (e) {}
  }

  function resume() {
    if (state !== 'PAUSED') return;
    try {
      api().play();
      state = 'PLAYING';
      lastTick = now();
      scheduleRetryReset(generation);
    } catch (e) {}
  }

  function toggle() {
    if (state === 'PLAYING') pause();
    else if (state === 'PAUSED') resume();
  }

  function seek(ms) {
    if (!api()) return;
    var target = Math.max(0, Math.min(ms, duration > 0 ? duration - 1000 : ms));
    try {
      api().seekTo(target, function () { position = target; }, function () {});
    } catch (e) {}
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
    generation += 1;
    clearRetry();
    clearReset();
    stopWatchdog();
    if (!api()) return;
    try { api().stop(); } catch (e) {}
    state = 'IDLE';
    position = 0;
  }

  function dispose() {
    generation += 1;
    clearRetry();
    clearReset();
    stopWatchdog();
    if (api()) {
      try { api().stop(); } catch (e) {}
      try { api().close(); } catch (e) {}
    }
    state = 'NONE';
    position = 0;
    duration = 0;
    if (objectEl && objectEl.parentNode) objectEl.parentNode.removeChild(objectEl);
    objectEl = null;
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
