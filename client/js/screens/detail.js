var Koka = window.Koka || {};

Koka.Router.add('detail', (function () {
  var mounted = false;
  var root = null;
  var id = '';
  var video = null;
  var relatedItems = [];
  var videoReq = null;
  var relatedReq = null;
  var favReq = null;
  var statusEl = null;
  var bodyEl = null;

  function fmtMeta(item) {
    var parts = [];
    if (item.channel) parts.push(item.channel);
    if (item.duration_ms) parts.push(Koka.fmtTime(item.duration_ms));
    if (item.published) parts.push(item.published);
    return parts.join(' · ');
  }

  function favorite() {
    if (!video || favReq) return;
    var was = !!video.favorite;
    var done = function () {
      favReq = null;
      video.favorite = !was;
      Koka.UI.toast(was ? 'Удалено из избранного' : 'Добавлено в избранное');
      render();
    };
    var failed = function (err) {
      favReq = null;
      Koka.UI.toast('Не удалось: ' + err.message, 3000);
      render();
    };
    if (was) favReq = Koka.Api.removeFavorite(id, done, failed);
    else favReq = Koka.Api.addFavorite(id, done, failed);
  }

  function watch() {
    Koka.Router.go('player', { id: id });
  }

  function openRelated(item) {
    // Replace detail rather than growing the stack on every related hop.
    Koka.Router.replace('detail', { id: item.id });
  }

  function render() {
    if (!mounted) return;
    Koka.Focus.unregisterWithin(bodyEl);
    Koka.clear(bodyEl);
    if (statusEl && statusEl.parentNode) {
      statusEl.parentNode.removeChild(statusEl);
      statusEl = null;
    }
    if (!video) return;

    var hero = Koka.el('div', 'detail');
    var head = Koka.el('div', 'detail-head');
    head.appendChild(Koka.UI.thumb(video));
    var info = Koka.el('div', 'detail-info');
    info.appendChild(Koka.el('div', 'detail-title', video.title || id));
    info.appendChild(Koka.el('div', 'detail-meta', fmtMeta(video)));
    if (video.qualities && video.qualities.length) {
      var labels = [];
      for (var i = 0; i < video.qualities.length; i++) labels.push(video.qualities[i].label);
      info.appendChild(Koka.el('div', 'detail-meta', 'Доступно: ' + labels.join(' · ')));
    }
    var actions = Koka.el('div', 'detail-actions');
    var watchBtn = Koka.el('div', 'detail-btn', 'Смотреть');
    Koka.Focus.register(watchBtn, watch);
    actions.appendChild(watchBtn);
    var favBtn = Koka.el('div', 'detail-btn', video.favorite ? 'Убрать из избранного' : 'В избранное');
    Koka.Focus.register(favBtn, favorite);
    actions.appendChild(favBtn);
    if (video.channel_id) {
      var chBtn = Koka.el('div', 'detail-btn', 'Канал');
      Koka.Focus.register(chBtn, function () {
        Koka.Router.go('channel', { id: video.channel_id });
      });
      actions.appendChild(chBtn);
    }
    info.appendChild(actions);
    head.appendChild(info);
    hero.appendChild(head);
    bodyEl.appendChild(hero);

    if (relatedItems.length) {
      bodyEl.appendChild(Koka.UI.row('Похожие', relatedItems, openRelated));
    }
    var cur = Koka.Focus.current();
    if (!cur || !cur.el || !document.documentElement.contains(cur.el)) Koka.Focus.first();
  }

  function loadRelated() {
    relatedReq = Koka.Api.related(id, function (res) {
      relatedReq = null;
      if (!mounted) return;
      relatedItems = res.items || [];
      render();
    }, function () {
      relatedReq = null;
      if (!mounted) return;
      relatedItems = [];
      render();
    });
  }

  function mount(rootEl, params) {
    mounted = true;
    root = rootEl;
    id = (params && params.id) || '';
    video = null;
    relatedItems = [];
    root.appendChild(Koka.UI.header([
      { label: 'Назад', onEnter: function () { Koka.Router.back(); } }
    ]));
    var content = Koka.el('div', 'content');
    bodyEl = Koka.el('div', 'detail-body');
    statusEl = Koka.UI.status('Загрузка…', true);
    bodyEl.appendChild(statusEl);
    content.appendChild(bodyEl);
    root.appendChild(content);

    if (!id) {
      Koka.UI.toast('Не выбран ролик');
      return;
    }
    videoReq = Koka.Api.video(id, function (data) {
      videoReq = null;
      if (!mounted) return;
      video = data;
      render();
      loadRelated();
    }, function (err) {
      videoReq = null;
      if (!mounted) return;
      if (statusEl && statusEl.parentNode) statusEl.parentNode.removeChild(statusEl);
      statusEl = Koka.UI.status('Ошибка: ' + err.message, false);
      bodyEl.appendChild(statusEl);
    });
  }

  function unmount() {
    mounted = false;
    if (videoReq) { videoReq.abort(); videoReq = null; }
    if (relatedReq) { relatedReq.abort(); relatedReq = null; }
    if (favReq) { favReq.abort(); favReq = null; }
  }

  return { mount: mount, unmount: unmount };
})());
