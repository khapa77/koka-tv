var Koka = window.Koka || {};

Koka.Router.add('favorites', (function () {
  var mounted = false;
  var bodyEl = null;
  var req = null;

  function open(item) { Koka.Router.go('detail', { id: item.id }); }

  function mount(rootEl) {
    mounted = true;
    rootEl.appendChild(Koka.UI.header([
      { label: 'Назад', onEnter: function () { Koka.Router.back(); } }
    ]));
    var content = Koka.el('div', 'content');
    bodyEl = Koka.el('div', 'library');
    bodyEl.appendChild(Koka.UI.status('Загрузка…', true));
    content.appendChild(bodyEl);
    rootEl.appendChild(content);

    req = Koka.Api.favorites(function (res) {
      req = null;
      if (!mounted) return;
      Koka.clear(bodyEl);
      var items = res.items || [];
      if (!items.length) {
        bodyEl.appendChild(Koka.UI.status('Избранное пусто', false));
        return;
      }
      bodyEl.appendChild(Koka.UI.list(items, open));
      Koka.Focus.first();
    }, function (err) {
      req = null;
      if (!mounted) return;
      Koka.clear(bodyEl);
      bodyEl.appendChild(Koka.UI.status('Ошибка: ' + err.message, false));
    });
  }

  function unmount() {
    mounted = false;
    if (req) { req.abort(); req = null; }
  }

  return { mount: mount, unmount: unmount };
})());
