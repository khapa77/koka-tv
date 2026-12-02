var Koka = window.Koka || {};

/* On-screen keyboard. Tizen TV has no reliable text input for a WGT on old
   firmware, so the remote drives a 2D key grid. */
Koka.Keyboard = (function () {
  var LATIN = [
    ['1','2','3','4','5','6','7','8','9','0','-','_','.',':','/'],
    ['q','w','e','r','t','y','u','i','o','p'],
    ['a','s','d','f','g','h','j','k','l'],
    ['z','x','c','v','b','n','m']
  ];
  var CYRILLIC = [
    ['1','2','3','4','5','6','7','8','9','0','-','_','.',':','/'],
    ['й','ц','у','к','е','н','г','ш','щ','з','х','ъ'],
    ['ф','ы','в','а','п','р','о','л','д','ж','э'],
    ['я','ч','с','м','и','т','ь','б','ю','ё']
  ];
  var ACTIONS = ['Пробел', 'Удалить', 'Очистить', 'EN/RU', 'Готово', 'Отмена'];

  var openFlag = false;
  var rows = [];
  var nodes = [];
  var row = 0;
  var col = 0;
  var value = '';
  var title = '';
  var callback = null;
  var cyrillic = false;

  function isOpen() { return openFlag; }

  function layout() { return cyrillic ? CYRILLIC : LATIN; }

  function setFocus(r, c) {
    if (!nodes.length) return;
    if (r < 0) r = 0;
    if (r >= nodes.length) r = nodes.length - 1;
    if (c < 0) c = 0;
    if (c >= nodes[r].length) c = nodes[r].length - 1;
    for (var i = 0; i < nodes.length; i++) {
      for (var j = 0; j < nodes[i].length; j++) {
        nodes[i][j].classList.remove('focused');
      }
    }
    row = r; col = c;
    nodes[row][col].classList.add('focused');
  }

  function updateValue() {
    var el = document.getElementById('kb-value');
    if (el) el.textContent = value + '_';
  }

  function build() {
    var overlay = document.getElementById('overlay');
    Koka.clear(overlay);
    overlay.classList.add('open');

    var box = Koka.el('div', 'kb');
    box.appendChild(Koka.el('div', 'kb-title', title));

    var val = Koka.el('div', 'kb-value');
    val.id = 'kb-value';
    val.textContent = value + '_';
    box.appendChild(val);

    rows = layout().slice(0);
    rows.push(ACTIONS);

    nodes = [];
    for (var r = 0; r < rows.length; r++) {
      var rowEl = Koka.el('div', 'kb-row');
      var line = [];
      for (var c = 0; c < rows[r].length; c++) {
        var label = rows[r][c];
        var key = Koka.el('div', 'kb-key' + (label.length > 1 ? ' wide' : ''), label);
        key.setAttribute('data-r', String(r));
        key.setAttribute('data-c', String(c));
        rowEl.appendChild(key);
        line.push(key);
      }
      nodes.push(line);
      box.appendChild(rowEl);
    }
    overlay.appendChild(box);
    setFocus(0, 0);
  }

  function press() {
    var label = rows[row][col];
    if (row < rows.length - 1) {
      value += label;
      if (value.length > 120) value = value.slice(0, 120);
      updateValue();
      return;
    }
    if (label === 'Пробел') { value += ' '; updateValue(); }
    else if (label === 'Удалить') { value = value.slice(0, -1); updateValue(); }
    else if (label === 'Очистить') { value = ''; updateValue(); }
    else if (label === 'EN/RU') {
      cyrillic = !cyrillic;
      build();
      setFocus(0, 0);
    } else if (label === 'Готово') {
      var cb = callback;
      close();
      if (cb) cb(value);
    } else if (label === 'Отмена') {
      close();
    }
  }

  function key(code) {
    if (!openFlag) return false;
    if (code === 37) { setFocus(row, col - 1); return true; }
    if (code === 39) { setFocus(row, col + 1); return true; }
    if (code === 38) { setFocus(row - 1, col); return true; }
    if (code === 40) { setFocus(row + 1, col); return true; }
    if (code === 13) { press(); return true; }
    if (code === 10009) { close(); return true; }
    return true;
  }

  function open(newTitle, initial, cb) {
    if (openFlag) close();
    title = newTitle || '';
    value = initial || '';
    callback = cb;
    cyrillic = false;
    openFlag = true;
    build();
  }

  function close() {
    openFlag = false;
    callback = null;
    var overlay = document.getElementById('overlay');
    overlay.classList.remove('open');
    Koka.clear(overlay);
  }

  return { open: open, close: close, key: key, isOpen: isOpen };
})();
