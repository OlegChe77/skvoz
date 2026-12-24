'use strict';
// Общий слой прототипов: API, состояние, действия и готовые блоки (lists, pick, vpnServers…).
// Варианты дизайна раскладывают блоки по-своему: <div data-sk="lists"></div> + Sk.start().
(function () {
  const $ = (s, r = document) => r.querySelector(s);
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  // Число со словом: num(21, 'сервер', 'сервера', 'серверов') -> «21 сервер»
  const num = (n, one, few, many) => {
    const a = Math.abs(n) % 100, b = a % 10;
    return n + ' ' + (a > 10 && a < 20 ? many : b === 1 ? one : b > 1 && b < 5 ? few : many);
  };
  const sv = (d, w = 2) => `<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="${w}" stroke-linecap="round" stroke-linejoin="round">${d}</svg>`;

  const ICON = {
    heart: '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="#cf3a3a" d="M12 21s-7.5-4.6-9.6-9.3C.9 8.3 3 4.5 6.6 4.5c2.1 0 3.5 1.2 4.4 2.6.9-1.4 2.3-2.6 4.4-2.6 3.6 0 5.7 3.8 4.2 7.2C19.5 16.4 12 21 12 21Z"/></svg>',
    tg: '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M21.4 3.6 2.9 10.8c-1.2.5-1.2 1.6 0 2l4.6 1.4 1.8 5.4c.2.7 1 .9 1.5.4l2.6-2.4 4.9 3.6c.8.5 1.6.2 1.8-.8l3.2-15.2c.3-1.2-.5-1.9-1.7-1.6ZM9.6 14.2l8.6-7.7-6.7 9-.4 3.1-1.5-4.4Z"/></svg>',
    power: sv('<path d="M12 3v8M6.3 6.6a8 8 0 1 0 11.4 0"/>', 2.2),
    shield: sv('<path d="M12 3 4.5 6v5.5c0 4.6 3.1 8.3 7.5 9.5 4.4-1.2 7.5-4.9 7.5-9.5V6L12 3Z"/><path d="m8.6 12.2 2.4 2.4 4.6-4.8"/>'),
    globe: sv('<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17M12 3.5c2.6 2.6 2.6 14.4 0 17M12 3.5c-2.6 2.6-2.6 14.4 0 17"/>', 1.7),
    wave: sv('<path d="M4 12h5l2-5 2 10 2-5h5"/>'),
    home: sv('<path d="M4 11 12 4l8 7v9h-5v-6H9v6H4z"/>'),
    list: sv('<path d="M9 6h11M9 12h11M9 18h11M4.5 6h.01M4.5 12h.01M4.5 18h.01"/>'),
    gear: sv('<circle cx="12" cy="12" r="3.2"/><path d="M12 2.5v3M12 18.5v3M2.5 12h3M18.5 12h3M5.3 5.3l2.1 2.1M16.6 16.6l2.1 2.1M5.3 18.7l2.1-2.1M16.6 7.4l2.1-2.1"/>'),
    bolt: sv('<path d="M13 2.5 4.5 13.5h7l-1 8 8.5-11h-7z"/>'),
    check: sv('<path d="m4.5 12.5 4.5 4.5L19.5 6.5"/>'),
    sites: sv('<rect x="3.5" y="4.5" width="17" height="15" rx="2.5"/><path d="M3.5 9h17M7 6.8h.01M9.5 6.8h.01M8 14l2.5 2.5L16 12"/>'),
    radar: sv('<circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="4.5"/><path d="m12 12 6-6"/>'),
    menu: sv('<path d="M4 7h16M4 12h16M4 17h16"/>'),
    close: sv('<path d="M6 6l12 12M18 6 6 18"/>'),
    refresh: sv('<path d="M20 12a8 8 0 1 1-2.4-5.7M20 4v5h-5"/>'),
    term: sv('<rect x="3.5" y="4.5" width="17" height="15" rx="2.5"/><path d="m7.5 10 3 2-3 2M12.5 15h4"/>'),
    back: sv('<path d="M15 5.5 8.5 12l6.5 6.5"/>'),
    next: sv('<path d="m9 5.5 6.5 6.5L9 18.5"/>'),
    signal: sv('<path d="M5 19v-3M10 19v-7M15 19v-11M20 19V5"/>'),
    exit: sv('<path d="M14 4.5h4.5a1.5 1.5 0 0 1 1.5 1.5v12a1.5 1.5 0 0 1-1.5 1.5H14M10 16.5 5.5 12 10 7.5M5.5 12H15"/>'),
    more: sv('<circle cx="5.5" cy="12" r=".8"/><circle cx="12" cy="12" r=".8"/><circle cx="18.5" cy="12" r=".8"/>', 2.6),
    dns: sv('<path d="M12 3 4.5 6v5.5c0 4.6 3.1 8.3 7.5 9.5 4.4-1.2 7.5-4.9 7.5-9.5V6L12 3Z"/><path d="M9 12h6"/>'),
    chip: sv('<rect x="6.5" y="6.5" width="11" height="11" rx="2"/><path d="M9.5 3v3.5M14.5 3v3.5M9.5 17.5V21M14.5 17.5V21M3 9.5h3.5M3 14.5h3.5M17.5 9.5H21M17.5 14.5H21"/>'),
  };

  const Sk = window.Sk = {
    S: null, V: null, P: null, lists: null, strats: null, check: null,
    method: 'l2tp', country: '', alive: true, pinging: false, closed: false,
    qs: new URLSearchParams(location.search), $, esc, ICON, num,
  };
  const subs = {};
  Sk.on = (ev, fn) => { (subs[ev] = subs[ev] || []).push(fn); };
  const emit = (ev) => (subs[ev] || []).forEach((f) => { try { f(); } catch (e) { console.error(e); } });
  Sk.emit = emit;

  Sk.api = async (path, body) => {
    const opt = body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Skvoz': '1' }, body: JSON.stringify(body) };
    const r = await fetch('/api/' + path, opt);
    return r.json();
  };

  Sk.toast = (text, ms = 4200) => {
    let t = $('.sk-toast');
    if (!t) { t = document.createElement('div'); t.className = 'sk-toast'; t.setAttribute('role', 'status'); document.body.append(t); }
    t.textContent = text;
    t.hidden = false;
    clearTimeout(Sk.toast.h);
    Sk.toast.h = setTimeout(() => { t.hidden = true; }, ms);
  };

  Sk.act = async (btn, fn) => {
    if (btn) btn.disabled = true;
    try {
      const r = await fn();
      if (r && r.error) Sk.toast(r.error, 8000);
      return r;
    } catch (e) {
      Sk.toast('Программа не отвечает: ' + e.message);
    } finally {
      if (btn) btn.disabled = false;
      Sk.refresh();
    }
  };

  // ---------------------------------------------------------------- состояние

  let lastPhase = null;
  Sk.refresh = async () => {
    try { Sk.S = await Sk.api('status'); Sk.closed = false; } catch { Sk.closed = true; Sk.S = null; emit('status'); return; }
    emit('status');
    const ph = Sk.S.vpn && Sk.S.vpn.phase;
    if (ph !== lastPhase) { lastPhase = ph; if (Sk.V) Sk.loadVpn(true); }
    if (Sk.S.picking) pollPick();
  };

  Sk.bypass = () => {
    const S = Sk.S;
    if (!S) return { key: 'closed', on: false, busy: true, text: Sk.closed ? 'Программа закрыта' : 'Загрузка…', sub: Sk.closed ? 'Откройте её ярлыком «Skvoz».' : '' };
    const on = S.enabled && S.running;
    const key = S.picking ? 'picking' : on ? 'on' : S.enabled ? 'err' : 'off';
    return {
      key, on, busy: S.picking || !!S.busy,
      text: { picking: 'Идёт подбор стратегии…', on: 'Обход включён', err: 'Обход не работает', off: 'Обход выключен' }[key],
      sub: S.strategy ? 'Стратегия: ' + S.strategy.name : 'Стратегия ещё не выбрана',
    };
  };

  Sk.vpnState = () => {
    const v = Sk.S && Sk.S.vpn;
    const key = !v ? 'off' : v.phase === 'on' ? 'on' : v.phase === 'connecting' ? 'connecting' : 'off';
    const c = v && v.conn;
    const how = c ? (c.method === 'xray' ? H.proto(c) : c.method === 'openvpn' ? 'OpenVPN' : 'L2TP/IPsec') : '';
    const t = v && v.test;
    const step = key === 'connecting' ? (v.step || (t ? H.testText(t) : '')) : '';
    return {
      key, conn: c, step,
      text: key === 'connecting' ? 'Подключаюсь…' : key === 'on' ? 'VPN подключён' : 'VPN не подключён',
      sub: c && c.cc ? `${H.flag(c.cc)} ${esc(c.country)}${c.city ? ', ' + esc(c.city) : ''}${how ? ' · ' + esc(how) : ''}` +
          (key === 'on' && c.ms ? ` · ${c.ms} мс` : '') + (key === 'on' && v.note ? `<br><span class="sk-muted">${esc(v.note)}</span>` : '') + (step ? `<br><span class="sk-muted">${esc(step)}</span>` : '') :
        step ? esc(step) :
        v && v.msg ? `<span class="sk-err">${esc(v.msg)}</span>` : 'Бесплатные серверы из нескольких списков — программа сама проверит и выберет быстрый.',
    };
  };

  Sk.lastPick = () => {
    const l = Sk.S && Sk.S.last_pick;
    if (!l) return null;
    return { ...l, date: new Date(l.time * 1000).toLocaleDateString('ru-RU', { day: 'numeric', month: 'long' }) };
  };

  // ---------------------------------------------------------------- обход

  Sk.toggle = (btn) => Sk.act(btn, () => Sk.api('toggle', { on: !(Sk.S && Sk.S.enabled) }));

  Sk.startPick = async (btn) => {
    const r = await Sk.act(btn, () => Sk.api('pick', { apply: true }));
    if (r && !r.error) { emit('pickstart'); pollPick(); }
    return r;
  };
  Sk.stopPick = (btn) => Sk.act(btn, () => Sk.api('pick', { stop: true }));

  let polling = false;
  async function pollPick() {
    if (polling) return;
    polling = true;
    try {
      for (;;) {
        let p;
        try { p = await Sk.api('pick'); } catch { break; }
        Sk.P = p;
        emit('pick');
        if (!p.running) { await Sk.refresh(); emit('pick'); Sk.loadStrats(); break; }
        await sleep(1000);
      }
    } finally { polling = false; }
  }

  Sk.checkSites = async (btn) => {
    Sk.check = { loading: true };
    emit('check');
    const r = await Sk.act(btn, () => Sk.api('check', {}));
    Sk.check = r && !r.error ? { ...r, when: new Date() } : null;
    emit('check');
    return r;
  };

  Sk.LIST_NAMES = { my: 'Мой список', auto: 'Найдено автоматически', exclude: 'Исключения', default: 'Встроенный список' };
  Sk.LIST_HELP = {
    my: 'Ваши сайты, по одному на строку: обход будет работать и для них (поддомены учитываются сами).',
    auto: 'Сайты, где программа сама заметила блокировку и включила для них обход. Нужные навсегда перенесите в «Мой список».',
    exclude: 'Сайты, к которым обход не применяется никогда (если какой-то сайт с обходом стал работать хуже).',
    default: 'Встроенный список (YouTube, Discord, соцсети, торренты и др.). Обновляется вместе с программой, править — через «Мой список».',
  };
  Sk.loadLists = async () => { try { Sk.lists = await Sk.api('lists'); } catch { return; } emit('lists'); };
  Sk.saveList = async (key, text, btn) => {
    const r = await Sk.act(btn, () => Sk.api('lists', { [key]: text }));
    if (r && !r.error) { Sk.toast('Сохранено: ' + num(r.counts[key] ?? 0, 'сайт', 'сайта', 'сайтов')); await Sk.loadLists(); }
    return r;
  };
  Sk.clearAuto = async (btn) => { await Sk.act(btn, () => Sk.api('lists', { clear_auto: true })); Sk.loadLists(); };
  Sk.listCount = (key) => ((Sk.lists && Sk.lists[key]) || '').split('\n').filter((x) => x.trim() && !x.trim().startsWith('#')).length;

  Sk.loadStrats = async () => { try { Sk.strats = await Sk.api('strategies'); } catch { return; } emit('strats'); };
  Sk.useStrategy = async (id, btn) => { await Sk.act(btn, () => Sk.api('strategy', { id })); Sk.loadStrats(); };
  Sk.saveOwn = async (text, btn) => {
    const r = await Sk.act(btn, () => Sk.api('own', { text }));
    if (r && !r.error) Sk.toast('Свои стратегии сохранены');
    Sk.loadStrats();
    return r;
  };

  Sk.setSetting = (k, v) => Sk.act(null, () => Sk.api('settings', { [k]: v }));
  Sk.saveTestSites = async (text, btn) => {
    const r = await Sk.act(btn, () => Sk.api('settings', { test_sites: text }));
    if (r && !r.error) Sk.toast('Сохранено. Они попадут в следующий подбор и проверку.');
  };
  Sk.toggleDoh = async (btn, on) => {
    const r = await Sk.act(btn, () => Sk.api('doh', { on: on ?? !(Sk.S && Sk.S.doh.on) }));
    if (r && !r.error) Sk.toast('Готово. Перезапустите браузер, чтобы он подхватил настройку.');
  };
  Sk.installZapret = (btn) => Sk.act(btn, () => Sk.api('zapret/install', {}));
  Sk.defenderExclude = (btn) => Sk.act(btn, () => Sk.api('zapret/defender', {}));
  Sk.loadLog = async () => {
    const r = await Sk.api('log');
    return 'winws.exe ' + (r.args || '(стратегия не выбрана)') + '\n\n' + (r.winws || '(журнал пуст)');
  };

  Sk.applyUpdate = async (b) => {
    if (b) { b.disabled = true; b.textContent = 'Обновляю…'; }
    const r = await Sk.api('update/apply', {}).catch(() => null);
    if (!r || r.error) { Sk.toast((r && r.error) || 'Не получилось обновить'); if (b) { b.disabled = false; b.textContent = 'Обновить'; } return; }
    Sk.toast('Версия ' + r.version + ' установлена, перезапускаю…', 15000);
    for (let i = 0; i < 60; i++) {
      await sleep(1000);
      try { const s = await Sk.api('status'); if (s.version === r.version) { location.reload(); return; } } catch { /* ещё перезапускается */ }
    }
    location.reload();
  };

  Sk.quit = async () => {
    if (!confirm('Выключить обход и VPN и закрыть программу?')) return;
    await Sk.api('quit', {}).catch(() => null);
    document.body.innerHTML = '<div class="sk-closed"><h2>Skvoz закрыт, обход выключен.</h2><p>Это окно можно закрыть.</p></div>';
    setTimeout(() => window.close(), 800);
  };

  // ---------------------------------------------------------------- VPN

  // Сборный список: VLESS/VMess/Trojan/SS (kind 'x', через ядро Xray) и VPN Gate (kind 'gate').
  // Проверка (vpn/ping) идёт на сервере в фоне: TCP со всеми, потом настоящий запрос через лучшие.
  let vpnTimer = null, vpnAsked = false;
  Sk.needVpn = () => { if (!vpnAsked) { vpnAsked = true; Sk.loadVpn(); } };
  Sk.loadVpn = async (again) => {
    clearTimeout(vpnTimer);
    try { Sk.V = await Sk.api('vpn'); } catch { return; }
    Sk.pinging = !!(Sk.V.test && Sk.V.test.running);
    emit('vpn');
    if (Sk.V.loading || Sk.pinging || (!Sk.V.items.length && !Sk.V.error)) { vpnTimer = setTimeout(() => Sk.loadVpn(true), 1500); return; }
    if (!again && Sk.V.items.length && Date.now() / 1000 - (Sk.V.ping_time || 0) > 1800 && !Object.keys(Sk.V.ping || {}).length) Sk.pingVpn();
  };
  Sk.pingVpn = async (cc = Sk.country) => {
    if (Sk.pinging) return;
    if (cc === '??') cc = '';
    Sk.pinging = true;
    emit('vpn');
    await Sk.api('vpn/ping', { cc }).catch(() => null);
    Sk.loadVpn(true);
  };
  Sk.refreshVpn = async () => { await Sk.api('vpn/refresh', {}).catch(() => null); Sk.toast('Обновляю список серверов…'); Sk.loadVpn(true); };

  // Ранг: рабочие по настоящей задержке → ответившие по TCP → не проверенные → нерабочие
  const rank = (s) => {
    const p = s.p;
    if (!p) return 3e6;
    if (p.ok && p.ms != null) return s.kind === 'gate' ? 5e5 + p.ms : p.ms;   // пинг VPN Gate - не то же, что запрос через сервер
    if (p.ok === false) return 9e6;
    return p.tcp != null ? 1e6 + p.tcp : 3e6;
  };
  Sk.servers = () => {
    const P = (Sk.V && Sk.V.ping) || {};
    return (Sk.V ? Sk.V.items : []).map((s) => ({ ...s, p: P[s.id] })).sort((a, b) => rank(a) - rank(b) || (b.score || 0) - (a.score || 0));
  };
  Sk.countries = () => {
    const by = {};
    for (const s of Sk.servers()) {
      const k = s.cc || '??';
      const c = by[k] || (by[k] = { cc: k, name: s.country || 'Неизвестно', n: 0, ok: 0, best: null, speed: 0 });
      c.n++;
      c.speed = Math.max(c.speed, s.speed || 0);
      if (s.kind !== 'gate' && s.p && s.p.ok && s.p.ms != null) { c.ok++; if (c.best == null || s.p.ms < c.best) c.best = s.p.ms; }
    }
    return Object.values(by).sort((a, b) => (a.best ?? 1e6) - (b.best ?? 1e6) || b.n - a.n);
  };
  Sk.visibleServers = () => {
    let rows = Sk.servers().filter((s) => !Sk.country || (s.cc || '??') === Sk.country);
    if (Sk.alive && rows.some((s) => s.p)) rows = rows.filter((s) => !s.p || s.p.ok !== false);
    return rows;
  };
  Sk.setCountry = (cc) => { Sk.country = cc || ''; emit('vpn'); };
  Sk.setMethod = (m) => { Sk.method = m === 'openvpn' ? 'openvpn' : 'l2tp'; emit('vpn'); };
  Sk.vpnConnect = async (id) => {
    const s = Sk.V && Sk.V.items.find((x) => x.id === id);
    const r = await Sk.act(null, () => Sk.api('vpn/connect', { id, method: Sk.method }));
    if (r && !r.error) Sk.toast(s && s.kind === 'gate' ? 'Подключаюсь… L2TP обычно занимает 5–20 секунд.' : 'Подключаюсь…');
  };
  Sk.vpnDisconnect = (btn) => Sk.act(btn, () => Sk.api('vpn/disconnect', {}));
  Sk.vpnBest = async (cc = Sk.country) => {
    if (cc === '??') cc = '';
    const r = await Sk.act(null, () => Sk.api('vpn/best', { cc }));
    if (r && !r.error) Sk.toast(cc ? 'Ищу самый быстрый сервер в стране…' : 'Ищу самый быстрый сервер…');
  };
  Sk.vpnPower = (btn) => { if (['on', 'connecting'].includes(Sk.vpnState().key)) Sk.vpnDisconnect(btn); else Sk.vpnBest(); };
  Sk.vpnSpeed = async (btn) => {
    if (btn) btn.disabled = true;
    Sk.toast('Меряю скорость через VPN (около 10 секунд)…', 12000);
    await Sk.act(null, () => Sk.api('vpn/speed', {}));
    if (btn) btn.disabled = false;
  };
  Sk.setSource = async (id, on) => { await Sk.act(null, () => Sk.api('vpn/sources', { id, on })); Sk.loadVpn(true); };
  Sk.saveSubs = async (text, btn) => {
    const r = await Sk.act(btn, () => Sk.api('vpn/subs', { text }));
    if (r && !r.error) { Sk.toast('Сохранено, обновляю список…'); Sk.loadVpn(true); }
  };
  // Ссылка и QR для телефона (v2rayNG, Hiddify, v2RayTun, Streisand)
  Sk.showQr = async (id) => {
    let sh;
    try { sh = await Sk.api('vpn/share?id=' + encodeURIComponent(id)); } catch { Sk.toast('Программа не отвечает'); return; }
    if (!sh || !sh.link) { Sk.toast((sh && sh.error) || 'Для этого сервера нет ссылки'); return; }
    let d = $('#sk-qr');
    if (!d) {
      d = document.createElement('dialog');
      d.id = 'sk-qr';
      d.className = 'sk-qr';
      d.innerHTML = '<div class="sk-qr-in"><b class="t"></b><img alt="QR-код для телефона">' +
        '<ol class="sk-steps sk-small"><li>Установите на телефон приложение: Android — Hiddify, v2rayNG или v2RayTun; iPhone — v2RayTun, Streisand или Happ.</li>' +
        '<li>В приложении нажмите «+» → «Сканировать QR-код» и наведите камеру на код. Без камеры: «Копировать ссылку», перешлите её себе и выберите в приложении «Импорт из буфера».</li>' +
        '<li>Выберите появившийся сервер и включите VPN.</li></ol>' +
        '<p class="sk-muted sk-small">Здесь один сервер: если он перестанет работать, придётся брать новый QR. Чтобы на телефоне был весь список и обновлялся сам — <a href="#" data-a="phone">подписка для телефона</a>.</p>' +
        '<textarea class="sk-textarea" rows="3" readonly></textarea><div class="sk-row"><button class="sk-btn primary" data-a="copy">Копировать ссылку</button><button class="sk-btn" data-a="close">Закрыть</button></div></div>';
      document.body.append(d);
      d.querySelector('[data-a=close]').onclick = () => d.close();
      d.querySelector('[data-a=phone]').onclick = (e) => { e.preventDefault(); d.close(); Sk.emit('phone'); };
      d.onclick = (e) => { if (e.target === d) d.close(); };
      d.querySelector('[data-a=copy]').onclick = async () => {
        const ta = d.querySelector('textarea');
        try { await navigator.clipboard.writeText(ta.value); } catch { ta.select(); document.execCommand('copy'); }
        Sk.toast('Ссылка скопирована');
      };
    }
    d.querySelector('.t').textContent = sh.title;
    d.querySelector('img').src = '/api/vpn/qr?id=' + encodeURIComponent(id);
    d.querySelector('textarea').value = sh.link;
    if (!d.open) d.showModal();
  };

  // ---------------------------------------------------------------- куски HTML

  const H = Sk.h = {};
  H.flag = (cc) => `<span class="cc cc-${esc(String(cc || '').toLowerCase())}">${esc(cc)}</span>`;
  H.cellText = (r) => r.refused ? `${r.text} (код ${r.status})` : r.ok ? `открывается, ${r.ms} мс` : r.text;
  H.cell = (r) => {
    if (!r) return '<span class="sk-cell wait"></span>';
    return `<span class="sk-cell ${r.refused ? 'warn' : r.ok ? 'ok' : 'no'}" title="${esc(H.cellText(r))}">${r.refused ? '!' : r.ok ? '✓' : '✕'}</span>`;
  };
  H.pingCls = (ms) => ms == null ? 'none' : ms < 90 ? 'good' : ms < 200 ? 'mid' : 'slow';
  H.pingText = (p) => !p ? '—' : p.ok && p.ms != null ? p.ms + ' мс' : p.ok === false ? (p.how === 'real' ? 'не работает' : 'нет ответа') :
    p.tcp != null ? `TCP ${p.tcp} мс` : 'нет ответа';
  H.pingTitle = (p) => !p ? 'ещё не проверяли' : p.how === 'real' ? (p.ok ? `настоящий запрос через сервер${p.ip ? ', выход ' + p.ip : ''}` : 'запрос через сервер не прошёл' + (p.err ? ': ' + p.err : '')) :
    p.how === 'icmp' ? 'пинг (ICMP или TCP)' : 'сервер ответил по TCP, через него ещё не проверяли';
  H.ping = (s) => {
    const p = s.p, cls = !p ? (Sk.pinging ? 'wait' : 'none') : p.ok && p.ms != null ? H.pingCls(p.how === 'real' ? p.ms / 4 : p.ms) : p.ok === false ? 'none' : 'wait';
    if (s.kind === 'gate' && p && p.ok) return `<span class="ping ${cls}" title="${esc(H.pingTitle(p))}">пинг ${p.ms} мс</span>`;
    return `<span class="ping ${cls}" title="${esc(H.pingTitle(p))}">${Sk.pinging && !p ? '…' : H.pingText(p)}</span>`;
  };
  H.proto = (s) => {
    if (!s || s.kind === 'gate' || s.proto === 'l2tp') return 'VPN Gate';
    const sec = s.sec === 'reality' ? 'Reality' : s.sec === 'tls' ? 'TLS' : '';
    const net = s.net && s.net !== 'raw' ? s.net : '';
    return [{ vless: 'VLESS', vmess: 'VMess', trojan: 'Trojan', ss: 'Shadowsocks' }[s.proto] || s.proto, sec, net].filter(Boolean).join(' · ');
  };
  H.testText = (t) => !t || !t.running ? '' : t.stage === 'install' ? 'Скачиваю ядро Xray…' :
    `${t.stage === 'real' ? 'Проверяю через серверы' : 'Проверяю связь с серверами'}: ${t.done} из ${t.total}`;
  H.mbit = (bps) => bps ? (bps / 1e6).toFixed(bps < 1e7 ? 1 : 0) : '—';
  H.alerts = (arr) => arr.map(([cls, title, text, btn]) =>
    `<div class="sk-alert ${cls}"><div><b>${esc(title)}</b>${text}</div>${btn || ''}</div>`).join('');
  H.links = () =>
    `<a class="sk-donate" href="https://dalink.to/olegche" target="_blank" rel="noopener">${ICON.heart}<span>Помощь проекту</span></a>` +
    `<a class="sk-contact" href="https://t.me/PravDoruB" target="_blank" rel="noopener">${ICON.tg}<span>Контакты</span></a>`;

  // Кнопки для пропавших файлов zapret: подписи с сервера (engine.button_name) - их же называют сообщения об ошибках.
  H.zapretButtons = (z, D) => {
    if (!z || z.version) return '';
    const def = z.broken && D && D.active && D.excluded !== true ?
      '<button class="sk-btn primary" data-do="defender" title="Добавить папку zapret в исключения Защитника Windows и переустановить zapret">Добавить в исключения Защитника Windows</button>' : '';
    return `<div class="sk-row" style="margin:0;flex:none">${def}<button class="sk-btn${def ? '' : ' primary'}" data-do="install">${esc(z.button || 'Установить zapret')}</button></div>`;
  };
  H.zapretMissingText = (z, D) => {
    const btn = '«' + esc(z.button || 'Переустановить zapret') + '»';
    if (D && D.active && D.excluded === true) return `Скорее всего, их удалил антивирус. Папка <code>zapret</code> уже в исключениях Защитника Windows — нажмите ${btn}. Если файлы снова пропадут, проверьте, нет ли другого антивируса.`;
    if (D && D.active) return `Скорее всего, их удалил Защитник Windows: драйвер WinDivert он считает «потенциально опасной программой». Нажмите «Добавить в исключения Защитника Windows» — программа добавит туда папку <code>zapret</code> и сама переустановит его.`;
    return `Скорее всего, их удалил антивирус. Добавьте папку <code>zapret</code> программы в исключения антивируса и нажмите ${btn}.`;
  };

  Sk.bypassAlerts = () => {
    const S = Sk.S, a = [];
    if (!S) return a;
    const z = S.zapret;
    if (S.busy) a.push(['info', 'Подождите: ' + S.busy + '…', '']);
    if (!z.version && !S.busy) {
      a.push(['warn', z.broken ? 'Не хватает файлов zapret: ' + z.missing.join(', ') : 'Движок zapret ещё не установлен',
        z.broken ? H.zapretMissingText(z, S.defender) :
          'Программа скачает его с официального GitHub (bol-van/zapret) и сверит контрольную сумму.',
        H.zapretButtons(z, S.defender)]);
    }
    if (S.error) a.push(['bad', 'Ошибка', esc(S.error), '']);
    if (S.conflicts && S.conflicts.length) a.push(['warn', 'Запущена другая программа обхода',
      'Она мешает драйверу WinDivert: ' + S.conflicts.map(esc).join(', ') + '. Закройте её (или удалите её службу).', '']);
    if (!S.admin) a.push(['bad', 'Нет прав администратора', 'Без них драйвер WinDivert не запустится. Откройте программу ярлыком «Skvoz».', '']);
    if (!S.strategy && z.version && !S.picking) a.push(['info', 'Первый запуск', 'Нажмите «Подобрать лучшую стратегию»: программа сама проверит все способы обхода на вашем провайдере (1–3 минуты) и включит лучший.', '']);
    return a;
  };

  Sk.vpnAlerts = () => {
    const V = Sk.V, a = [];
    if (!V) return a;
    if (V.error) a.push(['bad', 'Список серверов', esc(V.error) + (V.items.length ? ' Показан прошлый список.' : ''), '']);
    const bad = (V.sources || []).filter((s) => s.on && s.error);
    if (bad.length) a.push(['warn', 'Не все списки обновились', bad.map((s) => `${esc(s.name)}: ${esc(s.error)}`).join('<br>'), '']);
    if (Sk.method === 'openvpn' && !V.openvpn) a.push(['warn', 'OpenVPN не установлен', 'Нужен только для серверов VPN Gate. Поставьте OpenVPN Community с <a href="https://openvpn.net/community-downloads/" target="_blank" rel="noopener">openvpn.net</a> или подключайтесь через L2TP/IPsec — он встроен в Windows.', '']);
    if (Sk.S && Sk.S.enabled && Sk.vpnState().key === 'on') a.push(['info', 'Обход и VPN включены вместе', 'Через VPN сайты открываются и без обхода; если что-то стало хуже — выключите обход.', '']);
    return a;
  };

  H.dnsNote = (hosts) => {
    const S = Sk.S;
    return `<div class="sk-alert warn"><div><b>Провайдер подменяет DNS: ${hosts.slice(0, 6).map(esc).join(', ')}${hosts.length > 6 ? '…' : ''}</b>` +
      `Программа проверяла по настоящим адресам, а браузер получит поддельные. ${S && S.doh.on ? 'Защищённый DNS уже включён — перезапустите браузер.' : 'Включите «Защищённый DNS в браузерах» в настройках.'}</div>` +
      (S && !S.doh.on ? '<button class="sk-btn" data-do="doh">Включить</button>' : '') + '</div>';
  };

  H.pickProgress = (p) => {
    if (!p || !p.running) return '';
    const pct = p.total ? Math.round(100 * p.done / p.total) : 3;
    const t = p.phase === 'dns' ? 'Узнаю настоящие адреса сайтов…' : p.phase === 'baseline' ? 'Проверяю сайты без обхода…' : `Проверяю: ${p.current} (${p.done} из ${p.total})`;
    return `<div class="sk-progress"><i style="width:${pct}%"></i><span>${esc(t)}</span></div>`;
  };

  // Таблица подбора: строки — стратегии, столбцы — сайты (compact — списком, для узких окон)
  H.pickTable = (p, compact) => {
    if (!p || !p.results) return '';
    const T = p.targets || [];
    const total = T.filter((t) => t.id !== 'control').length;
    const cur = (id) => Sk.S && Sk.S.strategy && Sk.S.strategy.id === id;
    const btn = (r) => p.running || cur(r.id) ? '' : `<button class="sk-btn small" data-use="${esc(r.id)}">Включить</button>`;
    const nameOf = (r) => esc(r.name) + (r.id === p.best ? '<span class="sk-badge">лучшая</span>' : '') + (cur(r.id) ? '<span class="sk-badge cur">включена</span>' : '');
    if (compact) {
      const row = (name, r, extra) => `<div class="sk-prow${r && r.id === p.best ? ' best' : ''}"><div class="sk-prow-top"><span>${name}</span>` +
        `<b class="sk-score">${r.error ? '' : `${r.ok} из ${total}${r.control === false ? ' ⚠' : ''}`}</b></div>` +
        (r.error ? `<small class="sk-muted">${esc(r.error)}</small>` : `<div class="sk-dots">${T.map((t) => H.cell(r.cells[t.id])).join('')}</div>`) + (extra || '') + '</div>';
      let h = p.baseline ? row('Без обхода', { ...p.baseline, control: true }) : '';
      for (const r of p.results) h += row(nameOf(r), r, btn(r));
      return `<div class="sk-plist">${h}</div>`;
    }
    let h = '<tr><th class="name">Способ</th>' + T.map((t) => `<th class="vert" title="${esc(t.host)}"><span>${esc(t.name)}</span></th>`).join('') + '<th>Открылось</th><th></th></tr>';
    if (p.baseline) h += `<tr class="base"><td class="name">Без обхода</td>${T.map((t) => `<td>${H.cell(p.baseline.cells[t.id])}</td>`).join('')}<td class="score">${p.baseline.ok} из ${total}</td><td></td></tr>`;
    for (const r of p.results) {
      if (r.error) { h += `<tr><td class="name">${nameOf(r)}</td><td colspan="${T.length}" class="sk-muted wrap">${esc(r.error)}</td><td></td><td></td></tr>`; continue; }
      const warn = r.control ? '' : ' title="ломает обычные сайты (ya.ru не открылся)"';
      h += `<tr class="${r.id === p.best ? 'best' : ''}"><td class="name">${nameOf(r)}</td>${T.map((t) => `<td>${H.cell(r.cells[t.id])}</td>`).join('')}` +
        `<td class="score"${warn}>${r.ok} из ${total}${r.control ? '' : ' ⚠'}</td><td>${btn(r)}</td></tr>`;
    }
    return `<div class="sk-table-wrap"><table class="sk-table sk-pick-table">${h}</table></div>`;
  };

  H.pickNotes = (p) => {
    if (!p) return '';
    const T = p.targets || [];
    const total = T.filter((t) => t.id !== 'control').length;
    const notes = [];
    const poisoned = Object.entries(p.dns || {}).filter(([, d]) => d.poisoned).map(([h]) => h);
    if (!p.running) {
      if (p.error) notes.push(`<div class="sk-alert bad"><div><b>Подбор остановлен</b>${esc(p.error)}${Sk.S && !Sk.S.busy && !Sk.S.zapret.version ? H.zapretButtons(Sk.S.zapret, Sk.S.defender).replace('margin:0', 'margin:10px 0 0') : ''}</div></div>`);
      else if (p.best) {
        const b = p.results.find((r) => r.id === p.best);
        notes.push(`<div class="sk-alert info"><div><b>Лучшая: ${esc(b.name)} — открылось ${b.ok} из ${total} (без обхода — ${p.baseline.ok})</b>` +
          (p.gain ? (p.applied ? 'Она уже включена.' : 'Нажмите «Включить» в её строке.') :
            'Обход не открыл ничего сверх того, что и так работает, поэтому сам я его не включал. Если нужный сайт не открывается — добавьте его в «Свои сайты для проверки» и подберите заново.') + '</div></div>');
      } else if (p.results && p.results.length) {
        notes.push('<div class="sk-alert warn"><div><b>Ни одна стратегия не помогла</b>Проверьте, не мешает ли другая программа обхода или антивирус, и попробуйте ещё раз. Если не поможет — у вашего провайдера блокировка, которую локально не обойти: нужен VPN.</div></div>');
      }
      if (p.unfixable && p.unfixable.length && p.best) {
        notes.push(`<div class="sk-alert warn"><div><b>Не открывается ни с одной стратегией: ${p.unfixable.map(esc).join(', ')}</b>Скорее всего, это блокировка по IP-адресу или сайт сам закрыт для России. Такое локальный обход не лечит — поможет только VPN.</div></div>`);
      }
    }
    if (poisoned.length) notes.push(H.dnsNote(poisoned));
    return notes.join('');
  };

  H.checkList = (r) => {
    if (!r) return '';
    if (r.loading) return '<span class="sk-muted">Проверяю сайты (до полуминуты)…</span>';
    return '<div class="sk-sites">' + r.targets.map((t) => {
      const c = r.cells[t.id];
      return `<div class="sk-site${c.refused ? ' warn' : c.ok ? ' ok' : ' no'}">${H.cell(c)}<div><b>${esc(t.name)}</b><small>${esc(H.cellText(c))}</small></div></div>`;
    }).join('') + '</div>';
  };
  H.checkNote = (r) => {
    if (!r || r.loading) return '';
    const poisoned = Object.entries(r.dns || {}).filter(([, d]) => d.poisoned).map(([h]) => h);
    return (Object.values(r.cells).some((c) => c.refused) ? '<p class="sk-muted sk-small">«Отвечает, но отказывает в доступе» — связь с сайтом есть, отказывает он сам: так бывает из-за защиты от ботов (тогда в браузере он откроется), ограничения по стране или закрытой страницы.</p>' : '') +
      (poisoned.length ? H.dnsNote(poisoned) : '');
  };

  H.serverActs = (s) => {
    const cur = Sk.vpnState().conn;
    const on = cur && cur.id === s.id && Sk.vpnState().key === 'on';
    return (on ? '<button class="sk-btn small" data-vpn-off>Отключить</button>' : `<button class="sk-btn small primary" data-vpn="${esc(s.id)}">Подключить</button>`) +
      (s.kind === 'gate' ? `<a class="sk-btn small ghost" href="/api/vpn/ovpn?id=${encodeURIComponent(s.id)}" title="Файл для OpenVPN">.ovpn</a>` :
        `<button class="sk-btn small ghost" data-qr="${esc(s.id)}" title="Ссылка и QR-код для телефона">QR</button>`);
  };
  H.srcName = (id) => { const s = Sk.V && (Sk.V.sources || []).find((x) => x.id === id); return s ? s.name : id; };

  // ---------------------------------------------------------------- готовые блоки

  const UI = Sk.ui = {};
  const whenVisible = (el, fn) => {
    const io = new IntersectionObserver((es) => { if (es.some((e) => e.isIntersecting)) { io.disconnect(); fn(); } });
    io.observe(el);
  };

  UI.alerts = (el) => Sk.on('status', () => { const h = H.alerts(Sk.bypassAlerts()); el.innerHTML = h; el.hidden = !h; });
  UI.vpnAlerts = (el) => {
    const r = () => { const h = H.alerts(Sk.vpnAlerts()); el.innerHTML = h; el.hidden = !h; };
    Sk.on('vpn', r); Sk.on('status', r);
  };

  UI.update = (el) => {
    el.innerHTML = '<div class="sk-update"><div><b>Доступна версия <span class="v"></span>.</b> <span class="sk-muted n"></span></div><button class="sk-btn primary">Обновить</button></div>';
    el.hidden = true;
    el.querySelector('button').onclick = (e) => Sk.applyUpdate(e.currentTarget);
    Sk.on('status', () => {
      const u = Sk.S && Sk.S.update;
      el.hidden = !(u && u.available);
      if (!el.hidden) { el.querySelector('.v').textContent = u.latest; el.querySelector('.n').textContent = (u.news || []).join(' · '); }
    });
  };

  UI.version = (el) => Sk.on('status', () => { el.textContent = Sk.S ? 'v' + Sk.S.version : ''; });
  UI.links = (el) => { el.classList.add('sk-links'); el.innerHTML = H.links(); };
  UI.quit = (el) => {
    el.innerHTML = `<button class="sk-btn sk-quit">${ICON.exit}<span>${esc(el.dataset.label || 'Выключить всё и выйти')}</span></button>`;
    el.firstChild.onclick = Sk.quit;
  };
  UI.about = (el) => {
    el.classList.add('sk-about');
    el.innerHTML = 'Skvoz — обход DPI на движке <a href="https://github.com/bol-van/zapret" target="_blank" rel="noopener">zapret</a>. Обход работает напрямую, без чужих серверов. VPN — бесплатные серверы из открытых списков (<a href="https://github.com/igareck/vpn-configs-for-russia" target="_blank" rel="noopener">igareck</a>, <a href="https://www.vpngate.net/" target="_blank" rel="noopener">VPN Gate</a>, свои подписки) через ядро <a href="https://github.com/XTLS/Xray-core" target="_blank" rel="noopener">Xray</a>. Окно можно закрыть — обход продолжит работать; открыть снова — ярлыком «Skvoz».';
  };

  // Подбор стратегии: кнопка, прогресс, таблица, выводы. data-compact — списком; data-nobtn — без своей кнопки.
  UI.pick = (el, o) => {
    el.innerHTML = `<div class="sk-pick"><div class="sk-row sk-pick-head"><span class="sk-pick-sum sk-muted"></span>` +
      `${o.nobtn ? '' : '<button class="sk-btn primary" data-a="start">Подобрать лучшую стратегию</button>'}<button class="sk-btn small" data-a="stop" hidden>Остановить</button></div>` +
      '<div class="sk-pick-prog"></div><div class="sk-pick-body"></div><div class="sk-pick-notes"></div></div>';
    const start = el.querySelector('[data-a=start]'), stop = el.querySelector('[data-a=stop]');
    if (start) start.onclick = () => Sk.startPick(start);
    stop.onclick = () => Sk.stopPick(stop);
    const r = () => {
      const p = Sk.P, S = Sk.S, running = !!(p && p.running) || !!(S && S.picking);
      stop.hidden = !running;
      if (start) { start.hidden = running; start.disabled = !S || !!S.busy; start.textContent = p && p.results ? 'Подобрать заново' : 'Подобрать лучшую стратегию'; }
      const l = Sk.lastPick();
      el.querySelector('.sk-pick-sum').textContent = running ? '' : p && p.results ? '' :
        l && !l.best ? `Последний подбор — ${l.date}: ни одна стратегия не сработала, без обхода открылось ${l.base_ok} из ${l.total}.` :
        l ? `Последний подбор — ${l.date}: лучшая открыла ${l.best_ok} из ${l.total}, без обхода — ${l.base_ok}.` : 'Программа по очереди проверит все способы обхода на вашем провайдере (1–3 минуты) и включит лучший.';
      el.querySelector('.sk-pick-prog').innerHTML = H.pickProgress(p);
      el.querySelector('.sk-pick-body').innerHTML = H.pickTable(p, !!o.compact);
      el.querySelector('.sk-pick-notes').innerHTML = H.pickNotes(p);
    };
    Sk.on('pick', r); Sk.on('status', r);
  };

  UI.check = (el, o) => {
    el.innerHTML = `<div class="sk-row sk-check-head">${o.nobtn ? '' : '<button class="sk-btn" data-a="check">Проверить сайты</button>'}<span class="sk-muted sk-when"></span></div><div class="sk-check-list"></div><div class="sk-check-note"></div>`;
    const b = el.querySelector('[data-a=check]');
    if (b) b.onclick = () => Sk.checkSites(b);
    const r = () => {
      const c = Sk.check;
      if (b) b.disabled = !!(Sk.S && Sk.S.picking) || !!(c && c.loading);
      el.querySelector('.sk-when').textContent = c && c.when ? (c.vpn ? 'через VPN' + (c.vpn.country ? ` (${c.vpn.country})` : '') : c.enabled ? 'с обходом' : 'без обхода') + ', ' + c.when.toLocaleTimeString().slice(0, 5) :
        c ? '' : 'Откроет каждый сайт из набора и покажет, что работает прямо сейчас.';
      el.querySelector('.sk-check-list').innerHTML = H.checkList(c);
      el.querySelector('.sk-check-note').innerHTML = H.checkNote(c);
    };
    Sk.on('check', r); Sk.on('status', r);
  };

  UI.testsites = (el) => {
    el.innerHTML = '<p class="sk-muted">Добавьте сайты, которые у вас не открываются, — подбор стратегии будет учитывать и их. Через пробел или запятую.</p>' +
      '<div class="sk-row"><input class="sk-input" type="text" placeholder="например: rutracker.org medium.com"><button class="sk-btn">Сохранить</button></div>';
    const i = el.querySelector('input'), b = el.querySelector('button');
    b.onclick = () => Sk.saveTestSites(i.value, b);
    i.onkeydown = (e) => { if (e.key === 'Enter') b.click(); };
    Sk.on('status', () => { if (Sk.S && document.activeElement !== i) i.value = (Sk.S.settings.test_sites || []).join(' '); });
  };

  UI.lists = (el, o) => {
    let key = 'my';
    el.innerHTML = '<div class="sk-tabs" role="tablist">' + Object.entries(Sk.LIST_NAMES).map(([k, n]) => `<button class="sk-tab" data-list="${k}">${n} <i></i></button>`).join('') + '</div>' +
      `<p class="sk-muted sk-list-help"></p><textarea class="sk-textarea" rows="${o.rows || 8}" spellcheck="false"></textarea>` +
      '<div class="sk-row"><button class="sk-btn" data-a="save">Сохранить список</button><button class="sk-btn" data-a="clear">Очистить</button></div>' +
      '<label class="sk-check"><input type="checkbox" data-a="all"><span>Применять обход ко всем сайтам (кроме исключений) — если нужный сайт не попадает в списки. Может замедлить или сломать отдельные сайты.</span></label>';
    const ta = el.querySelector('textarea'), save = el.querySelector('[data-a=save]'), clear = el.querySelector('[data-a=clear]'), all = el.querySelector('[data-a=all]');
    const show = (k) => {
      key = k;
      el.querySelectorAll('.sk-tab').forEach((b) => { b.classList.toggle('on', b.dataset.list === k); b.querySelector('i').textContent = Sk.lists ? Sk.listCount(b.dataset.list) : ''; });
      ta.value = (Sk.lists && Sk.lists[k]) || '';
      ta.readOnly = k === 'default' || k === 'auto';
      el.querySelector('.sk-list-help').textContent = Sk.LIST_HELP[k];
      save.hidden = k === 'default' || k === 'auto';
      clear.hidden = k !== 'auto';
    };
    el.querySelector('.sk-tabs').onclick = (e) => { const t = e.target.closest('.sk-tab'); if (t) show(t.dataset.list); };
    save.onclick = () => Sk.saveList(key, ta.value, save);
    clear.onclick = () => Sk.clearAuto(clear);
    all.onchange = () => Sk.setSetting('all_sites', all.checked);
    Sk.on('lists', () => show(key));
    Sk.on('status', () => { if (Sk.S && document.activeElement !== all) all.checked = !!Sk.S.settings.all_sites; });
    show(key);
  };

  // Настройки. data-parts="toggles,doh,engine" — какие части показать (по умолчанию все).
  UI.settings = (el, o) => {
    const parts = (o.parts || 'toggles,doh,engine').split(',');
    let h = '';
    if (parts.includes('toggles')) {
      h += [['autostart', 'Запускать вместе с Windows (обход включится сам)'],
        ['nouac', 'Открывать программу без запроса прав администратора (через Планировщик заданий)'],
        ['quic', 'Обрабатывать QUIC (HTTP/3) — нужно YouTube в Chrome/Edge']]
        .map(([k, t]) => `<label class="sk-check sk-switch"><input type="checkbox" data-k="${k}"><span>${t}</span></label>`).join('');
    }
    if (parts.includes('doh')) {
      h += '<div class="sk-setting"><div><b>Защищённый DNS в браузерах</b><div class="sk-muted">Провайдер подменяет адреса части сайтов. DNS-over-HTTPS в Edge, Chrome, Яндекс.Браузере и Firefox это обходит. Включается политикой (браузер напишет «управляется организацией»).</div></div><button class="sk-btn" data-a="doh">…</button></div>';
    }
    if (parts.includes('engine')) {
      h += '<div class="sk-setting"><div><b>Движок zapret</b><div class="sk-muted sk-zver"></div></div><button class="sk-btn" data-a="zapret">Установить zapret</button></div>';
    }
    el.innerHTML = h;
    el.querySelectorAll('[data-k]').forEach((i) => { i.onchange = () => Sk.setSetting(i.dataset.k, i.checked); });
    const doh = el.querySelector('[data-a=doh]'), zb = el.querySelector('[data-a=zapret]');
    if (doh) doh.onclick = () => Sk.toggleDoh(doh);
    if (zb) zb.onclick = () => Sk.installZapret(zb);
    Sk.on('status', () => {
      const S = Sk.S;
      if (!S) return;
      el.querySelectorAll('[data-k]').forEach((i) => { if (document.activeElement !== i) i.checked = !!S.settings[i.dataset.k]; });
      if (doh) doh.textContent = S.doh.on ? 'Выключить' : 'Включить';
      if (zb) {
        el.querySelector('.sk-zver').textContent = S.zapret.version ? 'Установлен ' + S.zapret.version + ' (github.com/bol-van/zapret)' : S.zapret.broken ? 'Не хватает файлов' : 'Не установлен';
        zb.textContent = S.zapret.button || 'Установить zapret';
      }
    });
  };

  UI.own = (el, o) => {
    el.innerHTML = '<p class="sk-muted">Строка: <code>Название | --dpi-desync=... другие параметры</code>. Параметры TLS-профиля winws; файлы — <code>@fake/имя.bin</code>. Попадут в подбор.</p>' +
      `<textarea class="sk-textarea" rows="${o.rows || 4}" spellcheck="false"></textarea><div class="sk-row"><button class="sk-btn">Сохранить</button></div>`;
    const ta = el.querySelector('textarea'), b = el.querySelector('button');
    b.onclick = () => Sk.saveOwn(ta.value, b);
    Sk.on('strats', () => { if (document.activeElement !== ta) ta.value = Sk.strats.own_text || ''; });
  };

  UI.log = (el) => {
    el.innerHTML = '<div class="sk-row"><button class="sk-btn small">Показать журнал winws и параметры запуска</button></div><pre class="sk-log" hidden></pre>';
    const b = el.querySelector('button'), pre = el.querySelector('pre');
    b.onclick = async () => {
      b.disabled = true;
      try { pre.textContent = await Sk.loadLog(); pre.hidden = false; b.textContent = 'Обновить журнал'; } catch { Sk.toast('Программа не отвечает'); }
      b.disabled = false;
    };
  };

  UI.strategies = (el) => {
    const r = () => {
      const R = Sk.strats;
      if (!R) return;
      el.innerHTML = '<div class="sk-strats">' + R.items.map((s) => {
        const cur = s.id === R.current;
        return `<div class="sk-strat${cur ? ' cur' : ''}"><div><b>${esc(s.name)}</b>${cur ? '<span class="sk-badge cur">включена</span>' : ''}${s.own ? ' <span class="sk-muted">(своя)</span>' : ''}` +
          `<code title="${esc(s.args)}">${esc(s.error ? 'ошибка: ' + s.error : s.args)}</code></div>` +
          (cur || s.error ? '' : `<button class="sk-btn small" data-use="${esc(s.id)}">Включить</button>`) + '</div>';
      }).join('') + '</div>';
    };
    Sk.on('strats', r);
  };

  UI.vpnMethod = (el) => {
    el.innerHTML = '<div class="sk-seg" role="radiogroup" aria-label="Способ подключения к VPN Gate"><span class="sk-muted">VPN Gate через:</span>' +
      '<button class="sk-seg-b" data-method="l2tp" title="Встроен в Windows, ничего ставить не нужно">L2TP/IPsec (Windows)</button>' +
      '<button class="sk-seg-b" data-method="openvpn" title="Нужен установленный OpenVPN">OpenVPN</button></div>';
    const r = () => el.querySelectorAll('.sk-seg-b').forEach((b) => b.classList.toggle('on', b.dataset.method === Sk.method));
    Sk.on('vpn', r); r();
  };

  UI.vpnTools = (el) => {
    el.innerHTML = '<div class="sk-row sk-vpn-tools"><button class="sk-btn primary" data-a="best">Подключить самый быстрый</button><button class="sk-btn" data-a="ping">Проверить серверы</button><button class="sk-btn" data-a="refresh">Обновить списки</button><span class="sk-muted sk-small sk-test"></span></div>';
    const best = el.querySelector('[data-a=best]'), ping = el.querySelector('[data-a=ping]'), tt = el.querySelector('.sk-test');
    best.onclick = () => Sk.vpnBest();
    ping.onclick = () => { Sk.needVpn(); Sk.pingVpn(); };
    el.querySelector('[data-a=refresh]').onclick = Sk.refreshVpn;
    const r = () => {
      const V = Sk.V, t = V && V.test;
      ping.disabled = Sk.pinging;
      ping.textContent = Sk.pinging ? 'Проверяю…' : Sk.country ? 'Проверить серверы страны' : 'Проверить серверы';
      tt.textContent = Sk.pinging ? H.testText(t) : V && V.ping_time ? 'проверено в ' + new Date(V.ping_time * 1000).toLocaleTimeString().slice(0, 5) : '';
      best.disabled = Sk.vpnState().key === 'connecting';
      best.textContent = Sk.country ? 'Подключить самый быстрый в стране' : 'Подключить самый быстрый';
    };
    Sk.on('vpn', r); Sk.on('status', r);
    whenVisible(el, Sk.needVpn);
  };

  UI.vpnCountries = (el) => {
    const r = () => {
      const V = Sk.V;
      if (!V) { el.innerHTML = '<span class="sk-muted">Загружаю списки серверов…</span>'; return; }
      const cs = Sk.countries(), all = Sk.servers().length;
      el.innerHTML = '<div class="sk-countries">' + ((V.items.length ? [`<button class="sk-country${Sk.country ? '' : ' on'}" data-cc=""><span class="cc cc-all">★</span><span><b>Все страны</b><small>${num(all, 'сервер', 'сервера', 'серверов')}</small></span></button>`] : [])
        .concat(cs.map((c) => `<button class="sk-country${Sk.country === c.cc ? ' on' : ''}" data-cc="${esc(c.cc)}">${c.cc !== '??' ? H.flag(c.cc) : '<span class="cc cc-all">?</span>'}<span><b>${esc(c.name)}</b><small>${c.n} серв.${c.ok ? ` · ${c.ok} раб.` : ''}${c.best != null ? ` · <i class="ping ${H.pingCls(c.best / 4)}">${c.best} мс</i>` : ''}</small></span></button>`)).join('') ||
        `<span class="sk-muted">${V.loading ? 'Загружаю списки серверов…' : 'Список пуст.'}</span>`) + '</div>';
    };
    Sk.on('vpn', r); r();
    whenVisible(el, Sk.needVpn);
  };

  Sk.vpnCount = () => {
    const V = Sk.V;
    if (!V || !V.items.length) return '';
    return `${num(Sk.countries().length, 'страна', 'страны', 'стран')}, ${num(V.items.length, 'сервер', 'сервера', 'серверов')}` + (V.time ? ' · список от ' + new Date(V.time * 1000).toLocaleTimeString().slice(0, 5) : '');
  };

  // Серверы: таблица (по умолчанию) или карточки (data-layout="cards")
  UI.vpnServers = (el, o) => {
    el.innerHTML = '<div class="sk-row sk-srv-head"><b class="sk-srv-title">Все серверы</b><span class="sk-muted sk-srv-count"></span>' +
      '<label class="sk-check inline"><input type="checkbox" checked><span>Только отвечающие</span></label></div><div class="sk-srv-body"></div>';
    const alive = el.querySelector('input');
    alive.onchange = () => { Sk.alive = alive.checked; Sk.emit('vpn'); };
    const r = () => {
      alive.checked = Sk.alive;
      const V = Sk.V;
      const rows = Sk.visibleServers();
      const cur = Sk.vpnState().conn;
      const cn = Sk.countries().find((c) => c.cc === Sk.country);
      el.querySelector('.sk-srv-title').textContent = Sk.country ? (cn ? cn.name : Sk.country) : 'Все серверы';
      el.querySelector('.sk-srv-count').textContent = Sk.vpnCount();
      const empty = `<div class="sk-muted sk-empty">${!V || V.loading ? 'Загружаю…' : 'Нет серверов'}</div>`;
      if (o.layout === 'cards') {
        el.querySelector('.sk-srv-body').innerHTML = rows.length ? '<div class="sk-srv-cards">' + rows.slice(0, 150).map((s) => {
          const on = cur && cur.id === s.id;
          return `<div class="sk-srv${on ? ' on' : ''}">${H.flag(s.cc)}<div class="sk-srv-main"><b>${esc(s.country)}</b> <span class="sk-muted">${esc(s.city || '')}</span>${on ? '<span class="sk-badge">подключён</span>' : ''}` +
            `<small class="sk-muted">${esc(H.proto(s))} · ${esc(H.srcName(s.src))}</small></div>${H.ping(s)}<div class="sk-srv-acts">${H.serverActs(s)}</div></div>`;
        }).join('') + '</div>' : empty;
      } else {
        el.querySelector('.sk-srv-body').innerHTML = rows.length ? '<div class="sk-table-wrap"><table class="sk-table sk-servers"><tr><th class="name">Сервер</th><th>Задержка</th><th>Протокол</th><th>Список</th><th></th></tr>' +
          rows.slice(0, 150).map((s) => {
            const on = cur && cur.id === s.id;
            const sub = [s.name_cc && s.name_cc !== s.cc ? `в названии ${s.name_cc}` : '', s.kind === 'gate' ? `${H.mbit(s.speed)} Мбит/с · ${s.sessions} чел.` : '', esc(s.host)].filter(Boolean).join(' · ');
            return `<tr class="${on ? 'best' : ''}"><td class="name">${H.flag(s.cc)} <b>${esc(s.country)}</b> <span class="sk-muted">${esc(s.city || '')}</span>${on ? '<span class="sk-badge">подключён</span>' : ''}<br><small class="sk-muted">${sub}</small></td>` +
              `<td>${H.ping(s)}</td><td class="sk-muted">${esc(H.proto(s))}</td><td class="sk-muted sk-small">${esc(H.srcName(s.src))}</td><td class="acts">${H.serverActs(s)}</td></tr>`;
          }).join('') + '</table></div>' : empty;
      }
    };
    Sk.on('vpn', r); Sk.on('status', r);
    whenVisible(el, Sk.needVpn);
  };

  UI.vpnNote = (el) => {
    el.classList.add('sk-muted', 'sk-small');
    el.textContent = 'Задержка — время настоящего запроса через сервер (сайт Cloudflare), страна — по фактическому выходу в интернет. Списки собирают энтузиасты из открытых источников; серверы живут от часов до дней, поэтому программа проверяет их сама. Владелец сервера видит, на какие сайты вы ходите (содержимое HTTPS он не видит) — не пользуйтесь бесплатным VPN для банков и Госуслуг: российские сайты (.ru, .рф) и так идут напрямую.';
  };

  // Источники серверов: включить/выключить, свои подписки
  UI.vpnSources = (el) => {
    el.innerHTML = '<div class="sk-sources"></div><h4>Свои подписки и ссылки</h4><p class="sk-muted sk-small">По одной в строке: адрес подписки (https://…) или ссылка vless://, vmess://, trojan://, ss://. Попадут в список и проверку вместе с остальными.</p>' +
      '<textarea class="sk-textarea" rows="4" spellcheck="false" placeholder="https://example.com/sub.txt"></textarea><div class="sk-row"><button class="sk-btn" data-a="save">Сохранить</button></div>';
    const box = el.querySelector('.sk-sources'), ta = el.querySelector('textarea'), save = el.querySelector('[data-a=save]');
    save.onclick = () => Sk.saveSubs(ta.value, save);
    box.onchange = (e) => { const i = e.target.closest('[data-src]'); if (i) Sk.setSource(i.dataset.src, i.checked); };
    let loaded = false;
    const r = () => {
      const V = Sk.V;
      if (!V) return;
      box.innerHTML = (V.sources || []).map((s) => `<label class="sk-check sk-src"><input type="checkbox" data-src="${esc(s.id)}"${s.on ? ' checked' : ''}><span><b>${esc(s.name)}</b>` +
        ` <span class="sk-muted">${s.on && s.count != null ? s.count + ' серв.' : s.on ? '…' : 'выключен'}${s.error ? ' · <span class="sk-err">ошибка</span>' : ''}</span><br><small class="sk-muted">${esc(s.note)}${s.repo ? ` · <a href="https://github.com/${esc(s.repo)}" target="_blank" rel="noopener">${esc(s.repo)}</a>` : ''}</small></span></label>`).join('');
      if (!loaded) { loaded = true; Sk.api('vpn/subs').then((x) => { if (document.activeElement !== ta) ta.value = x.text || ''; }).catch(() => {}); }
    };
    Sk.on('vpn', r); r();
    whenVisible(el, Sk.needVpn);
  };

  // Подписка для телефона: QR и адрес списка серверов + инструкция по приложениям
  const PHONE_APPS = {
    hiddify: ['Hiddify', 'Android, iPhone, компьютер · самый простой',
      ['Установите Hiddify: Google Play / App Store или github.com/hiddify/hiddify-app.',
        'Нажмите «Новый профиль» (+) → «Сканировать QR-код» и наведите камеру на код слева. Без камеры: скопируйте адрес, перешлите себе на телефон и выберите «Добавить из буфера обмена».',
        'Включите большую кнопку подключения. Hiddify сам проверит серверы и выберет самый быстрый рабочий; список он обновляет сам.']],
    v2rayng: ['v2rayNG', 'Android',
      ['Установите v2rayNG: Google Play или github.com/2dust/v2rayNG.',
        'Меню ☰ → «Группы подписок» → «+». В поле «URL» вставьте адрес подписки, в «Примечания» — Skvoz, сохраните (✓). Можно и сканером QR (значок справа вверху), но тогда проверьте, что адрес попал именно в «Группы подписок».',
        'На главном экране ⋮ → «Обновить подписку»: появится список серверов.',
        '⋮ → «Проверить реальную задержку», затем ⋮ → «Сортировать по результату». Выберите верхний сервер и нажмите ▶ внизу.',
        'Раз в день-два повторяйте шаги 3–4: бесплатные серверы быстро меняются.']],
    ios: ['iPhone', 'v2RayTun, Streisand, Happ',
      ['Установите из App Store v2RayTun, Streisand или Happ.',
        'Скопируйте адрес подписки и перешлите себе на телефон (или откройте сканер QR в приложении).',
        'В приложении нажмите «+» → «Добавить из буфера» (или «Сканировать QR»). Появится подписка со списком серверов.',
        'Запустите проверку задержки (пинг), выберите сервер с ответом и включите VPN. Разрешите приложению добавить конфигурацию VPN.']],
  };
  UI.vpnPhone = (el) => {
    el.innerHTML = '<p class="sk-muted">Подписка — это адрес списка серверов, а не один сервер. Приложение на телефоне само скачивает список и обновляет его, так что подключение не пропадёт, когда старые серверы умрут. Это те же списки, из которых берёт серверы программа.</p>' +
      '<div class="sk-tabs" data-k="subs"></div><p class="sk-muted sk-small" data-k="note"></p>' +
      '<div class="sk-phone"><img alt="QR-код подписки" data-k="qr"><div class="sk-phone-r">' +
      '<textarea class="sk-textarea" rows="3" readonly data-k="url"></textarea>' +
      '<div class="sk-row"><button class="sk-btn primary" data-k="copy">Копировать адрес</button></div>' +
      '<label class="sk-check"><input type="checkbox" data-k="mirror"><span>Зеркало jsDelivr<br><small class="sk-muted">если телефон не может скачать подписку с GitHub; обновляется с задержкой до 12 часов</small></span></label></div></div>' +
      '<h4>Как пользоваться</h4><div class="sk-tabs" data-k="apps"></div><p class="sk-muted sk-small" data-k="appnote"></p><ol class="sk-steps" data-k="steps"></ol>' +
      '<h4>Полезно знать</h4><ul class="sk-steps sk-muted">' +
      '<li>В подписке все серверы подряд, без проверки: рабочих среди них меньшая часть. Поэтому на телефоне обязательно проверяйте задержку и берите сервер с ответом.</li>' +
      '<li>«Для мобильного интернета с белыми списками» — на случай, когда оператор пускает только на разрешённые сайты. Дома по Wi-Fi берите «VLESS для России».</li>' +
      '<li>Российские сайты через VPN могут открываться хуже. В Hiddify выберите в настройках регион «Россия» — тогда они пойдут напрямую; в v2rayNG это настраивается в «Маршрутизации».</li>' +
      '<li>Один сервер без подписки — кнопка «QR» у сервера в окне «Страны и серверы».</li></ul>';
    const k = (n) => el.querySelector(`[data-k=${n}]`);
    let items = [], cur = null, app = 'hiddify';
    const show = () => {
      const s = items.find((i) => i.id === cur) || items[0];
      if (!s) return;
      cur = s.id;
      const m = !!(s.mirror && k('mirror').checked);
      k('subs').querySelectorAll('.sk-tab').forEach((t) => t.classList.toggle('on', t.dataset.id === cur));
      k('note').textContent = s.note;
      k('mirror').disabled = !s.mirror;
      k('url').value = m ? s.mirror : s.url;
      k('qr').src = `/api/vpn/phoneqr?id=${encodeURIComponent(s.id)}${m ? '&mirror=1' : ''}`;
    };
    const showApp = () => {
      const [, note, steps] = PHONE_APPS[app];
      k('apps').querySelectorAll('.sk-tab').forEach((t) => t.classList.toggle('on', t.dataset.app === app));
      k('appnote').textContent = note;
      k('steps').innerHTML = steps.map((t) => `<li>${esc(t)}</li>`).join('');
    };
    k('apps').innerHTML = Object.entries(PHONE_APPS).map(([id, [n]]) => `<button class="sk-tab" data-app="${id}">${esc(n)}</button>`).join('');
    k('apps').onclick = (e) => { const t = e.target.closest('.sk-tab'); if (t) { app = t.dataset.app; showApp(); } };
    k('subs').onclick = (e) => { const t = e.target.closest('.sk-tab'); if (t) { cur = t.dataset.id; show(); } };
    k('mirror').onchange = show;
    k('copy').onclick = async () => {
      const ta = k('url');
      try { await navigator.clipboard.writeText(ta.value); } catch { ta.select(); document.execCommand('copy'); }
      Sk.toast('Адрес подписки скопирован');
    };
    showApp();
    whenVisible(el, () => Sk.api('vpn/phone').then((x) => {
      items = x.items || [];
      k('subs').innerHTML = items.map((s) => `<button class="sk-tab" data-id="${esc(s.id)}">${esc(s.name)}</button>`).join('');
      show();
    }).catch(() => { k('note').textContent = 'Программа не отвечает'; }));
  };

  // Текущее подключение: страна, выход, задержка, скорость, QR
  UI.vpnNow = (el, o) => {
    let last = '';
    const r = () => {
      const v = Sk.S && Sk.S.vpn, st = Sk.vpnState(), c = st.conn;
      if (st.key !== 'on' || !c) { el.innerHTML = last = ''; el.hidden = true; return; }
      el.hidden = false;
      const sp = v.speed;
      const html = '<div class="sk-now">' +
        `<div><small class="sk-muted">Выход в интернет</small><b>${H.flag(c.cc)} ${esc(c.exit_ip || c.ip || '')}</b></div>` +
        `<div><small class="sk-muted">Задержка</small><b>${sp && sp.ms ? sp.ms : c.ms || '—'} мс</b></div>` +
        `<div><small class="sk-muted">Скорость</small><b>${v.speeding ? '…' : sp && sp.mbit != null ? sp.mbit + ' Мбит/с' : sp && sp.err ? '—' : 'не мерили'}</b></div>` +
        `<div class="sk-row"><button class="sk-btn small" data-a="speed"${v.speeding ? ' disabled' : ''}>Проверить скорость</button>` +
        (c.method === 'xray' ? `<button class="sk-btn small" data-qr="${esc(c.id)}">QR для телефона</button>` : '') + '</div></div>' +
        (c.method === 'xray' && c.socks && !o.compact ? `<p class="sk-muted sk-small">Браузеры и большинство программ идут через VPN сами (системный прокси). Для Telegram и других программ со своими настройками: SOCKS5 127.0.0.1:${c.socks} или HTTP 127.0.0.1:${c.http}. Российские сайты — напрямую.</p>` : '');
      if (html === last) return;
      el.innerHTML = last = html;
      const b = el.querySelector('[data-a=speed]');
      if (b) b.onclick = () => Sk.vpnSpeed(b);
    };
    Sk.on('status', r);
  };

  // ---------------------------------------------------------------- события и запуск

  document.addEventListener('click', (e) => {
    const t = e.target;
    const use = t.closest('[data-use]');
    if (use) { Sk.useStrategy(use.dataset.use, use); return; }
    const d = t.closest('[data-do]');
    if (d && d.dataset.do === 'install') Sk.installZapret(d);
    if (d && d.dataset.do === 'defender') Sk.defenderExclude(d);
    if (d && d.dataset.do === 'doh') Sk.toggleDoh(d, true);
    const cc = t.closest('[data-cc]');
    if (cc) Sk.setCountry(cc.dataset.cc);
    const qb = t.closest('[data-qr]');
    if (qb) { Sk.showQr(qb.dataset.qr); return; }
    const vb = t.closest('[data-vpn]');
    if (vb) Sk.vpnConnect(vb.dataset.vpn);
    const off = t.closest('[data-vpn-off]');
    if (off) Sk.vpnDisconnect(off);
    const m = t.closest('[data-method]');
    if (m) Sk.setMethod(m.dataset.method);
    const a = t.closest('[data-act]');
    if (a) {
      const f = { toggle: Sk.toggle, pick: Sk.startPick, stop: Sk.stopPick, check: Sk.checkSites, vpnPower: Sk.vpnPower, vpnBest: () => Sk.vpnBest(),
        vpnPing: () => { Sk.needVpn(); Sk.pingVpn(); }, vpnRefresh: Sk.refreshVpn, vpnOff: Sk.vpnDisconnect, vpnSpeed: Sk.vpnSpeed, quit: Sk.quit, doh: Sk.toggleDoh, install: Sk.installZapret }[a.dataset.act];
      if (f) f(a);
    }
  });

  Sk.mount = (root = document) => root.querySelectorAll('[data-sk]').forEach((el) => {
    const f = UI[el.dataset.sk];
    if (f && !el._sk) { el._sk = true; f(el, el.dataset); }
  });

  Sk.start = () => {
    Sk.mount();
    Sk.refresh();
    Sk.loadLists();
    Sk.loadStrats();
    Sk.api('pick').then((p) => { Sk.P = p; emit('pick'); if (p.running) pollPick(); }).catch(() => {});
    setInterval(Sk.refresh, 4000);
  };
})();
