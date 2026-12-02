var Koka = window.Koka || {};

(function () {
  function exitApp() {
    try {
      if (window.tizen && tizen.application) {
        tizen.application.getCurrentApplication().exit();
      }
    } catch (e) { Koka.log('exit failed', e); }
  }

  function registerKeys() {
    try {
      if (!window.tizen || !tizen.tvinputdevice) return;
      var keys = ['MediaPlayPause', 'MediaPlay', 'MediaPause', 'MediaStop',
                  'MediaRewind', 'MediaFastForward'];
      for (var i = 0; i < keys.length; i++) {
        try { tizen.tvinputdevice.registerKey(keys[i]); } catch (e) {}
      }
    } catch (e) {}
  }

  function onKeyDown(event) {
    var code = event.keyCode;

    if (Koka.Keyboard.isOpen()) { Koka.Keyboard.key(code); event.preventDefault(); return; }
    if (Koka.Overlay.isOpen()) { Koka.Overlay.key(code); event.preventDefault(); return; }
    if (Koka.Router.onKey(code)) { event.preventDefault(); return; }

    if (code >= 37 && code <= 40) { Koka.Focus.move(code); event.preventDefault(); }
    else if (code === 13) { Koka.Focus.activate(); event.preventDefault(); }
    else if (code === 10009) {
      if (!Koka.Router.back()) exitApp();
      event.preventDefault();
    }
  }

  window.onload = function () {
    registerKeys();
    document.addEventListener('keydown', onKeyDown, false);
    Koka.Router.go('home');
  };
})();
