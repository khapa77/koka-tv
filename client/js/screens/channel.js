var Koka = window.Koka || {};

Koka.Router.add('channel', (function () {
  var mounted = false;
  var bodyEl = null;
  var req = null;

  function open(item) { Koka.Router.go('detail', { id: item.id }); }

  function mount(rootEl, params) {
    mounted = true;
    var id = (params && params.id) || '';
    rootEl.appendChild(Koka.UI.header([
      { label: 'Назад', onEnter: function () { Koka.Router.back(); } }
    ]));
    var content = Koka.el('div', 'content');
    bodyEl = Koka.el('div', 'library');
    bodyEl.appendChild(Koka.UI.status('Загрузка канала…', true));
    content.appendChild(bodyEl);
    rootEl.appendChild(content);

    if (!id) {
      Koka.clear(bodyEl);
      bodyEl.appendChild(Koka.UI.status('Канал не выбран', false));
      return;
    }
    req = Koka.Api.channel(id, function (res) {
      req = null;
      if (!mounted) return;
      Koka.clear(bodyEl);
      var items = res.items || [];
      if (!items.length) {
        bodyEl.appendChild(Koka.UI.status('Нет видео', false));
        return;
      }
      var name = items[0].channel || id;
      bodyEl.appendChild(Koka.el('div', 'detail-title', name));
      bodyEl.appendChild(Koka.UI.list(items, open));
      Koka.Focus.first();
    }, function (err) {
      req = null;
      if (!mounted) return;
      Koka.clear(bodyEl);
      bodyEl.appendChild(Koka.UI.status('Ошибка канала: ' + err.message, false));
    });
  }

  function unmount() {
    mounted = false;
    if (req) { req.abort(); req = null; }
  }

  return { mount: mount, unmount: unmount };
})());
