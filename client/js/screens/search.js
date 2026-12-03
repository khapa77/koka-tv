var Koka = window.Koka || {};

Koka.Router.add('search', (function () {
  var mounted = false;
  var root = null;
  var query = '';
  var barValue = null;
  var resultsEl = null;
  var req = null;

  function play(item) {
    Koka.Router.go('detail', { id: item.id });
  }

  function openKeyboard() {
    Koka.Keyboard.open('Поиск на YouTube', query, function (value) {
      value = (value || '').replace(/^\s+|\s+$/g, '');
      if (!value) return;
      query = value;
      Koka.Router.setParams({ q: query });
      if (barValue) barValue.textContent = value;
      run();
    });
  }

  function run() {
    if (req) { req.abort(); req = null; }
    Koka.Focus.unregisterWithin(resultsEl);
    Koka.clear(resultsEl);
    resultsEl.appendChild(Koka.UI.status('Поиск…', true));

    req = Koka.Api.search(query, function (res) {
      req = null;
      if (!mounted) return;
      Koka.Focus.unregisterWithin(resultsEl);
      Koka.clear(resultsEl);
      var items = res.items || [];
      if (!items.length) {
        resultsEl.appendChild(Koka.UI.status('Ничего не найдено', false));
        return;
      }
      resultsEl.appendChild(Koka.UI.list(items, play));
      var first = resultsEl.getElementsByTagName('div');
      for (var i = 0; i < first.length; i++) {
        if (first[i].className === 'li') { Koka.Focus.focusElement(first[i]); break; }
      }
    }, function (err) {
      req = null;
      if (!mounted) return;
      Koka.Focus.unregisterWithin(resultsEl);
      Koka.clear(resultsEl);
      resultsEl.appendChild(Koka.UI.status('Ошибка поиска: ' + err.message, false));
    });
  }

  function mount(rootEl, params) {
    mounted = true;
    root = rootEl;
    query = (params && params.q) || '';

    root.appendChild(Koka.UI.header([
      { label: 'Назад', onEnter: function () { Koka.Router.back(); } }
    ]));

    var content = Koka.el('div', 'content');
    var box = Koka.el('div', 'settings');

    var bar = Koka.el('div', 'set-item');
    bar.appendChild(Koka.el('span', null, 'Запрос: '));
    barValue = Koka.el('span', 'val', query || 'нажмите OK');
    bar.appendChild(barValue);
    Koka.Focus.register(bar, openKeyboard);
    box.appendChild(bar);

    resultsEl = Koka.el('div', 'search-results');
    box.appendChild(resultsEl);
    content.appendChild(box);
    root.appendChild(content);

    if (query) run();
  }

  function unmount() {
    mounted = false;
    if (req) { req.abort(); req = null; }
  }

  return { mount: mount, unmount: unmount };
})());
