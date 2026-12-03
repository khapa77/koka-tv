var Koka = window.Koka || {};

Koka.UI = (function () {
  var toastTimer = null;

  function screen() { return document.getElementById('screen'); }

  function header(actions) {
    var head = Koka.el('div', 'header');
    head.appendChild(Koka.el('div', 'brand', 'KOKA'));
    head.appendChild(Koka.el('div', 'spacer'));
    for (var i = 0; i < (actions || []).length; i++) {
      (function (action) {
        var btn = Koka.el('div', 'hbtn', action.label);
        Koka.Focus.register(btn, action.onEnter);
        head.appendChild(btn);
      })(actions[i]);
    }
    return head;
  }

  var thumbQueue = [];
  var thumbActive = 0;
  var THUMB_MAX = 4;

  function thumbDone() {
    thumbActive -= 1;
    if (thumbActive < 0) thumbActive = 0;
    pumpThumbs();
  }

  function pumpThumbs() {
    while (thumbActive < THUMB_MAX && thumbQueue.length) {
      var job = thumbQueue.shift();
      var img = job.img;
      thumbActive += 1;
      img.onload = thumbDone;
      img.onerror = function () {
        this.style.visibility = 'hidden';
        thumbDone();
      };
      img.setAttribute('src', job.url);
    }
  }

  function thumb(item) {
    var img = document.createElement('img');
    img.className = 'thumb';
    thumbQueue.push({ img: img, url: Koka.Api.thumb(item) });
    pumpThumbs();
    return img;
  }

  function card(item, onSelect) {
    var el = Koka.el('div', 'card');
    el.appendChild(thumb(item));
    var body = Koka.el('div', 'card-body');
    body.appendChild(Koka.el('div', 'card-title', item.title || item.id));
    var sub = item.channel || '';
    if (item.duration_ms) {
      sub += (sub ? ' · ' : '') + Koka.fmtTime(item.duration_ms);
    }
    body.appendChild(Koka.el('div', 'card-sub', sub));
    el.appendChild(body);
    Koka.Focus.register(el, function () { if (onSelect) onSelect(item); });
    return el;
  }

  function row(title, items, onSelect) {
    var wrap = Koka.el('div', 'row-wrap');
    wrap.appendChild(Koka.el('div', 'row-title', title));
    var line = Koka.el('div', 'row');
    for (var i = 0; i < items.length; i++) line.appendChild(card(items[i], onSelect));
    wrap.appendChild(line);
    return wrap;
  }

  function list(items, onSelect) {
    var wrap = Koka.el('div', 'list');
    for (var i = 0; i < items.length; i++) {
      (function (item) {
        var el = Koka.el('div', 'li');
        el.appendChild(thumb(item));
        var box = Koka.el('div', 'li-body');
        box.appendChild(Koka.el('div', 'li-title', item.title || item.id));
        var sub = item.channel || '';
        if (item.duration_ms) sub += (sub ? ' · ' : '') + Koka.fmtTime(item.duration_ms);
        box.appendChild(Koka.el('div', 'li-sub', sub));
        el.appendChild(box);
        Koka.Focus.register(el, function () { if (onSelect) onSelect(item); });
        wrap.appendChild(el);
      })(items[i]);
    }
    return wrap;
  }

  function status(text, spinner) {
    var el = Koka.el('div', 'status');
    if (spinner) el.appendChild(Koka.el('div', 'spin'));
    el.appendChild(Koka.el('div', null, text));
    return el;
  }

  function toast(message, ms) {
    var el = document.getElementById('toast');
    el.textContent = message;
    el.classList.add('show');
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(function () {
      el.classList.remove('show');
      toastTimer = null;
    }, ms || 2600);
  }

  return { screen: screen, header: header, card: card, row: row, list: list,
           status: status, toast: toast, thumb: thumb };
})();

/* Modal menu with its own key handling (used by the player and settings). */
Koka.Overlay = (function () {
  var openFlag = false;
  var nodes = [];
  var index = 0;
  var options = [];
  var onPick = null;
  var onCancel = null;

  function isOpen() { return openFlag; }

  function render(title) {
    var overlay = document.getElementById('overlay');
    Koka.clear(overlay);
    overlay.classList.add('open');
    var modal = Koka.el('div', 'modal');
    var box = Koka.el('div', 'modal-box');
    box.appendChild(Koka.el('div', 'modal-title', title));
    nodes = [];
    for (var i = 0; i < options.length; i++) {
      var item = Koka.el('div', 'modal-item', options[i].label);
      if (options[i].value) item.appendChild(Koka.el('span', 'dim', options[i].value));
      nodes.push(item);
      box.appendChild(item);
    }
    modal.appendChild(box);
    overlay.appendChild(modal);
    index = 0;
    highlight();
  }

  function highlight() {
    for (var i = 0; i < nodes.length; i++) {
      if (i === index) nodes[i].classList.add('focused');
      else nodes[i].classList.remove('focused');
    }
  }

  function close() {
    openFlag = false;
    onPick = null;
    onCancel = null;
    var overlay = document.getElementById('overlay');
    overlay.classList.remove('open');
    Koka.clear(overlay);
  }

  function key(code) {
    if (!openFlag) return false;
    if (code === 38 || code === 37) {
      index = (index - 1 + options.length) % options.length;
      highlight();
      return true;
    }
    if (code === 40 || code === 39) {
      index = (index + 1) % options.length;
      highlight();
      return true;
    }
    if (code === 13) {
      var opt = options[index];
      var cb = onPick;
      close();
      if (cb) cb(opt);
      return true;
    }
    if (code === 10009) {
      var cancel = onCancel;
      close();
      if (cancel) cancel();
      return true;
    }
    return true;
  }

  function show(title, items, pick, cancel) {
    options = items || [];
    onPick = pick;
    onCancel = cancel;
    openFlag = true;
    render(title);
  }

  return { show: show, close: close, key: key, isOpen: isOpen };
})();
