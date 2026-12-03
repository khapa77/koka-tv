var Koka = window.Koka || {};

Koka.Router.add('home', (function () {
  var mounted = false;
  var rowsEl = null;
  var statusEl = null;
  var requests = [];
  var data = { history: null, trending: null, favorites: null };

  function play(item) {
    Koka.Router.go('detail', { id: item.id });
  }

  function render() {
    if (!mounted) return;
    if (data.trending === null || data.favorites === null || data.history === null) return;

    var continueItems = [];
    for (var i = 0; i < data.history.length; i++) {
      var h = data.history[i];
      if (h.fraction > 0.05 && h.fraction < 0.95) continueItems.push(h);
    }

    Koka.Focus.unregisterWithin(rowsEl);
    Koka.clear(rowsEl);
    if (continueItems.length) rowsEl.appendChild(Koka.UI.row('Продолжить просмотр', continueItems.slice(0, 20), play));
    if (data.trending.length) rowsEl.appendChild(Koka.UI.row('В тренде', data.trending.slice(0, 20), play));
    if (data.favorites.length) rowsEl.appendChild(Koka.UI.row('Избранное', data.favorites.slice(0, 20), play));

    if (!rowsEl.firstChild) {
      rowsEl.appendChild(Koka.UI.status('Нет данных. Проверьте адрес хаба в настройках.', false));
    }
    if (statusEl && statusEl.parentNode) statusEl.parentNode.removeChild(statusEl);

    var cur = Koka.Focus.current();
    if (!cur || !cur.el || !document.documentElement.contains(cur.el)) Koka.Focus.first();
    Koka.Router.restoreFocus();
  }

  function mount(rootEl) {
    mounted = true;
    requests = [];
    data = { history: null, trending: null, favorites: null };

    rootEl.appendChild(Koka.UI.header([
      { label: 'Поиск', onEnter: function () { Koka.Router.go('search', {}); } },
      { label: 'История', onEnter: function () { Koka.Router.go('history', {}); } },
      { label: 'Избранное', onEnter: function () { Koka.Router.go('favorites', {}); } },
      { label: 'Настройки', onEnter: function () { Koka.Router.go('settings', {}); } }
    ]));

    var content = Koka.el('div', 'content');
    rowsEl = Koka.el('div', 'rows');
    statusEl = Koka.UI.status('Загрузка…', true);
    content.appendChild(rowsEl);
    content.appendChild(statusEl);
    rootEl.appendChild(content);

    requests.push(Koka.Api.trending(function (res) {
      data.trending = res.items || [];
      render();
    }, function () { data.trending = []; render(); }));

    requests.push(Koka.Api.history(function (res) {
      data.history = res.items || [];
      render();
    }, function () { data.history = []; render(); }));

    requests.push(Koka.Api.favorites(function (res) {
      data.favorites = res.items || [];
      render();
    }, function () { data.favorites = []; render(); }));
  }

  function unmount() {
    mounted = false;
    for (var i = 0; i < requests.length; i++) {
      try { requests[i].abort(); } catch (e) {}
    }
    requests = [];
  }

  return { mount: mount, unmount: unmount };
})());
