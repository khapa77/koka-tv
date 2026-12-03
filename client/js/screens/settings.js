var Koka = window.Koka || {};

Koka.Router.add('settings', (function () {
  var mounted = false;
  var root = null;
  var qualityEl = null;
  var hubValueEl = null;

  function exitApp() {
    try {
      if (window.tizen && tizen.application) {
        tizen.application.getCurrentApplication().exit();
      }
    } catch (e) { Koka.log('exit failed', e); }
  }

  function setQualityLabel() {
    var q = Koka.store.get('quality') || KokaConfig.defaultQuality;
    if (qualityEl) qualityEl.textContent = q + 'p';
  }

  function editHub() {
    Koka.Keyboard.open('Адрес хаба', Koka.Api.base(), function (value) {
      value = (value || '').replace(/^\s+|\s+$/g, '');
      if (!value) return;
      if (value.indexOf('http://') !== 0 && value.indexOf('https://') !== 0) value = 'http://' + value;
      Koka.Api.setBase(value.replace(/\/+$/, ''));
      if (hubValueEl) hubValueEl.textContent = Koka.Api.base();
      Koka.UI.toast('Сохранено: ' + Koka.Api.base());
    });
  }

  function cycleQuality() {
    var values = ['1080', '720', '480'];
    var cur = Koka.store.get('quality') || KokaConfig.defaultQuality;
    var idx = 0;
    for (var i = 0; i < values.length; i++) if (values[i] === cur) idx = i;
    var next = values[(idx + 1) % values.length];
    Koka.store.set('quality', next);
    setQualityLabel();
    Koka.UI.toast('Качество: ' + next + 'p');
  }

  function checkHealth() {
    Koka.Api.health(function (h) {
      var text;
      if (h.ready === false) {
        text = 'Источник не готов: ' + (h.source_error || 'unknown');
      } else {
        text = 'OK · yt-dlp: ' + (h.yt_dlp || 'нет') + ' · POT: ' + (h.pot ? 'да' : 'нет');
      }
      Koka.UI.toast(text, 4000);
    }, function (err) {
      Koka.UI.toast('Хаб недоступен: ' + err.message, 4000);
    });
  }

  function mount(rootEl) {
    mounted = true;
    root = rootEl;

    root.appendChild(Koka.UI.header([
      { label: 'Назад', onEnter: function () { Koka.Router.back(); } }
    ]));

    var content = Koka.el('div', 'content');
    var box = Koka.el('div', 'settings');

    var hub = Koka.el('div', 'set-item');
    hub.appendChild(Koka.el('span', null, 'Сервер'));
    hubValueEl = Koka.el('span', 'val', Koka.Api.base());
    hub.appendChild(hubValueEl);
    Koka.Focus.register(hub, editHub);
    box.appendChild(hub);

    var quality = Koka.el('div', 'set-item');
    quality.appendChild(Koka.el('span', null, 'Качество'));
    qualityEl = Koka.el('span', 'val', '');
    quality.appendChild(qualityEl);
    Koka.Focus.register(quality, cycleQuality);
    box.appendChild(quality);
    setQualityLabel();

    var health = Koka.el('div', 'set-item', 'Проверка связи');
    Koka.Focus.register(health, checkHealth);
    box.appendChild(health);

    var about = Koka.el('div', 'set-item');
    about.appendChild(Koka.el('span', null, 'О программе'));
    about.appendChild(Koka.el('span', 'val', 'Koka 0.1.0 · Tizen 3.0'));
    Koka.Focus.register(about, function () {
      Koka.UI.toast('Koka TV 0.1.0 · H.264 High@4.1 + AAC', 4000);
    });
    box.appendChild(about);

    var quit = Koka.el('div', 'set-item', 'Выход из приложения');
    Koka.Focus.register(quit, exitApp);
    box.appendChild(quit);

    content.appendChild(box);
    root.appendChild(content);
  }

  function unmount() { mounted = false; }

  return { mount: mount, unmount: unmount };
})());
