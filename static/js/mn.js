// MoneyNut shared page behaviour: theme, menu highlight, Undo toasts,
// Ctrl+K search, phone keypads and install support. Loaded on every page.
(function () {
  'use strict';
  var url = window.moneyNutUrl || function (p) { return p; };
  var root = document.documentElement;

  // ---------- light / dark mode
  function savedTheme() { try { return localStorage.getItem('mn-theme') || 'auto'; } catch (e) { return 'auto'; } }
  function applyTheme() {
    var t = savedTheme();
    var dark = t === 'dark' || (t === 'auto' && window.matchMedia && matchMedia('(prefers-color-scheme: dark)').matches);
    root.setAttribute('data-theme', dark ? 'dark' : 'light');
    root.setAttribute('data-bs-theme', dark ? 'dark' : 'light');
    document.querySelectorAll('[data-mn-theme-toggle] i').forEach(function (i) {
      i.className = dark ? 'fa-solid fa-sun' : 'fa-solid fa-moon';
    });
    var meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute('content', getComputedStyle(root).getPropertyValue('--pp-sky').trim() || '#24564F');
    window.dispatchEvent(new CustomEvent('mn-theme', { detail: { dark: dark } }));
  }
  window.mnIsDark = function () { return root.getAttribute('data-theme') === 'dark'; };
  document.addEventListener('click', function (e) {
    var b = e.target.closest('[data-mn-theme-toggle]');
    if (!b) return;
    var next = window.mnIsDark() ? 'light' : 'dark';
    try { localStorage.setItem('mn-theme', next); } catch (err) {}
    applyTheme();
  });
  if (window.matchMedia) {
    var mq = matchMedia('(prefers-color-scheme: dark)');
    (mq.addEventListener ? mq.addEventListener.bind(mq, 'change') : mq.addListener.bind(mq))(function () {
      if (savedTheme() === 'auto') applyTheme();
    });
  }
  applyTheme();

  // ---------- highlight the current menu section
  var path = location.pathname.replace(window.moneyNutIngressPath || '', '');
  var section =
    /^\/expense\/dashboard/.test(path) ? 'dashboard' :
    /^\/trans\/view/.test(path) ? 'trans' :
    /^\/expense\/(monthly_view|annual_view|saving_goal|accounts_view)/.test(path) ? 'reports' :
    /^\/(target|saving)\b|^\/trans\/keyword/.test(path) ? 'budgets' :
    /^\/expense\/insights/.test(path) ? 'insights' :
    /^\/networth/.test(path) ? 'networth' :
    /^\/investments/.test(path) ? 'invest' :
    /^\/accounts/.test(path) ? 'accounts' :
    /^\/family/.test(path) ? 'family' : '';
  if (section) {
    document.querySelectorAll('[data-mn-section="' + section + '"]').forEach(function (a) {
      a.classList.add('active');
      a.setAttribute('aria-current', 'page');
    });
  }

  // ---------- keep the top menu from running under the buttons on the right
  var bar = document.querySelector('.mn-topbar');
  function fitTopbar() {
    var nav = document.querySelector('.mn-nav');
    var actions = document.querySelector('.mn-topbar .mn-actions');
    if (!bar || !nav || !actions) return;
    bar.classList.remove('mn-tight', 'mn-tighter');
    function crowded() {
      if (getComputedStyle(nav).display === 'none') return false;
      var items = nav.children;
      if (!items.length) return false;
      var last = items[items.length - 1].getBoundingClientRect();
      return last.right > actions.getBoundingClientRect().left - 8 || nav.scrollWidth > nav.clientWidth + 1;
    }
    if (crowded()) bar.classList.add('mn-tight');
    if (crowded()) bar.classList.add('mn-tighter');
  }
  fitTopbar();
  window.addEventListener('resize', fitTopbar);
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(fitTopbar);

  // ---------- Undo toasts
  // await mnUndo('Deleted') resolves true after a few seconds (go ahead),
  // or false if Undo was pressed (then opts.onUndo runs).
  var pending = new Set();
  function toastBox() {
    var box = document.querySelector('.mn-toasts');
    if (!box) {
      box = document.createElement('div');
      box.className = 'mn-toasts';
      box.setAttribute('role', 'status');
      box.setAttribute('aria-live', 'polite');
      document.body.appendChild(box);
    }
    return box;
  }
  window.mnUndo = function (message, opts) {
    opts = opts || {};
    return new Promise(function (resolve) {
      var t = document.createElement('div');
      t.className = 'mn-toast';
      var span = document.createElement('span');
      span.textContent = message;
      var btn = document.createElement('button');
      btn.type = 'button';
      btn.textContent = 'Undo';
      t.appendChild(span);
      t.appendChild(btn);
      toastBox().appendChild(t);
      var done = false;
      var timer;
      function finish(goAhead) {
        if (done) return;
        done = true;
        clearTimeout(timer);
        pending.delete(finish);
        t.remove();
        resolve(goAhead);
        if (!goAhead && typeof opts.onUndo === 'function') opts.onUndo();
      }
      btn.addEventListener('click', function () { finish(false); });
      timer = setTimeout(function () { finish(true); }, opts.delay || 5000);
      pending.add(finish);
    });
  };
  window.mnToast = function (message, ms) {
    var t = document.createElement('div');
    t.className = 'mn-toast';
    var span = document.createElement('span');
    span.textContent = message;
    t.appendChild(span);
    toastBox().appendChild(t);
    setTimeout(function () { t.remove(); }, ms || 3000);
  };
  function flushPending() { Array.from(pending).forEach(function (f) { f(true); }); }
  // Leaving the page finishes any waiting action first, so nothing is lost.
  document.addEventListener('click', function (e) {
    if (!pending.size || e.defaultPrevented) return;
    var a = e.target.closest('a[href]');
    if (!a || a.target || a.getAttribute('href').charAt(0) === '#') return;
    e.preventDefault();
    flushPending();
    setTimeout(function () { location.href = a.href; }, 600);
  }, true);
  window.addEventListener('pagehide', flushPending);

  // ---------- Ctrl+K search
  var PAGES = [
    ['Dashboard', '/expense/dashboard/', 'fa-house'],
    ['Transactions', '/trans/view/', 'fa-list'],
    ['Upload a statement (CSV)', '/trans/', 'fa-file-arrow-up'],
    ['Needs review', '/trans/view/?review=1', 'fa-flag'],
    ['Unusual charges', '/trans/view/?unusual=1', 'fa-triangle-exclamation'],
  ];
  var LABELS = { 'Monthly': 'Monthly report', 'Yearly': 'Yearly report', 'Insights': 'Insights & bills' };
  // Real addresses come from the menu, so renamed pages never break search.
  document.querySelectorAll('.mn-nav a[href], .mn-nav .dropdown-item[href], #mnMore a[href], .mn-actions .dropdown-item[href]').forEach(function (a) {
    var label = a.textContent.trim();
    label = LABELS[label] || label;
    var hit = PAGES.find(function (p) { return p[0].toLowerCase() === label.toLowerCase(); });
    if (hit) hit[1] = a.getAttribute('href');
    else if (label && !PAGES.some(function (p) { return p[1] === a.getAttribute('href'); })) {
      var icon = a.querySelector('i');
      PAGES.push([label, a.getAttribute('href'), icon ? (icon.className.match(/fa-[a-z-]+(?=\s|$)/g) || ['fa-arrow-right']).pop() : 'fa-arrow-right']);
    }
  });

  var cmdk, input, list, items = [], active = 0, searchTimer;
  function money(n, io) {
    var v = Number(n);
    if (isNaN(v)) return '';
    var s = Math.abs(v).toLocaleString('en-CA', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + '$';
    return (io === 'income' || io === 'transfer-in' ? '+' : '−') + s;
  }
  function buildCmdk() {
    cmdk = document.createElement('div');
    cmdk.className = 'mn-cmdk';
    cmdk.innerHTML =
      '<div class="mn-cmdk-box" role="dialog" aria-modal="true" aria-label="Search MoneyNut">' +
      '<div class="mn-cmdk-input"><i class="fa-solid fa-magnifying-glass" aria-hidden="true"></i>' +
      '<input type="text" enterkeyhint="search" placeholder="Search pages and transactions…" aria-label="Search pages and transactions" autocomplete="off">' +
      '<button type="button" class="btn-close" aria-label="Close search"></button></div>' +
      '<ul class="mn-cmdk-list" role="listbox"></ul></div>';
    document.body.appendChild(cmdk);
    input = cmdk.querySelector('input');
    list = cmdk.querySelector('ul');
    cmdk.addEventListener('click', function (e) { if (e.target === cmdk || e.target.closest('.btn-close')) closeCmdk(); });
    input.addEventListener('input', function () { render(); clearTimeout(searchTimer); searchTimer = setTimeout(searchTx, 180); });
    input.addEventListener('keydown', function (e) {
      if (e.key === 'ArrowDown') { e.preventDefault(); setActive(active + 1); }
      else if (e.key === 'ArrowUp') { e.preventDefault(); setActive(active - 1); }
      else if (e.key === 'Enter') { e.preventDefault(); var a = items[active]; if (a) location.href = a.href; }
      else if (e.key === 'Escape') { closeCmdk(); }
    });
  }
  var txResults = [];
  function render() {
    var q = input.value.trim().toLowerCase();
    var pages = PAGES.filter(function (p) { return !q || p[0].toLowerCase().indexOf(q) >= 0; }).slice(0, q ? 6 : 8);
    var html = '';
    if (pages.length) {
      html += '<li class="mn-cmdk-group">Pages</li>';
      pages.forEach(function (p) {
        html += '<li class="mn-cmdk-item" role="option"><a href="' + url(p[1].replace(window.moneyNutIngressPath || '', '')) + '"><i class="fa-solid ' + p[2] + '" aria-hidden="true"></i><span></span></a></li>';
      });
    }
    if (txResults.length) {
      html += '<li class="mn-cmdk-group">Transactions</li>';
      txResults.forEach(function () {
        html += '<li class="mn-cmdk-item" role="option"><a href="#"><i class="fa-solid fa-receipt" aria-hidden="true"></i><span></span><span class="mn-cmdk-meta"></span></a></li>';
      });
    }
    if (!html) html = '<li class="mn-cmdk-none">Nothing found for “<span></span>”</li>';
    list.innerHTML = html;
    var spans = list.querySelectorAll('.mn-cmdk-item');
    var i = 0;
    pages.forEach(function (p) { spans[i++].querySelector('span').textContent = p[0]; });
    txResults.forEach(function (t) {
      var li = spans[i++];
      li.querySelector('span').textContent = t.description + ' · ' + t.category;
      li.querySelector('.mn-cmdk-meta').textContent = String(t.date).slice(0, 10) + '  ' + money(t.amount, t.IO);
      li.querySelector('a').href = url('/trans/view/?q=' + encodeURIComponent(t.description));
    });
    var none = list.querySelector('.mn-cmdk-none span');
    if (none) none.textContent = input.value;
    items = Array.from(list.querySelectorAll('.mn-cmdk-item a'));
    setActive(0);
  }
  function setActive(i) {
    if (!items.length) return;
    active = (i + items.length) % items.length;
    items.forEach(function (a, j) { a.parentElement.classList.toggle('active', j === active); a.parentElement.setAttribute('aria-selected', j === active); });
    items[active].scrollIntoView({ block: 'nearest' });
  }
  function searchTx() {
    var q = input.value.trim();
    if (q.length < 2) { txResults = []; render(); return; }
    fetch(url('/trans/search/?q=' + encodeURIComponent(q)), { credentials: 'same-origin' })
      .then(function (r) { return r.ok ? r.json() : []; })
      .then(function (rows) { if (input.value.trim() === q) { txResults = rows || []; render(); } })
      .catch(function () {});
  }
  function openCmdk() {
    if (!document.querySelector('.mn-nav')) return; // signed out
    if (!cmdk) buildCmdk();
    txResults = [];
    input.value = '';
    render();
    cmdk.classList.add('open');
    setTimeout(function () { input.focus(); }, 10);
  }
  function closeCmdk() { if (cmdk) cmdk.classList.remove('open'); }
  document.addEventListener('keydown', function (e) {
    if ((e.ctrlKey || e.metaKey) && (e.key === 'k' || e.key === 'K')) { e.preventDefault(); openCmdk(); }
    else if (e.key === '/' && !/input|textarea|select/i.test((document.activeElement || {}).tagName || '') && !(document.activeElement || {}).isContentEditable) { e.preventDefault(); openCmdk(); }
  });
  document.addEventListener('click', function (e) { if (e.target.closest('[data-mn-cmdk]')) openCmdk(); });

  // ---------- phone keypads: numbers get the decimal keypad
  function keypads(scope) {
    (scope || document).querySelectorAll('input[type="number"]:not([inputmode])').forEach(function (el) {
      el.setAttribute('inputmode', 'decimal');
    });
    (scope || document).querySelectorAll('input[name*="amount" i]:not([inputmode]), input[name*="balance" i]:not([inputmode]), input[name*="target" i]:not([inputmode])').forEach(function (el) {
      if (el.type === 'text' || el.type === 'number') el.setAttribute('inputmode', 'decimal');
    });
  }
  keypads();
  new MutationObserver(function (m) { m.forEach(function (r) { r.addedNodes.forEach(function (n) { if (n.querySelectorAll) keypads(n); }); }); })
    .observe(document.body, { childList: true, subtree: true });

  // ---------- install on phone
  if ('serviceWorker' in navigator && window.isSecureContext) {
    window.addEventListener('load', function () {
      navigator.serviceWorker.register(url('/sw.js'), { scope: url('/') || '/' }).catch(function () {});
    });
  }
})();
