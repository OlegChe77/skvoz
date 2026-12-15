'use strict';
const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
let S = null;            // последний /api/status
let pickTimer = null;
let listKey = 'my';
let lists = {};

async function api(path, body) {
  const opt = body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Skvoz': '1' }, body: JSON.stringify(body) };
  const r = await fetch('/api/' + path, opt);
  return r.json();
}

function toast(text, ms = 4200) {
  const t = $('#toast');
  t.textContent = text;
  t.hidden = false;
  clearTimeout(toast.h);
  toast.h = setTimeout(() => { t.hidden = true; }, ms);
}

async function act(btn, fn) {
  if (btn) btn.disabled = true;
  try {
    const r = await fn();
    if (r && r.error) toast(r.error, 8000);
    return r;
  } catch (e) {
    toast('Программа не отвечает: ' + e.message);
  } finally {
    if (btn) btn.disabled = false;
    refresh();
  }
}

// ---------------------------------------------------------------- состояние

async function refresh() {
  try { S = await api('status'); } catch { $('#state').textContent = 'Программа закрыта'; $('#state-sub').textContent = 'Откройте её ярлыком «Skvoz».'; return; }
  $('#ver').textContent = 'v' + S.version;
  const on = S.enabled && S.running;
  const pw = $('#power');
  pw.classList.toggle('on', on);
  pw.classList.toggle('err', S.enabled && !S.running);
  pw.disabled = S.picking || !!S.busy;
  const st = $('#state');
  st.classList.toggle('on', on);
  st.textContent = S.picking ? 'Идёт подбор стратегии…' : on ? 'Обход включён' : S.enabled ? 'Обход не работает' : 'Обход выключен';
  $('#state-sub').textContent = S.strategy ? 'Стратегия: ' + S.strategy.name : 'Стратегия ещё не выбрана';
  $('#pick').disabled = S.picking || !!S.busy;
  $('#check').disabled = S.picking;
  renderAlerts();
  renderSettings();
  showUpdate(S.update);
  applyTheme(S.settings.theme);
  renderVpnState(S.vpn);
  if (S.picking && !pickTimer) pollPick();
}

function renderAlerts() {
  const a = [];
  const z = S.zapret;
  if (S.busy) a.push(['info', 'Подождите: ' + S.busy + '…', '']);
  if (!z.version && !S.busy) {
    a.push(['warn', z.had ? 'Не хватает файлов zapret: ' + z.missing.join(', ') : 'Движок zapret ещё не установлен',
      (z.had ? 'Скорее всего, их удалил антивирус — добавьте папку <code>zapret</code> программы в исключения. ' : '') +
      'Программа скачает его с официального GitHub (bol-van/zapret) и сверит контрольную сумму.',
      '<button class="btn primary" data-do="install">Установить zapret</button>']);
  }
  if (S.error) a.push(['bad', 'Ошибка', esc(S.error), '']);
  if (S.conflicts && S.conflicts.length) a.push(['warn', 'Запущена другая программа обхода',
    'Она мешает драйверу WinDivert: ' + S.conflicts.map(esc).join(', ') + '. Закройте её (или удалите её службу).', '']);
  if (!S.admin) a.push(['bad', 'Нет прав администратора', 'Без них драйвер WinDivert не запустится. Откройте программу ярлыком «Skvoz».', '']);
  if (!S.strategy && z.version && !S.picking) a.push(['info', 'Первый запуск', 'Нажмите «Подобрать лучшую стратегию»: программа сама проверит все способы обхода на вашем провайдере (1–3 минуты) и включит лучший.', '']);
  $('#alerts').innerHTML = a.map(([cls, title, text, btn]) =>
    `<div class="alert ${cls}"><div><b>${esc(title)}</b>${text}</div>${btn || ''}</div>`).join('');
}

function renderSettings() {
  const s = S.settings;
  for (const k of ['all_sites', 'quic', 'autostart', 'nouac']) {
    const el = $('#' + k.replace('_', '-'));
    if (el && document.activeElement !== el) el.checked = !!s[k];
  }
  if (document.activeElement !== $('#test-sites')) $('#test-sites').value = (s.test_sites || []).join(' ');
  $('#doh').textContent = S.doh.on ? 'Выключить' : 'Включить';
  if (document.activeElement !== $('#theme')) $('#theme').value = s.theme || 'mint';
  const z = S.zapret;
  $('#zver').textContent = z.version ? 'Установлен ' + z.version + ' (github.com/bol-van/zapret)' : 'Не установлен';
  $('#zinstall').textContent = z.version ? 'Обновить zapret' : 'Установить zapret';
}

// ---------------------------------------------------------------- подбор

function cellHtml(r) {
  if (!r) return '<span class="cell wait"></span>';
  const t = r.ok ? `открывается, ${r.ms} мс` : r.text;
  return `<span class="cell ${r.ok ? 'ok' : 'no'}" title="${esc(t)}">${r.ok ? '✓' : '✕'}</span>`;
}

function renderPick(p) {
  const card = $('#pick-card');
  if (!p || (!p.running && !p.results)) { return; }
  card.hidden = false;
  $('#pick-stop').hidden = !p.running;
  const pr = $('#pick-progress');
  pr.hidden = !p.running;
  if (p.running) {
    const pct = p.total ? Math.round(100 * p.done / p.total) : 3;
    pr.querySelector('i').style.width = pct + '%';
    pr.querySelector('span').textContent = p.phase === 'dns' ? 'Узнаю настоящие адреса сайтов…' :
      p.phase === 'baseline' ? 'Проверяю сайты без обхода…' : `Проверяю: ${p.current} (${p.done} из ${p.total})`;
  }
  const T = p.targets || [];
  const total = T.filter((t) => t.id !== 'control').length;
  let h = '<tr><th class="name">Способ</th>' + T.map((t) => `<th class="vert" title="${esc(t.host)}">${esc(t.name)}</th>`).join('') + '<th>Открылось</th><th></th></tr>';
  if (p.baseline) {
    h += `<tr class="base"><td class="name">Без обхода</td>${T.map((t) => `<td>${cellHtml(p.baseline.cells[t.id])}</td>`).join('')}<td class="score">${p.baseline.ok} из ${total}</td><td></td></tr>`;
  }
  for (const r of p.results || []) {
    const best = r.id === p.best;
    const cur = S && S.strategy && S.strategy.id === r.id;
    const name = esc(r.name) + (best ? '<span class="badge">лучшая</span>' : '') + (cur ? '<span class="badge cur">включена</span>' : '');
    if (r.error) {
      h += `<tr><td class="name">${name}</td><td colspan="${T.length}" class="muted" style="text-align:left;white-space:normal">${esc(r.error)}</td><td></td><td></td></tr>`;
      continue;
    }
    const warn = r.control ? '' : ' title="ломает обычные сайты (ya.ru не открылся)"';
    h += `<tr class="${best ? 'best' : ''}"><td class="name">${name}</td>${T.map((t) => `<td>${cellHtml(r.cells[t.id])}</td>`).join('')}` +
      `<td class="score"${warn}>${r.ok} из ${total}${r.control ? '' : ' ⚠'}</td>` +
      `<td>${p.running || cur ? '' : `<button class="btn small" data-use="${esc(r.id)}">Включить</button>`}</td></tr>`;
  }
  $('#pick-table').innerHTML = h;
  const notes = [];
  const poisoned = Object.entries(p.dns || {}).filter(([, d]) => d.poisoned).map(([h]) => h);
  if (!p.running) {
    if (p.error) notes.push(`<div class="alert bad"><div><b>Подбор остановлен</b>${esc(p.error)}</div></div>`);
    else if (p.best) {
      const b = p.results.find((r) => r.id === p.best);
      notes.push(`<div class="alert info"><div><b>Лучшая: ${esc(b.name)} — открылось ${b.ok} из ${total} (без обхода — ${p.baseline.ok})</b>` +
        (p.gain ? (p.applied ? 'Она уже включена.' : 'Нажмите «Включить» в её строке.') :
          'Обход не открыл ничего сверх того, что и так работает, поэтому сам я его не включал. Если нужный сайт не открывается — добавьте его в «Свои сайты для проверки» и подберите заново.') +
        '</div></div>');
    } else if (p.results && p.results.length) {
      notes.push('<div class="alert warn"><div><b>Ни одна стратегия не помогла</b>Проверьте, не мешает ли другая программа обхода или антивирус, и попробуйте ещё раз. Если не поможет — у вашего провайдера блокировка, которую локально не обойти: нужен VPN.</div></div>');
    }
    if (p.unfixable && p.unfixable.length && p.best) {
      notes.push(`<div class="alert warn"><div><b>Не открывается ни с одной стратегией: ${p.unfixable.map(esc).join(', ')}</b>Скорее всего, это блокировка по IP-адресу или сайт сам закрыт для России. Такое локальный обход не лечит — поможет только VPN.</div></div>`);
    }
  }
  if (poisoned.length) notes.push(dnsNote(poisoned));
  $('#pick-note').innerHTML = notes.join('');
}

function dnsNote(hosts) {
  return `<div class="alert warn"><div><b>Провайдер подменяет DNS: ${hosts.slice(0, 6).map(esc).join(', ')}${hosts.length > 6 ? '…' : ''}</b>` +
    `Программа проверяла по настоящим адресам, а браузер получит поддельные. ${S && S.doh.on ? 'Защищённый DNS уже включён — перезапустите браузер.' : 'Включите «Защищённый DNS в браузерах» в настройках ниже.'}</div>` +
    (S && !S.doh.on ? '<button class="btn" data-do="doh">Включить</button>' : '') + '</div>';
}

async function pollPick() {
  clearTimeout(pickTimer);
  let p;
  try { p = await api('pick'); } catch { pickTimer = null; return; }
  renderPick(p);
  if (p.running) pickTimer = setTimeout(pollPick, 1000);
  else { pickTimer = null; await refresh(); renderPick(p); loadStrategies(); }
}

// ---------------------------------------------------------------- проверка сайтов

async function checkSites() {
  const card = $('#check-card');
  card.hidden = false;
  $('#check-list').innerHTML = '<span class="muted">Проверяю сайты (до 15 секунд)…</span>';
  $('#check-note').innerHTML = '';
  const r = await act($('#check'), () => api('check', {}));
  if (!r || r.error) { $('#check-list').innerHTML = ''; return; }
  $('#check-when').textContent = (r.enabled ? 'с обходом' : 'без обхода') + ', ' + new Date().toLocaleTimeString().slice(0, 5);
  $('#check-list').innerHTML = r.targets.map((t) => {
    const c = r.cells[t.id];
    const refused = c.ok && (c.status === 403 || c.status === 451) ? ' · но сайт отказал (возможно, сам закрыт для России)' : '';
    return `<div class="site">${cellHtml(c)}<div>${esc(t.name)}<br><small>${esc(c.ok ? `открывается, ${c.ms} мс` : c.text)}${refused}</small></div></div>`;
  }).join('');
  const poisoned = Object.entries(r.dns || {}).filter(([, d]) => d.poisoned).map(([h]) => h);
  $('#check-note').innerHTML = poisoned.length ? dnsNote(poisoned) : '';
}

// ---------------------------------------------------------------- списки

const LIST_HELP = {
  my: 'Ваши сайты, по одному на строку: обход будет работать и для них (поддомены учитываются сами).',
  auto: 'Сайты, где программа сама заметила блокировку и включила для них обход. Нужные навсегда перенесите в «Мой список».',
  exclude: 'Сайты, к которым обход не применяется никогда (если какой-то сайт с обходом стал работать хуже).',
  default: 'Встроенный список (YouTube, Discord, соцсети, торренты и др.). Обновляется вместе с программой, править — через «Мой список».',
};

async function loadLists() {
  lists = await api('lists');
  showList(listKey);
}

function showList(key) {
  listKey = key;
  document.querySelectorAll('.tab').forEach((b) => b.classList.toggle('on', b.dataset.list === key));
  const ta = $('#list-text');
  ta.value = lists[key] || '';
  ta.readOnly = key === 'default' || key === 'auto';
  $('#list-help').textContent = LIST_HELP[key];
  $('#list-save').hidden = key === 'default' || key === 'auto';
  $('#list-clear').hidden = key !== 'auto';
  $('#list-msg').textContent = '';
}

async function saveList() {
  const r = await act($('#list-save'), () => api('lists', { [listKey]: $('#list-text').value }));
  if (r && !r.error) { $('#list-msg').textContent = 'Сохранено: ' + (r.counts[listKey] ?? 0) + ' сайт(ов)'; loadLists(); }
}

// ---------------------------------------------------------------- стратегии

async function loadStrategies() {
  const r = await api('strategies');
  if (document.activeElement !== $('#own')) $('#own').value = r.own_text || '';
  $('#strat-list').innerHTML = r.items.map((s) => {
    const cur = s.id === r.current;
    return `<div class="strat"><div><b>${esc(s.name)}</b>${cur ? '<span class="badge cur">включена</span>' : ''}${s.own ? ' <span class="muted">(своя)</span>' : ''}` +
      `<code title="${esc(s.args)}">${esc(s.error ? 'ошибка: ' + s.error : s.args)}</code></div>` +
      (cur || s.error ? '' : `<button class="btn small" data-use="${esc(s.id)}">Включить</button>`) + '</div>';
  }).join('');
}

// ---------------------------------------------------------------- обновление программы

function showUpdate(u) {
  const box = $('#upd');
  if (!u || !u.available) { box.hidden = true; return; }
  box.hidden = false;
  $('#upd-ver').textContent = u.latest;
  $('#upd-news').textContent = (u.news || []).join(' · ');
}

async function applyUpdate() {
  const b = $('#upd-go');
  b.disabled = true;
  b.textContent = 'Обновляю…';
  const r = await api('update/apply', {}).catch(() => null);
  if (!r || r.error) { toast((r && r.error) || 'Не получилось обновить'); b.disabled = false; b.textContent = 'Обновить'; return; }
  toast('Версия ' + r.version + ' установлена, перезапускаю…', 15000);
  for (let i = 0; i < 60; i++) {   // ждём, пока новая версия поднимет сервер
    await new Promise((res) => setTimeout(res, 1000));
    try { const s = await api('status'); if (s.version === r.version) { location.reload(); return; } } catch { /* ещё перезапускается */ }
  }
  location.reload();
}

// ---------------------------------------------------------------- темы и вкладки

const URLQ = new URLSearchParams(location.search);
function applyTheme(t) {
  if (URLQ.get('theme')) return;          // предпросмотр в галерее дизайнов
  if (!t || document.documentElement.dataset.theme === t) return;
  document.documentElement.dataset.theme = t;
  try { localStorage.setItem('skvoz-theme', t); } catch { /* нет хранилища */ }
}

function showPage(name) {
  document.querySelectorAll('.page-tab').forEach((b) => b.classList.toggle('on', b.dataset.page === name));
  $('#page-bypass').hidden = name !== 'bypass';
  $('#page-vpn').hidden = name !== 'vpn';
  if (name === 'vpn') loadVpn();
}

// ---------------------------------------------------------------- VPN

let V = null;              // последний /api/vpn
let vpnCountry = '';
let vpnMethod = 'l2tp';
let vpnPinging = false;
let vpnTimer = null;

function pingCls(ms) { return ms == null ? 'none' : ms < 90 ? 'good' : ms < 200 ? 'mid' : 'slow'; }
function pingText(p) { return !p ? '—' : p.ms == null ? 'нет ответа' : p.ms + ' мс'; }
function mbit(bps) { return bps ? (bps / 1e6).toFixed(bps < 1e7 ? 1 : 0) : '—'; }
function flag(cc) { return `<span class="cc cc-${esc(cc.toLowerCase())}">${esc(cc)}</span>`; }

async function loadVpn(again) {
  clearTimeout(vpnTimer);
  try { V = await api('vpn'); } catch { return; }
  renderVpn();
  if (V.loading || (!V.items.length && !V.error)) { vpnTimer = setTimeout(() => loadVpn(true), 1500); return; }
  if (!again && V.items.length && Date.now() / 1000 - V.ping_time > 600 && !vpnPinging) pingVpn();
}

async function pingVpn() {
  vpnPinging = true;
  $('#vpn-ping').disabled = true;
  $('#vpn-ping').textContent = 'Меряю пинг…';
  renderVpn();
  try { const r = await api('vpn/ping', {}); if (V) { V.ping = r.ping; V.ping_time = Date.now() / 1000; } } catch { /* сервер закрыт */ }
  vpnPinging = false;
  $('#vpn-ping').disabled = false;
  $('#vpn-ping').textContent = 'Проверить пинг';
  renderVpn();
}

function vpnServers() {
  const P = (V && V.ping) || {};
  return (V ? V.items : []).map((s) => ({ ...s, p: P[s.id] })).sort((a, b) => {
    const x = a.p && a.p.ms != null ? a.p.ms : 1e6, y = b.p && b.p.ms != null ? b.p.ms : 1e6;
    return x - y || b.score - a.score;
  });
}

function renderVpn() {
  if (!V) return;
  const all = vpnServers();
  const byCc = {};
  for (const s of all) {
    const c = byCc[s.cc] || (byCc[s.cc] = { cc: s.cc, name: s.country, n: 0, best: null });
    c.n++;
    if (s.p && s.p.ms != null && (c.best == null || s.p.ms < c.best)) c.best = s.p.ms;
  }
  const cs = Object.values(byCc).sort((a, b) => (a.best ?? 1e6) - (b.best ?? 1e6) || b.n - a.n);
  $('#vpn-count').textContent = V.items.length ? `${cs.length} стран, ${all.length} серверов` + (V.time ? ' · список от ' + new Date(V.time * 1000).toLocaleTimeString().slice(0, 5) : '') : '';
  $('#vpn-countries').innerHTML = (V.items.length ? [`<button class="country${vpnCountry ? '' : ' on'}" data-cc=""><span class="cc cc-all">★</span><span><b>Все страны</b><small>${all.length} серверов</small></span></button>`] : [])
    .concat(cs.map((c) => `<button class="country${vpnCountry === c.cc ? ' on' : ''}" data-cc="${esc(c.cc)}">${flag(c.cc)}<span><b>${esc(c.name)}</b><small>${c.n} серв.${c.best != null ? ` · <i class="ping ${pingCls(c.best)}">${c.best} мс</i>` : ''}</small></span></button>`)).join('') ||
    `<span class="muted">${V.loading ? 'Загружаю список серверов VPN Gate…' : 'Список пуст.'}</span>`;
  let rows = all.filter((s) => !vpnCountry || s.cc === vpnCountry);
  const alive = $('#vpn-alive').checked && rows.some((s) => s.p);
  if (alive) rows = rows.filter((s) => !s.p || s.p.ms != null);
  $('#vpn-list-title').textContent = vpnCountry ? (byCc[vpnCountry] || {}).name || vpnCountry : 'Все серверы';
  const cur = S && S.vpn && S.vpn.conn;
  $('#vpn-table').innerHTML = '<tr><th class="name">Сервер</th><th>Пинг</th><th>Скорость, Мбит/с</th><th>Людей</th><th>OpenVPN</th><th></th></tr>' +
    rows.slice(0, 150).map((s) => {
      const on = cur && cur.id === s.id;
      return `<tr class="${on ? 'best' : ''}"><td class="name">${flag(s.cc)} <b>${esc(s.country)}</b> <span class="muted">${esc(s.ip)}</span>${on ? '<span class="badge">подключён</span>' : ''}<br><small class="muted">${esc(s.id)}${s.operator ? ' · ' + esc(s.operator.slice(0, 40)) : ''}</small></td>` +
        `<td><span class="ping ${s.p ? pingCls(s.p.ms) : (vpnPinging ? 'wait' : 'none')}">${vpnPinging && !s.p ? '…' : pingText(s.p)}</span></td>` +
        `<td>${mbit(s.speed)}</td><td>${s.sessions}</td><td class="muted">${esc(s.proto.toUpperCase())} ${s.port}</td>` +
        `<td class="acts">${on ? '<button class="btn small" data-vpn-off>Отключить</button>' : `<button class="btn small primary" data-vpn="${esc(s.id)}">Подключить</button>`}` +
        `<a class="btn small ghost" href="/api/vpn/ovpn?id=${encodeURIComponent(s.id)}" title="Файл для OpenVPN">.ovpn</a></td></tr>`;
    }).join('') + (rows.length ? '' : `<tr><td colspan="6" class="muted">${V.loading ? 'Загружаю…' : 'Нет серверов'}</td></tr>`);
  const a = [];
  if (V.error) a.push(['bad', 'Список серверов', esc(V.error) + (V.items.length ? ' Показан прошлый список.' : '')]);
  if (vpnMethod === 'openvpn' && !V.openvpn) a.push(['warn', 'OpenVPN не установлен', 'Поставьте OpenVPN Community с <a href="https://openvpn.net/community-downloads/" target="_blank" rel="noopener">openvpn.net</a> или подключайтесь через L2TP/IPsec — он встроен в Windows. Файл .ovpn подойдёт и для других программ.']);
  if (S && S.enabled && S.vpn && S.vpn.phase === 'on') a.push(['info', 'Обход и VPN включены вместе', 'Через VPN сайты открываются и без обхода; если что-то стало хуже — выключите обход на первой вкладке.']);
  $('#vpn-alerts').innerHTML = a.map(([cls, t, x]) => `<div class="alert ${cls}"><div><b>${esc(t)}</b>${x}</div></div>`).join('');
}

function renderVpnState(v) {
  if (!v) return;
  const on = v.phase === 'on', busyNow = v.phase === 'connecting';
  const c = v.conn;
  $('#vpn-dot').hidden = !on;
  $('#vpn-power').classList.toggle('on', on);
  $('#vpn-power').classList.toggle('busy', busyNow);
  $('#vpn-power').disabled = busyNow;
  $('#vpn-state').classList.toggle('on', on);
  $('#vpn-state').textContent = busyNow ? 'Подключаюсь…' : on ? 'VPN подключён' : 'VPN не подключён';
  $('#vpn-sub').innerHTML = c ? `${flag(c.cc)} ${esc(c.country)} · ${esc(c.ip)} · ${c.method === 'openvpn' ? 'OpenVPN' : 'L2TP/IPsec'}` :
    (v.msg ? `<span class="err-text">${esc(v.msg)}</span>` : 'Бесплатные серверы-добровольцы VPN Gate (Университет Цукубы, Япония).');
  $('#vpn-best').disabled = busyNow;
  if (renderVpnState.last !== v.phase) { renderVpnState.last = v.phase; if (!$('#page-vpn').hidden) renderVpn(); }
}

async function vpnConnect(id) {
  const r = await act(null, () => api('vpn/connect', { id, method: vpnMethod }));
  if (r && !r.error) toast('Подключаюсь… L2TP обычно занимает 5–20 секунд.');
}

function vpnBest() {
  const s = vpnServers().find((x) => x.p && x.p.ms != null && (vpnMethod !== 'openvpn' || x.proto === 'tcp') && (!vpnCountry || x.cc === vpnCountry));
  if (!s) { toast('Сначала нажмите «Проверить пинг»'); return; }
  vpnConnect(s.id);
}

// ---------------------------------------------------------------- события

document.addEventListener('click', async (e) => {
  const use = e.target.closest('[data-use]');
  if (use) {
    await act(use, () => api('strategy', { id: use.dataset.use }));
    loadStrategies();
    if (!$('#pick-card').hidden) pollPick();
    return;
  }
  const d = e.target.closest('[data-do]');
  if (d && d.dataset.do === 'install') act(d, () => api('zapret/install', {}));
  if (d && d.dataset.do === 'doh') act(d, () => api('doh', { on: true }));
  const tab = e.target.closest('.tab');
  if (tab) showList(tab.dataset.list);
  const pg = e.target.closest('.page-tab');
  if (pg) showPage(pg.dataset.page);
  const cc = e.target.closest('.country');
  if (cc) { vpnCountry = cc.dataset.cc; renderVpn(); }
  const vb = e.target.closest('[data-vpn]');
  if (vb) vpnConnect(vb.dataset.vpn);
  if (e.target.closest('[data-vpn-off]')) act(null, () => api('vpn/disconnect', {}));
  const sb = e.target.closest('.seg-b');
  if (sb) { vpnMethod = sb.dataset.method; document.querySelectorAll('.seg-b').forEach((b) => b.classList.toggle('on', b === sb)); renderVpn(); }
});

$('#power').onclick = () => act($('#power'), () => api('toggle', { on: !(S && S.enabled) }));
$('#pick').onclick = async () => {
  const r = await act($('#pick'), () => api('pick', { apply: true }));
  if (r && !r.error) { $('#pick-card').hidden = false; $('#pick-card').scrollIntoView({ behavior: 'smooth' }); pollPick(); }
};
$('#pick-stop').onclick = () => act($('#pick-stop'), () => api('pick', { stop: true }));
$('#check').onclick = checkSites;
$('#test-save').onclick = () => act($('#test-save'), () => api('settings', { test_sites: $('#test-sites').value })).then(() => toast('Сохранено. Они попадут в следующий подбор и проверку.'));
$('#list-save').onclick = saveList;
$('#list-clear').onclick = async () => { await act($('#list-clear'), () => api('lists', { clear_auto: true })); loadLists(); };
for (const id of ['all-sites', 'quic', 'autostart', 'nouac']) {
  $('#' + id).onchange = (e) => act(null, () => api('settings', { [id.replace('-', '_')]: e.target.checked }));
}
$('#doh').onclick = () => act($('#doh'), () => api('doh', { on: !S.doh.on })).then((r) => { if (r && !r.error) toast('Готово. Перезапустите браузер, чтобы он подхватил настройку.'); });
$('#zinstall').onclick = () => act($('#zinstall'), () => api('zapret/install', {}));
$('#own-save').onclick = async () => {
  const r = await act($('#own-save'), () => api('own', { text: $('#own').value }));
  $('#own-msg').textContent = r && !r.error ? 'Сохранено' : '';
  loadStrategies();
};
$('#log-box').ontoggle = async (e) => {
  if (!e.target.open) return;
  const r = await api('log');
  $('#log').textContent = 'winws.exe ' + (r.args || '(стратегия не выбрана)') + '\n\n' + (r.winws || '(журнал пуст)');
};
$('#upd-go').onclick = applyUpdate;
$('#theme').onchange = (e) => { document.documentElement.dataset.theme = e.target.value; try { localStorage.setItem('skvoz-theme', e.target.value); } catch { /* нет хранилища */ } act(null, () => api('settings', { theme: e.target.value })); };
$('#vpn-ping').onclick = pingVpn;
$('#vpn-refresh').onclick = async () => { await api('vpn/refresh', {}); toast('Обновляю список серверов…'); loadVpn(); };
$('#vpn-best').onclick = vpnBest;
$('#vpn-alive').onchange = renderVpn;
$('#vpn-power').onclick = () => { if (S && S.vpn && S.vpn.phase === 'on') act($('#vpn-power'), () => api('vpn/disconnect', {})); else vpnBest(); };
$('#quit').onclick = async () => {
  await api('quit', {}).catch(() => null);
  document.body.innerHTML = '<main><div class="card"><h2>Skvoz закрыт, обход выключен.</h2><p class="muted">Это окно можно закрыть.</p></div></main>';
  setTimeout(() => window.close(), 800);
};

refresh();
if (URLQ.get('page') === 'vpn') showPage('vpn');
loadLists();
loadStrategies();
api('pick').then(renderPick).catch(() => {});
setInterval(refresh, 4000);
