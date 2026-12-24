"""Skvoz - обход блокировок сайтов без VPN: локальный обход DPI на движке zapret (winws + WinDivert).
Это сервер программы: работает с правами администратора (нужны драйверу WinDivert), отдаёт интерфейс на
127.0.0.1 и управляет winws. Окно (Edge --app) открывает launcher.py от обычного пользователя.

Запуск: launch.vbs -> launcher.py -> (UAC или задача Планировщика) -> skvoz.py
Отладка: python\\python.exe skvoz.py --no-admin-check  и открыть http://127.0.0.1:47821/
"""
import ctypes
import json
import os
import re
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / 'cache'
DATA = ROOT / 'data'
WEB = ROOT / 'web'
CACHE.mkdir(exist_ok=True)
DATA.mkdir(exist_ok=True)


class LogFile:
    """Журнал с ограничением размера: дорос до limit байт - остаётся последняя часть (keep)."""
    encoding = 'utf-8'

    def __init__(self, path, limit=1_000_000, keep=300_000):
        self.limit, self.keep = limit, keep
        self.f = open(path, 'a+b', buffering=0)
        self.size = self.f.seek(0, os.SEEK_END)
        self.lock = threading.Lock()

    def write(self, s):
        data = s.replace('\n', '\r\n').encode('utf-8', 'replace')
        try:
            with self.lock:
                if self.size + len(data) > self.limit:
                    self.f.seek(max(self.size - self.keep, 0))
                    tail = self.f.read()
                    tail = tail[tail.find(b'\n') + 1:]   # с начала строки
                    self.f.truncate(0)
                    self.f.write(tail)
                    self.size = len(tail)
                self.f.write(data)
                self.size += len(data)
        except OSError:   # диск полон: из-за журнала программа падать не должна
            pass
        return len(s)

    def flush(self):
        pass

    def isatty(self):
        return False


if sys.stdout is None:   # pythonw: без консоли - пишем журнал в файл
    sys.stdout = sys.stderr = LogFile(CACHE / 'skvoz.log')

import engine      # noqa: E402
import idn         # noqa: E402
import probe       # noqa: E402
import strategies  # noqa: E402
import updater     # noqa: E402
import vpn         # noqa: E402
import winsys      # noqa: E402
import xray        # noqa: E402

PORT = 47821
for _a in sys.argv:   # --port=N - только для отладки второго экземпляра
    if _a.startswith('--port='):
        PORT = int(_a[7:])
VERSION = updater.current()
DEFAULTS = {'enabled': False, 'strategy': None, 'all_sites': False, 'quic': True, 'autostart': False,
            'nouac': False, 'test_sites': [], 'theme': 'mint'}


def log(*a):
    print(time.strftime('%d.%m %H:%M:%S'), *a, flush=True)


def load_settings():
    try:
        s = json.loads((DATA / 'settings.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        s = {}
    s = {**DEFAULTS, **{k: v for k, v in s.items() if k in DEFAULTS or k == 'last_pick'}}
    sites = s['test_sites'] if isinstance(s['test_sites'], list) else []
    s['test_sites'] = [d for d in map(idn.to_ascii, sites) if d]   # до 1.2 хранились и кириллицей
    return s


SETTINGS = load_settings()
STATE = {'last_seen': time.time(), 'error': None, 'busy': None}
LOCK = threading.RLock()


def save_settings():
    tmp = DATA / 'settings.json.tmp'
    tmp.write_text(json.dumps(SETTINGS, ensure_ascii=False, indent=1), encoding='utf-8')
    os.replace(tmp, DATA / 'settings.json')


# ---------------------------------------------------------------- включение / выключение

def current_strategy():
    return strategies.find(str(DATA), SETTINGS.get('strategy')) if SETTINGS.get('strategy') else None


PICKING = 'Идёт подбор стратегии - дождитесь его конца или остановите его.'


def apply_state(force=False):
    """Приводит winws к настройкам: включено + есть стратегия -> запустить, иначе остановить. -> ошибка или None
    Во время подбора winws принадлежит подборщику: настройки применит он сам в конце (force=True)."""
    with LOCK:
        if not force and PICKER.st.get('running'):
            return None
        if not SETTINGS['enabled']:
            engine.stop()
            STATE['error'] = None
            return None
        s = current_strategy()
        if not s:
            engine.stop()
            STATE['error'] = 'Стратегия не выбрана - нажмите «Подобрать лучшую».'
            return STATE['error']
        err = engine.start(engine.build_args(s, SETTINGS))
        STATE['error'] = err
        if err:
            log('start failed:', err)
        return err


def set_enabled(on):
    with LOCK:
        if PICKER.st.get('running'):
            return PICKING
        if on and not SETTINGS.get('strategy'):
            return 'Сначала подберите стратегию: кнопка «Подобрать лучшую».'
        SETTINGS['enabled'] = bool(on)
        save_settings()
        err = apply_state()
        if err and on:
            SETTINGS['enabled'] = False
            save_settings()
        return err


# ---------------------------------------------------------------- подбор стратегии

class Picker:
    """Перебирает стратегии: для каждой запускает winws и проверяет сайты. Лучшая - больше всего открытых сайтов,
    при равенстве - быстрее. Контрольный сайт (ya.ru) обязан открываться: стратегия не должна ломать обычные."""

    def __init__(self):
        self.st = {'running': False}
        self.cancel = False

    def status(self):
        return self.st

    def start(self, ids=None, apply=True):
        with LOCK:
            if self.st.get('running') or STATE['busy']:
                return 'Уже идёт проверка'
            if vpn.tunnel():
                return 'Подбор проверяет сайты напрямую, а сейчас весь трафик идёт через VPN Gate. Отключите VPN и повторите.'
            st = engine.installed()
            if st['missing']:
                return (f'Сначала нажмите «{st["button"]}» в блоке «Движок».' if not st['broken'] else
                        'Не хватает файлов zapret: ' + ', '.join(st['missing']) + engine.av_hint(st))
            self.cancel = False
            self.st = {'running': True, 'phase': 'dns', 'done': 0, 'total': 0, 'results': [], 'baseline': None,
                       'started': time.time(), 'apply': apply}
        threading.Thread(target=self._run, args=(ids,), daemon=True, name='picker').start()
        return None

    def stop(self):
        self.cancel = True

    def _targets(self):
        return probe.TARGETS + probe.targets_for(SETTINGS.get('test_sites')) + [probe.CONTROL]

    @staticmethod
    def _score(cells):
        ok = sum(1 for tid, r in cells.items() if r['ok'] and tid != 'control')
        ms = sum(r['ms'] for r in cells.values() if r['ok'])
        return ok, ms

    def _run(self, ids):
        st = self.st
        was_on = SETTINGS['enabled']
        try:
            targets = self._targets()
            st['targets'] = public_targets(targets)
            hosts = [probe.host_of(t) for t in targets]
            extra = sorted({h for h in hosts if h} - {probe.host_of(probe.CONTROL)})
            dns = probe.resolve_all(hosts)
            items = [s for s in strategies.load(str(DATA)) if not s.get('error') and (not ids or s['id'] in ids)]
            st['total'] = len(items) + 1
            st['phase'] = 'baseline'
            engine.stop()
            time.sleep(0.5)
            base = probe.check_all(targets, dns)
            st['baseline'] = {'cells': base, 'ok': self._score(base)[0]}
            st['dns'] = public_dns(dns)
            st['done'] = 1
            no_ts = winsys.tcp_timestamps() is False
            for s in items:
                if self.cancel:
                    break
                st['phase'] = 'strategy'
                st['current'] = s['name']
                row = {'id': s['id'], 'name': s['name'], 'own': s.get('own', False)}
                if no_ts and re.search(r'--dpi-desync-fooling=\S*\bts\b', s['args']):
                    # без меток времени TCP фейк с fooling=ts доходит до сайта и ломает соединение
                    row['error'] = 'пропущена: нужны метки времени TCP, а в Windows они выключены'
                    st['results'].append(row)
                    st['done'] += 1
                    continue
                err = engine.start(engine.build_args(s, SETTINGS, extra))
                if err:
                    row['error'] = err
                    st['results'].append(row)
                    st['done'] += 1
                    if 'winws остановился' not in err:   # драйвер/права/антивирус - дальше нет смысла
                        st['error'] = err
                        break
                    continue
                time.sleep(1.0)
                cells = probe.check_all(targets, dns)
                ok, ms = self._score(cells)
                row.update(cells=cells, ok=ok, ms=ms, control=cells.get('control', {}).get('ok', False))
                st['results'].append(row)
                st['done'] += 1
            engine.stop()
            good = [r for r in st['results'] if 'cells' in r and r['control']]
            best = max(good, key=lambda r: (r['ok'], -r['ms'])) if good else None
            st['best'] = best['id'] if best and best['ok'] > 0 else None
            st['unfixable'] = [t['name'] for t in targets if t['id'] != 'control' and
                               not base.get(t['id'], {}).get('ok') and
                               not any(r.get('cells', {}).get(t['id'], {}).get('ok') for r in st['results'])]
            # включаем сами, только если обход реально открыл больше сайтов, чем без него
            st['gain'] = bool(best) and best['ok'] > st['baseline']['ok']
            if st['best'] and st.get('apply') and not self.cancel and (st['gain'] or not SETTINGS.get('strategy')):
                SETTINGS['strategy'] = st['best']
                if st['gain']:
                    SETTINGS['enabled'] = True
                    was_on = True
                st['applied'] = SETTINGS['enabled']
            if not self.cancel and not st.get('error'):   # прерванный подбор не затирает итог прошлого
                SETTINGS['last_pick'] = {'time': time.time(), 'best': st['best'], 'base_ok': st['baseline']['ok'],
                                         'best_ok': best['ok'] if best else 0, 'total': len(targets) - 1}
            save_settings()
        except Exception as e:
            log('picker error:', repr(e))
            st['error'] = f'Ошибка подбора: {e}'
        finally:
            SETTINGS['enabled'] = was_on
            apply_state(force=True)
            st['running'] = False
            st['phase'] = 'done'
            st['finished'] = time.time()


PICKER = Picker()


def public_targets(targets):
    return [{'id': t['id'], 'name': t['name'], 'host': idn.to_unicode(probe.host_of(t))} for t in targets]


def public_dns(dns):
    return {idn.to_unicode(h): {'poisoned': d['poisoned'], 'doh': d['doh'] is not None} for h, d in dns.items()}


def check_now():
    """Проверка сайтов так, как они открываются сейчас: через VPN, если он включён, иначе напрямую
    (с обходом или без). Через Xray - по его SOCKS-порту: имя узнаёт сервер, а .ru идут мимо, как в браузере."""
    targets = probe.TARGETS + probe.targets_for(SETTINGS.get('test_sites')) + [probe.CONTROL]
    via = vpn.route()
    if via:
        dns = {}
        connect = (lambda host: xray.socks_connect(via['socks'], host)) if via['method'] == 'xray' else None
        cells = probe.check_all(targets, connect=connect, vpn=True)
        if (vpn.route() or {}).get('gen') != via['gen']:
            return {'error': 'Во время проверки VPN отключился или сменил сервер. Проверьте ещё раз.'}
    else:
        dns = probe.resolve_all([probe.host_of(t) for t in targets])
        cells = probe.check_all(targets, dns)
    return {'targets': public_targets(targets), 'cells': cells, 'enabled': SETTINGS['enabled'] and engine.running(),
            'vpn': {'country': via['country']} if via else None, 'dns': public_dns(dns)}


# ---------------------------------------------------------------- списки сайтов

LISTS = {'my': engine.LIST_MY, 'exclude': engine.LIST_MY_EXCLUDE, 'auto': engine.LIST_AUTO,
         'default': engine.LIST_DEFAULT}


def read_list(key):
    try:
        text = Path(engine.abs_list(LISTS[key])).read_text(encoding='utf-8-sig', errors='replace')
        return idn.to_unicode(text)   # в файле punycode, в окне - кириллица
    except OSError:
        return ''


def clean_domains(text):
    """Текст из окна -> список доменов без адресов и повторов; кириллица - в punycode."""
    out = []
    for line in str(text or '').replace(',', '\n').split():
        d = line.strip().lower()
        for p in ('https://', 'http://'):
            if d.startswith(p):
                d = d[len(p):]
        d = d.split('/')[0].split(':')[0].strip('.')
        if d.startswith('www.'):
            d = d[4:]
        d = idn.to_ascii(d)
        if '.' in d and d not in out:
            out.append(d)
    return out[:5000]


def write_list(key, text):
    if key not in ('my', 'exclude', 'auto'):
        raise ValueError('этот список менять нельзя')
    doms = clean_domains(text)
    p = Path(engine.abs_list(LISTS[key]))
    p.write_text('\n'.join(doms) + ('\n' if doms else ''), encoding='utf-8')
    return doms


# ---------------------------------------------------------------- состояние

def status():
    z = engine.installed()
    died = engine.died()
    if died and SETTINGS['enabled']:
        STATE['error'] = died
    s = current_strategy()
    return {
        'version': VERSION, 'admin': winsys.is_admin(), 'root': str(ROOT),
        'enabled': SETTINGS['enabled'], 'running': engine.running(),
        'strategy': {'id': s['id'], 'name': s['name']} if s else None,
        'error': STATE['error'], 'busy': STATE['busy'],
        'zapret': z, 'conflicts': engine.conflicts() if not engine.running() else [],
        # Защитник Windows - только когда файлы zapret пропали: тогда окно предлагает добавить папку в исключения
        'defender': winsys.defender_cached(engine.ZDIR) if z['broken'] else None,
        'settings': {**{k: SETTINGS.get(k) for k in ('all_sites', 'quic', 'autostart', 'nouac', 'theme')},
                     'test_sites': [idn.to_unicode(d) for d in SETTINGS['test_sites']]},
        'last_pick': SETTINGS.get('last_pick'),
        'picking': PICKER.st.get('running', False),
        'doh': winsys.doh_status(),
        'update': updater.status('ru'),
        'vpn': vpn.status(),
    }


def set_settings(body):
    changed_engine = False
    for k in ('all_sites', 'quic'):
        if k in body:
            SETTINGS[k] = bool(body[k])
            changed_engine = True
    if isinstance(body.get('theme'), str) and re.fullmatch(r'[a-z]{2,12}', body['theme']):
        SETTINGS['theme'] = body['theme']
    if 'test_sites' in body:
        SETTINGS['test_sites'] = clean_domains(' '.join(body['test_sites']) if isinstance(body['test_sites'], list)
                                               else body['test_sites'])[:20]
    err = None
    if 'autostart' in body or 'nouac' in body:
        auto = bool(body.get('autostart', SETTINGS['autostart']))
        nouac = bool(body.get('nouac', SETTINGS['nouac']))
        err = winsys.task_set(auto) if (auto or nouac) else winsys.task_delete()
        if not err:
            SETTINGS['autostart'], SETTINGS['nouac'] = auto, nouac
    save_settings()
    if changed_engine and SETTINGS['enabled']:
        err = apply_state() or err
    return err


def busy(name, fn, *a):
    """Долгое действие в фоне (установка zapret): статус - в STATE['busy']/['error']."""
    if STATE['busy']:
        return 'Подождите, идёт: ' + STATE['busy']

    def run():
        try:
            fn(*a)
        except Exception as e:
            STATE['error'] = str(e)[:500]
            log(name, 'error:', e)
        finally:
            STATE['busy'] = None
    STATE['busy'] = name
    threading.Thread(target=run, daemon=True).start()
    return None


def do_defender():
    """Папку zapret - в исключения Защитника Windows, затем переустановка zapret."""
    err = winsys.defender_exclude(engine.ZDIR)
    if err:
        raise ValueError(err)
    log('defender exclusion added:', engine.ZDIR)
    do_install()


def do_install():
    tag = engine.install_zapret()
    STATE['error'] = None
    log('zapret', tag)
    apply_state()


# ---------------------------------------------------------------- HTTP

TYPES = {'.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.css': 'text/css',
         '.svg': 'image/svg+xml', '.ico': 'image/x-icon', '.png': 'image/png'}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype='application/json; charset=utf-8'):
        if not isinstance(body, (bytes, bytearray)):
            body = json.dumps(body, ensure_ascii=False).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        self.wfile.write(body)

    def _host_ok(self):
        # защита от DNS rebinding: только наш адрес
        return (self.headers.get('Host') or '') in (f'127.0.0.1:{PORT}', f'localhost:{PORT}')

    def do_GET(self):
        if not self._host_ok():
            return self._send(403, {'error': 'forbidden'})
        path, _, query = self.path.partition('?')
        if path.startswith('/api/'):
            STATE['last_seen'] = time.time()
            return self._api_get(path, query)
        if path == '/':
            path = '/index.html'
        f = (WEB / path.lstrip('/')).resolve()
        if WEB not in f.parents or not f.is_file():
            return self._send(404, b'not found', 'text/plain')
        self._send(200, f.read_bytes(), TYPES.get(f.suffix, 'application/octet-stream'))

    def _api_get(self, path, query=''):
        if path == '/api/status':
            return self._send(200, status())
        if path == '/api/pick':
            return self._send(200, PICKER.status())
        if path == '/api/strategies':
            cur = SETTINGS.get('strategy')
            try:
                own = Path(strategies.user_file(str(DATA))).read_text(encoding='utf-8-sig')
            except OSError:
                own = ''
            return self._send(200, {'items': strategies.load(str(DATA)), 'current': cur, 'own_text': own})
        if path == '/api/lists':
            return self._send(200, {k: read_list(k) for k in LISTS})
        if path == '/api/vpn':
            return self._send(200, {**vpn.public_list(), 'status': vpn.status()})
        if path in ('/api/vpn/share', '/api/vpn/qr'):
            sh = vpn.share(parse_qs(query).get('id', [''])[0])
            if not sh:
                return self._send(404, {'error': 'для этого сервера нет ссылки'})
            if path == '/api/vpn/qr':
                return self._send(200, vpn.qr.svg(sh['link']).encode('utf-8'), 'image/svg+xml')
            return self._send(200, sh)
        if path == '/api/vpn/subs':
            return self._send(200, {'text': vpn.subs_text()})
        if path == '/api/vpn/phone':
            return self._send(200, {'items': vpn.phone_subs()})
        if path == '/api/vpn/phoneqr':
            q = parse_qs(query)
            svg = vpn.phone_sub_qr(q.get('id', [''])[0], q.get('mirror', [''])[0] == '1')
            if not svg:
                return self._send(404, {'error': 'нет такой подписки'})
            return self._send(200, svg.encode('utf-8'), 'image/svg+xml')
        if path == '/api/vpn/ovpn':
            s = vpn.find(parse_qs(query).get('id', [''])[0])
            if not s or not s.get('ovpn'):
                return self._send(404, {'error': 'нет такого сервера'})
            body = vpn.safe_config(s['ovpn']).encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'application/x-openvpn-profile')
            self.send_header('Content-Disposition', f'attachment; filename="vpngate-{s["cc"].lower()}-{s["id"]}.ovpn"')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            return self.wfile.write(body)
        if path == '/api/log':
            return self._send(200, {'winws': engine.read_log(6000),
                                    'args': ' '.join(engine.build_args(current_strategy(), SETTINGS))
                                    if current_strategy() else ''})
        self._send(404, {'error': 'unknown'})

    def do_POST(self):
        # Свой заголовок: обычная веб-страница не может прислать его без разрешения CORS (защита от CSRF).
        if not self._host_ok() or self.headers.get('X-Skvoz') != '1':
            return self._send(403, {'error': 'forbidden'})
        try:
            n = min(int(self.headers.get('Content-Length') or 0), 1_000_000)
            body = json.loads(self.rfile.read(n) or b'{}')
        except (ValueError, OSError):
            return self._send(400, {'error': 'bad json'})
        STATE['last_seen'] = time.time()
        path = self.path.split('?', 1)[0]
        try:
            res = self._api_post(path, body if isinstance(body, dict) else {})
        except Exception as e:
            log('api error', path, repr(e))
            res = {'error': str(e)[:300]}
        self._send(200, res)

    def _api_post(self, path, b):
        if path == '/api/ping':
            return {'ok': True}
        if path == '/api/toggle':
            return {'error': set_enabled(b.get('on'))}
        if path == '/api/strategy':
            if PICKER.st.get('running'):
                return {'error': PICKING}
            s = strategies.find(str(DATA), b.get('id'))
            if not s:
                return {'error': 'нет такой стратегии'}
            SETTINGS['strategy'] = s['id']
            SETTINGS['enabled'] = True
            save_settings()
            return {'error': apply_state()}
        if path == '/api/pick':
            if b.get('stop'):
                PICKER.stop()
                return {'error': None}
            ids = b.get('ids') if isinstance(b.get('ids'), list) else None
            return {'error': PICKER.start(ids, bool(b.get('apply', True)))}
        if path == '/api/check':
            if PICKER.st.get('running'):
                return {'error': 'Идёт подбор стратегии'}
            return check_now()
        if path == '/api/lists':
            out = {}
            for k in ('my', 'exclude'):
                if k in b:
                    out[k] = len(write_list(k, b[k]))
            if b.get('clear_auto'):
                write_list('auto', '')
            if SETTINGS['enabled'] and engine.running():
                apply_state()   # новые списки подхватываются перезапуском winws
            return {'error': None, 'counts': out}
        if path == '/api/own':
            text = str(b.get('text') or '')
            lines = [x for x in text.splitlines() if x.strip()]
            bad = []
            for line in lines:
                if line.strip().startswith('#'):
                    continue
                if '|' not in line:
                    bad.append(f'нет «|»: {line[:50]}')
                    continue
                _, err = strategies.check_args(line.split('|', 1)[1])
                if err:
                    bad.append(f'{line.split("|")[0].strip()[:30]}: {err}')
            Path(strategies.user_file(str(DATA))).write_text('\n'.join(lines) + '\n', encoding='utf-8')
            return {'error': '; '.join(bad) if bad else None}
        if path == '/api/settings':
            return {'error': set_settings(b)}
        if path == '/api/doh':
            on = bool(b.get('on'))
            err = winsys.doh_set(on)
            if not err and winsys.doh_status()['on'] != on:   # без прав удаление молча не проходит
                err = 'не получилось изменить политики браузеров (нужны права администратора)'
            return {'error': err}
        if path == '/api/zapret/install':
            if PICKER.st.get('running'):
                return {'error': PICKING}
            return {'error': busy('установка zapret', do_install)}
        if path == '/api/zapret/defender':
            if PICKER.st.get('running'):
                return {'error': PICKING}
            return {'error': busy('добавление в исключения Защитника и переустановка zapret', do_defender)}
        if path == '/api/update/check':
            updater.check()
            return updater.status('ru')
        if path == '/api/update/apply':
            ver, err = updater.apply()
            if err:
                return {'error': err}
            threading.Thread(target=restart_program, daemon=True).start()
            return {'error': None, 'version': ver}
        if path == '/api/vpn/refresh':
            vpn.load(force=True)
            return {'error': None}
        if path == '/api/vpn/ping':
            ids = [str(x) for x in b['ids']][:500] if isinstance(b.get('ids'), list) else None
            return {'error': vpn.test(str(b.get('cc') or '')[:2].upper(), ids)}
        if path == '/api/vpn/connect':
            if PICKER.st.get('running') and (vpn.find(str(b.get('id') or '')) or {}).get('kind') == 'gate':
                return {'error': PICKING}   # VPN Gate забрал бы трафик подбора себе
            return {'error': vpn.connect(str(b.get('id') or ''), 'openvpn' if b.get('method') == 'openvpn' else 'l2tp')}
        if path == '/api/vpn/best':
            return {'error': vpn.connect_best(str(b.get('cc') or '')[:2].upper())}
        if path == '/api/vpn/speed':
            return {'error': vpn.speedtest(), 'speed': vpn.STATE['speed']}
        if path == '/api/vpn/sources':
            return {'error': vpn.set_source(str(b.get('id') or ''), bool(b.get('on')))}
        if path == '/api/vpn/subs':
            return {'error': vpn.save_subs(b.get('text'))}
        if path == '/api/vpn/disconnect':
            return {'error': vpn.disconnect()}
        if path == '/api/quit':
            threading.Thread(target=quit_program, args=(bool(b.get('keep')),), daemon=True).start()
            return {'error': None}
        return {'error': 'unknown'}


# ---------------------------------------------------------------- запуск

class Server(ThreadingHTTPServer):
    # На Windows SO_REUSEADDR разрешает второму серверу занять тот же порт: два экземпляра программы
    # тогда по очереди убивали winws друг друга. Запрещаем.
    allow_reuse_address = False


_mutex = None


def single_instance(wait=0):
    """Только один сервер на пользователя (именованный mutex). wait - сколько секунд ждать прежний."""
    global _mutex
    k32 = ctypes.WinDLL('kernel32', use_last_error=True)
    k32.CreateMutexW.restype = ctypes.c_void_p
    k32.CreateMutexW.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p)
    k32.CloseHandle.argtypes = (ctypes.c_void_p,)
    deadline = time.time() + wait
    while True:
        h = k32.CreateMutexW(None, False, 'Local\\SkvozServer')
        if h and ctypes.get_last_error() != 183:   # ERROR_ALREADY_EXISTS
            _mutex = h
            return True
        if h:
            k32.CloseHandle(h)
        if time.time() >= deadline:
            return False
        time.sleep(0.5)


def running_port():
    try:
        port = int((CACHE / 'ready.txt').read_text(encoding='utf-8').strip())
        with socket.create_connection(('127.0.0.1', port), timeout=3) as s:
            s.sendall(f'GET /api/status HTTP/1.0\r\nHost: 127.0.0.1:{port}\r\n\r\n'.encode())
            if b'"version"' in s.recv(4096):
                return port
    except (OSError, ValueError):
        pass
    return None


def quit_program(keep=False):
    time.sleep(0.5)
    if not keep:
        engine.stop()
        vpn.disconnect()
    try:
        (CACHE / 'ready.txt').unlink()
    except OSError:
        pass
    log('quit')
    os._exit(0)


def restart_program():
    time.sleep(1.0)
    try:
        vpn.save_resume()   # новая версия подключит VPN снова
    except Exception as e:   # noqa: BLE001 - обновлению это не помеха
        log('vpn resume not saved:', repr(e))
    engine.stop()
    if updater.spawn_relaunch():
        os._exit(0)
    log('restart: could not start the new process')


def message(text):
    ctypes.windll.user32.MessageBoxW(None, text, 'Skvoz', 0x10)


def main():
    if '--restart' in sys.argv:   # после обновления: ждём, пока прежний процесс отпустит порт
        for _ in range(60):
            if not running_port():
                break
            time.sleep(0.5)
    if running_port():
        return
    if not winsys.is_admin() and '--no-admin-check' not in sys.argv:
        message('Skvoz нужен запуск с правами администратора (драйвер WinDivert).\n'
                'Запускайте программу ярлыком «Skvoz» на рабочем столе.')
        return
    if not single_instance(30 if '--restart' in sys.argv else 0):
        # Уже работает другой экземпляр (возможно, из другой папки: mutex общий, ready.txt у каждой копии свой).
        # Лаунчер найдёт его перебором портов.
        log(f'another Skvoz server is already running, exit (args={sys.argv[1:]})')
        return
    if winsys.is_admin() and (SETTINGS.get('autostart') or SETTINGS.get('nouac')) and winsys.task_root() \
            and not winsys.task_is_ours():
        log('scheduler task points to another copy, re-created:', winsys.task_set(bool(SETTINGS.get('autostart'))))
    vpn_was_on = vpn.recover()   # ядро Xray и системный прокси от прошлого запуска (если программа упала)
    global PORT
    server = None
    # Порт может быть занят другой программой: тогда берём соседний, затем любой свободный.
    # Окно узнаёт порт из cache/ready.txt.
    for p in [PORT + i for i in range(20)] + [0]:
        try:
            server = Server(('127.0.0.1', p), Handler)
            break
        except OSError as e:
            err = e
    if server is None:
        message(f'Не удалось открыть локальный порт для окна программы: {err}')
        return
    PORT = server.server_address[1]
    server.daemon_threads = True
    (CACHE / 'ready.txt').write_text(str(PORT), encoding='utf-8')
    threading.Thread(target=server.serve_forever, daemon=True).start()
    log(f'start {VERSION}, admin={winsys.is_admin()}, args={sys.argv[1:]}')
    engine.ensure_lists()
    engine.kill_ours()   # winws от прошлого запуска (например, до обновления)
    if SETTINGS['enabled']:
        apply_state()
    updater.start_background()
    vpn.resume(updater.restart_flag_fresh(), vpn_was_on)
    vpn.watch_start()
    # Окно закрыто и обход выключен -> выходим. Обход включён -> работаем в фоне (окно откроет ярлык).
    while True:
        time.sleep(5)
        idle = time.time() - STATE['last_seen']
        if (not SETTINGS['enabled'] and not PICKER.st.get('running') and not STATE['busy'] and idle > 90
                and vpn.STATE['phase'] == 'off' and not vpn.STATE['unseen']):   # сторож отключил VPN - расскажем окну
            break
        if SETTINGS['enabled'] and not PICKER.st.get('running') and engine.died():
            err = engine.died()
            log('winws died:', err, '- restarting')
            if apply_state():
                time.sleep(55)   # не перезапускать в цикле, если не стартует
    engine.stop()
    server.shutdown()
    try:
        (CACHE / 'ready.txt').unlink()
    except OSError:
        pass
    log('exit (window closed, bypass off)')


if __name__ == '__main__':
    main()
