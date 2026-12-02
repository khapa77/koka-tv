var Koka = window.Koka || {};

Koka.Api = (function () {
  function base() {
    var saved = Koka.store.get('hub');
    return (saved || KokaConfig.hub).replace(/\/+$/, '');
  }

  function q(value) { return encodeURIComponent(String(value)); }

  function get(path, ok, err) {
    Koka.request({ method: 'GET', url: base() + path, ok: ok, error: err });
  }

  function send(method, path, body, ok, err) {
    Koka.request({ method: method, url: base() + path, body: body, ok: ok, error: err });
  }

  return {
    base: base,
    setBase: function (value) { Koka.store.set('hub', value); },

    search: function (query, ok, err) {
      get('/api/v1/search?q=' + q(query) + '&limit=20', ok, err);
    },
    trending: function (ok, err) { get('/api/v1/trending', ok, err); },
    video: function (id, ok, err) { get('/api/v1/videos/' + q(id), ok, err); },
    prepare: function (id, quality, ok, err) {
      send('POST', '/api/v1/videos/' + q(id) + '/prepare', { quality: String(quality) }, ok, err);
    },
    job: function (jobId, ok, err) { get('/api/v1/jobs/' + q(jobId), ok, err); },

    progress: function (id, positionMs, durationMs, ok, err) {
      send('PUT', '/api/v1/progress/' + q(id),
        { position_ms: Math.floor(positionMs || 0), duration_ms: Math.floor(durationMs || 0) }, ok, err);
    },

    history: function (ok, err) { get('/api/v1/history', ok, err); },
    favorites: function (ok, err) { get('/api/v1/favorites', ok, err); },
    addFavorite: function (id, ok, err) { send('PUT', '/api/v1/favorites/' + q(id), null, ok, err); },
    removeFavorite: function (id, ok, err) { send('DELETE', '/api/v1/favorites/' + q(id), null, ok, err); },
    health: function (ok, err) { get('/api/v1/health', ok, err); },

    thumb: function (item) {
      return base() + (item.thumb || ('/api/v1/thumb/' + item.id));
    }
  };
})();
