var Koka = window.Koka || {};

Koka.Api = (function () {
  function base() {
    var saved = Koka.store.get('hub');
    return (saved || KokaConfig.hub).replace(/\/+$/, '');
  }

  function q(value) { return encodeURIComponent(String(value)); }

  function get(path, ok, err, opts) {
    opts = opts || {};
    opts.method = 'GET';
    opts.url = base() + path;
    opts.ok = ok;
    opts.error = err;
    return Koka.request(opts);
  }

  function send(method, path, body, ok, err, opts) {
    opts = opts || {};
    opts.method = method;
    opts.url = base() + path;
    opts.body = body;
    opts.ok = ok;
    opts.error = err;
    return Koka.request(opts);
  }

  return {
    base: base,
    setBase: function (value) { Koka.store.set('hub', value); },

    search: function (query, ok, err) {
      return get('/api/v1/search?q=' + q(query) + '&limit=20', ok, err,
                 { timeout: 45000, retries: 2 });
    },
    trending: function (ok, err) {
      return get('/api/v1/trending', ok, err, { timeout: 30000, retries: 2 });
    },
    video: function (id, ok, err) {
      return get('/api/v1/videos/' + q(id), ok, err, { timeout: 45000, retries: 1 });
    },
    related: function (id, ok, err) {
      return get('/api/v1/videos/' + q(id) + '/related', ok, err, { timeout: 30000, retries: 1 });
    },
    channel: function (id, ok, err) {
      return get('/api/v1/channels/' + q(id), ok, err, { timeout: 30000, retries: 1 });
    },
    playlist: function (id, ok, err) {
      return get('/api/v1/playlists/' + q(id), ok, err, { timeout: 30000, retries: 1 });
    },
    suggest: function (query, ok, err) {
      return get('/api/v1/suggest?q=' + q(query), ok, err, { timeout: 6000, retries: 1 });
    },
    subtitles: function (id, lang, ok, err) {
      return get('/api/v1/subtitles/' + q(id) + '?lang=' + q(lang || 'en'), ok, err,
                 { timeout: 45000, retries: 1 });
    },
    sponsor: function (id, ok, err) {
      return get('/api/v1/sponsor/' + q(id), ok, err, { timeout: 10000, retries: 1 });
    },
    prepare: function (id, quality, ok, err) {
      return send('POST', '/api/v1/videos/' + q(id) + '/prepare',
                  { quality: String(quality) }, ok, err, { timeout: 20000 });
    },
    job: function (jobId, ok, err) {
      return get('/api/v1/jobs/' + q(jobId), ok, err, { timeout: 8000, retries: 1 });
    },

    progress: function (id, positionMs, durationMs, ok, err) {
      return send('PUT', '/api/v1/progress/' + q(id),
                  { position_ms: Math.floor(positionMs || 0), duration_ms: Math.floor(durationMs || 0) },
                  ok, err, { timeout: 8000 });
    },

    history: function (ok, err) {
      return get('/api/v1/history', ok, err, { timeout: 10000, retries: 1 });
    },
    favorites: function (ok, err) {
      return get('/api/v1/favorites', ok, err, { timeout: 10000, retries: 1 });
    },
    addFavorite: function (id, ok, err) {
      return send('PUT', '/api/v1/favorites/' + q(id), null, ok, err, { timeout: 10000 });
    },
    removeFavorite: function (id, ok, err) {
      return send('DELETE', '/api/v1/favorites/' + q(id), null, ok, err, { timeout: 10000 });
    },
    health: function (ok, err) {
      return get('/api/v1/health', ok, err, { timeout: 5000, retries: 1 });
    },

    thumb: function (item) {
      return base() + (item.thumb || ('/api/v1/thumb/' + item.id));
    }
  };
})();
