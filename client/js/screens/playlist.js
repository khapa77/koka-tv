var Koka = window.Koka || {};

Koka.Router.add('playlist', (function () {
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
    bodyEl.appendChild(Koka.UI.status('Загрузка плейлиста…', true));
    content.appendChild(bodyEl);
    rootEl.appendChild(content);

    if (!id) {
      Koka.clear(bodyEl);
      bodyEl.appendChild(Koka.UI.status('Плейлист не выбран', false));
      return;
    }
    req = Koka.Api.playlist(id, function (res) {
      req = null;
      if (!mounted) return;
      Koka.clear(bodyEl);
      var items = res.items || [];
      if (!items.length) {
        bodyEl.appendChild(Koka.UI.status('Плейлист пуст', false));
        return;
      }
      bodyEl.appendChild(Koka.el('div', 'detail-title', 'Плейлист'));
      bodyEl.appendChild(Koka.UI.list(items, open));
      Koka.Focus.first();
    }, function (err) {
      req = null;
      if (!mounted) return;
      Koka.clear(bodyEl);
      bodyEl.appendChild(Koka.UI.status('Ошибка плейлиста: ' + err.message, false));
    });
  }

  function unmount() {
    mounted = false;
    if (req) { req.abort(); req = null; }
  }

  return { mount: mount, unmount: unmount };
})());
