"""VPN: сборный список бесплатных серверов по странам из нескольких источников, проверка и подключение.

Источники (каждый можно выключить):
- списки VLESS/VMess/Trojan/Shadowsocks на GitHub (igareck/vpn-configs-for-russia - отобраны для РФ и
  обновляются каждый час; kort0881 - большой сборник без отбора, выключен по умолчанию);
- свои подписки и ссылки (data/vpn-subs.txt);
- VPN Gate (Университет Цукубы): L2TP/IPsec встроенным клиентом Windows или OpenVPN.

VLESS и прочие - через ядро Xray (xray.py): локальный прокси 127.0.0.1 и системный прокси Windows.
Проверка в два этапа: TCP-соединение со всеми (быстро отсеивает мёртвые), затем настоящий запрос
через лучшие по TCP - так узнаём реальную задержку и страну выхода.
"""
import base64
import csv
import ctypes
import hashlib
import http.client
import io
import json
import re
import socket
import struct
import subprocess
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import qr
import xray

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / 'cache'
DATA = ROOT / 'data'
VDIR = CACHE / 'vpn'
LIST_FILE = CACHE / 'vpn-list.json'
RES_FILE = CACHE / 'vpn-results.json'
PREFS_FILE = DATA / 'vpn.json'
SUBS_FILE = DATA / 'vpn-subs.txt'
MAX_AGE = 2 * 3600
RES_AGE = 6 * 3600
CONN = 'Skvoz VPN'
NOWIN = 0x08000000   # CREATE_NO_WINDOW
PER_SOURCE = 2500

IG = 'igareck/vpn-configs-for-russia'
SOURCES = [
    {'id': 'ig-vless', 'name': 'VLESS для России', 'repo': IG, 'files': ['BLACK_VLESS_RUS.txt'], 'on': True,
     'note': 'отобраны для РФ, обновляются каждый час'},
    {'id': 'ig-mix', 'name': 'VMess, Trojan, Shadowsocks для России', 'repo': IG, 'files': ['BLACK_SS+All_RUS.txt'],
     'on': True, 'note': 'отобраны для РФ, обновляются каждый час'},
    {'id': 'ig-white', 'name': 'Для мобильного интернета с белыми списками', 'repo': IG,
     'files': ['Vless-Reality-White-Lists-Rus-Mobile.txt'], 'on': True,
     'note': 'когда оператор пускает только на разрешённые сайты'},
    {'id': 'kort', 'name': 'Большой сборник (≈7000, без отбора)', 'repo': 'kort0881/vpn-vless-configs-russia',
     'files': ['output/vless.txt'], 'on': False, 'note': 'много нерабочих, проверка дольше'},
    {'id': 'gate', 'name': 'VPN Gate (L2TP/IPsec, OpenVPN)', 'repo': '', 'files': [], 'on': True,
     'note': 'серверы-добровольцы, Университет Цукубы; L2TP в РФ часто режут'},
    {'id': 'own', 'name': 'Свои подписки и ссылки', 'repo': '', 'files': [], 'on': True,
     'note': 'data\\vpn-subs.txt'},
]
GATE_URLS = ['http://www.vpngate.net/api/iphone/', 'https://www.vpngate.net/api/iphone/']

COUNTRIES = {
    'JP': 'Япония', 'KR': 'Южная Корея', 'US': 'США', 'TH': 'Таиланд', 'RU': 'Россия', 'DE': 'Германия',
    'RO': 'Румыния', 'CO': 'Колумбия', 'VN': 'Вьетнам', 'CN': 'Китай', 'TW': 'Тайвань', 'HK': 'Гонконг',
    'GB': 'Великобритания', 'UK': 'Великобритания', 'FR': 'Франция', 'NL': 'Нидерланды', 'CA': 'Канада',
    'IN': 'Индия', 'ID': 'Индонезия', 'PH': 'Филиппины', 'SG': 'Сингапур', 'MY': 'Малайзия', 'AU': 'Австралия',
    'BR': 'Бразилия', 'AR': 'Аргентина', 'MX': 'Мексика', 'CL': 'Чили', 'PE': 'Перу', 'VE': 'Венесуэла',
    'UA': 'Украина', 'BY': 'Беларусь', 'KZ': 'Казахстан', 'PL': 'Польша', 'CZ': 'Чехия', 'SK': 'Словакия',
    'HU': 'Венгрия', 'BG': 'Болгария', 'RS': 'Сербия', 'HR': 'Хорватия', 'SI': 'Словения', 'GR': 'Греция',
    'TR': 'Турция', 'IT': 'Италия', 'ES': 'Испания', 'PT': 'Португалия', 'SE': 'Швеция', 'NO': 'Норвегия',
    'FI': 'Финляндия', 'DK': 'Дания', 'IE': 'Ирландия', 'BE': 'Бельгия', 'AT': 'Австрия', 'CH': 'Швейцария',
    'LV': 'Латвия', 'LT': 'Литва', 'EE': 'Эстония', 'MD': 'Молдова', 'GE': 'Грузия', 'AM': 'Армения',
    'AZ': 'Азербайджан', 'IL': 'Израиль', 'AE': 'ОАЭ', 'SA': 'Саудовская Аравия', 'IR': 'Иран', 'EG': 'Египет',
    'ZA': 'ЮАР', 'NG': 'Нигерия', 'KE': 'Кения', 'PK': 'Пакистан', 'BD': 'Бангладеш', 'NZ': 'Новая Зеландия',
    'LK': 'Шри-Ланка', 'KH': 'Камбоджа', 'MN': 'Монголия', 'UZ': 'Узбекистан', 'KG': 'Киргизия', 'EC': 'Эквадор',
    'LU': 'Люксембург', 'IS': 'Исландия', 'CY': 'Кипр', 'MT': 'Мальта', 'AL': 'Албания', 'MK': 'Сев. Македония',
    'BA': 'Босния и Герцеговина', 'ME': 'Черногория', 'TJ': 'Таджикистан', 'TM': 'Туркмения', 'QA': 'Катар',
    'KW': 'Кувейт', 'BH': 'Бахрейн', 'OM': 'Оман', 'JO': 'Иордания', 'LB': 'Ливан', 'IQ': 'Ирак', 'MA': 'Марокко',
    'TN': 'Тунис', 'DZ': 'Алжир', 'CR': 'Коста-Рика', 'PA': 'Панама', 'UY': 'Уругвай', 'PY': 'Парагвай',
    'BO': 'Боливия', 'NP': 'Непал', 'MO': 'Макао', 'HN': 'Гондурас', 'GT': 'Гватемала', 'DO': 'Доминикана',
    'PR': 'Пуэрто-Рико', 'SC': 'Сейшелы', 'MU': 'Маврикий',
}

STATE = {'loading': False, 'error': None, 'conn': None, 'phase': 'off', 'msg': '', 'step': '', 'proc': None,
         'xproc': None, 'speed': None, 'speeding': False,
         'note': '',        # пояснение к работающему VPN (сторож сменил сервер)
         'want': '',        # страна, которую выбрал пользователь ('' - любая): в ней сторож ищет замену
         'unseen': False}   # сторож отключил VPN, а окно этого ещё не видело
SRC_ST = {}          # id источника -> {'count', 'error', 'time'}
TEST = {'running': False, 'stage': '', 'done': 0, 'total': 0, 'cc': '', 'time': 0}
LOCK = threading.Lock()
TEST_LOCK = threading.Lock()


def log(*a):
    print(time.strftime('%H:%M:%S'), '[vpn]', *a, flush=True)


def country(cc):
    return COUNTRIES.get(cc, cc or 'Неизвестно')


# ---------------------------------------------------------------- настройки

def prefs():
    try:
        p = json.loads(PREFS_FILE.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        p = {}
    on = p.get('on') if isinstance(p.get('on'), dict) else {}
    return {'on': {s['id']: bool(on.get(s['id'], s['on'])) for s in SOURCES}}


def set_source(sid, on):
    if sid not in {s['id'] for s in SOURCES}:
        return 'нет такого источника'
    p = prefs()
    p['on'][sid] = bool(on)
    DATA.mkdir(exist_ok=True)
    PREFS_FILE.write_text(json.dumps(p, ensure_ascii=False), encoding='utf-8')
    load(force=True)
    return None


def subs_text():
    try:
        return SUBS_FILE.read_text(encoding='utf-8-sig')
    except OSError:
        return ''


def save_subs(text):
    text = str(text or '')[:200_000]
    DATA.mkdir(exist_ok=True)
    SUBS_FILE.write_text(text.replace('\r\n', '\n'), encoding='utf-8')
    load(force=True)
    return None


# ---------------------------------------------------------------- источники

FLAG = re.compile('([\U0001F1E6-\U0001F1FF])([\U0001F1E6-\U0001F1FF])')


ARROW = re.compile(r'->|→|➜|➡|=>')


def cc_from_name(name):
    """Страна по флагу в названии. У ретрансляторов «🇷🇺 -> 🇩🇪» и «🇷🇺 … | 🇩🇪 … (выход …)» страна - выхода."""
    low = name.lower()
    if 'anycast' in low:
        return ''
    parts = ARROW.split(name)
    if len(parts) > 1:
        name = next((p for p in reversed(parts) if FLAG.search(p)), name)
    elif 'выход' in low or 'exit' in low:
        name = next((p for p in name.split('|') if re.search('выход|exit', p, re.I) and FLAG.search(p)), name)
    m = FLAG.search(name)
    if not m:
        return ''
    cc = chr(ord(m.group(1)) - 0x1F1E6 + 65) + chr(ord(m.group(2)) - 0x1F1E6 + 65)
    return 'GB' if cc == 'UK' else cc


def clean_name(name):
    """Название без эмодзи и служебных пометок: «Germany, Frankfurt»."""
    first = name.split('|')[0]
    first = re.sub(r'[^\w\s,.()\-]', ' ', first, flags=re.U)
    return re.sub(r'\s+', ' ', first).strip(' ,.-')[:60]


def _fetch(url, limit=10_000_000, timeout=25):
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 skvoz'})
    # Свой opener: общий у urllib навсегда запоминает системный прокси, а он меняется вместе с VPN.
    with urllib.request.build_opener().open(req, timeout=timeout) as r:
        return r.read(limit).decode('utf-8', 'replace')


# Что бросает _fetch: сеть, непонятный адрес (ValueError) и http.client (InvalidURL при пробеле, IncompleteRead)
FETCH_ERRORS = (OSError, ValueError, http.client.HTTPException)


def _why(e):
    if isinstance(e, http.client.InvalidURL):
        return 'в адресе пробел или недопустимый знак'
    if isinstance(e, UnicodeError):
        return 'в адресе недопустимые знаки (русские буквы?)'
    return str(e) or type(e).__name__


def _links(text):
    """Подписка: строки-ссылки или base64 от них."""
    if '://' not in text[:5000]:
        try:
            text = base64.b64decode(re.sub(r'\s+', '', text) + '===').decode('utf-8', 'replace')
        except ValueError:
            return []
    return [x.strip() for x in text.splitlines() if re.match(r'^(vless|vmess|trojan|ss)://', x.strip())]


def _items_from_links(links, src):
    out = []
    for link in links[:PER_SOURCE]:
        try:
            p = xray.parse(link)
        except Exception:   # noqa: BLE001 - ссылки чужие: одна кривая не должна выбросить весь список
            p = None
        if not p:
            continue
        name = p['name']
        cc = cc_from_name(name)
        nm = clean_name(name)
        city = nm.split(',', 1)[1].strip() if ',' in nm else ''
        out.append({'id': 'x' + hashlib.sha1(link.encode('utf-8', 'replace')).hexdigest()[:11], 'src': src,
                    'kind': 'x', 'proto': p['proto'], 'net': p['net'], 'sec': p['sec'] if p['proto'] != 'ss' else 'ss',
                    'host': p['host'][:80], 'port': p['port'], 'cc': cc, 'country': country(cc), 'city': city[:40],
                    'name': nm, 'link': link})
    return out


def _github(src):
    links, errs = [], []
    for f in src['files']:
        for url in (f'https://raw.githubusercontent.com/{src["repo"]}/main/{f}',
                    f'https://cdn.jsdelivr.net/gh/{src["repo"]}@main/{f}'):
            try:
                links += _links(_fetch(url))
                break
            except FETCH_ERRORS as e:
                errs.append(f'{url.split("/")[2]}: {_why(e)}')
        else:
            return [], 'не удалось скачать: ' + '; '.join(errs)[:300]
    return _items_from_links(links, src['id']), None


def _own(src):
    links, errs = [], []
    for line in subs_text().splitlines():
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        if re.match(r'^https?://', line):
            try:
                links += _links(_fetch(line))
            except FETCH_ERRORS as e:
                errs.append(f'{line[:60]}: {_why(e)}')
        else:
            links += _links(line)
    return _items_from_links(links, 'own'), ('; '.join(errs)[:300] or None)


def _parse_gate(text):
    out = []
    for r in csv.reader(io.StringIO(text)):
        if len(r) < 15 or r[0].startswith(('*', '#')):
            continue
        try:
            conf = base64.b64decode(r[14]).decode('utf-8', 'replace')
        except ValueError:
            continue
        m = re.search(r'^\s*remote\s+(\S+)\s+(\d+)', conf, re.M)
        p = re.search(r'^\s*proto\s+(tcp|udp)', conf, re.M)
        if not m or not re.fullmatch(r'\d{1,3}(\.\d{1,3}){3}', r[1]):
            continue
        cc = r[6].upper()
        cc = 'GB' if cc == 'UK' else cc
        try:
            score, speed, sessions = int(r[2] or 0), int(r[4] or 0), int(r[7] or 0)
        except ValueError:
            continue
        out.append({
            'id': 'g' + re.sub(r'[^\w.-]', '', r[0])[:60], 'src': 'gate', 'kind': 'gate', 'host': r[1], 'ip': r[1],
            'score': score, 'speed': speed, 'cc': cc, 'country': COUNTRIES.get(cc, r[5]),
            'sessions': sessions, 'operator': r[12][:80], 'proto': 'l2tp', 'net': p.group(1) if p else 'tcp',
            'sec': '', 'port': int(m.group(2)), 'city': '', 'name': 'VPN Gate ' + r[0][:30], 'ovpn': r[14],
        })
    return out


def _gate(src):
    err = None
    for url in GATE_URLS:
        try:
            items = _parse_gate(_fetch(url, 8_000_000))
            if items:
                return items, None
            err = 'VPN Gate прислал пустой список'
        except (*FETCH_ERRORS, csv.Error) as e:
            err = f'не удалось скачать список VPN Gate: {_why(e)}'
    return [], err


def _load_file():
    try:
        return json.loads(LIST_FILE.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {'time': 0, 'items': [], 'sources': {}}


_DATA = {'d': None}


def load(force=False):
    """-> {'time', 'items', 'sources'}; устаревший список обновляется в фоне."""
    if _DATA['d'] is None:
        _DATA['d'] = _load_file()
        SRC_ST.update(_DATA['d'].get('sources') or {})
    d = _DATA['d']
    if (force or time.time() - d['time'] > MAX_AGE) and not STATE['loading']:
        STATE['loading'] = True
        threading.Thread(target=_refresh, daemon=True).start()
    return d


def _source(fn, src):
    """Серверы одного источника. Любая его ошибка остаётся при нём и не мешает остальным."""
    try:
        return fn(src)
    except Exception as e:   # noqa: BLE001
        log('source failed', src['id'], repr(e))
        return [], f'ошибка источника: {_why(e)}'[:300]


def _refresh():
    try:
        on = prefs()['on']
        old = _DATA['d'] or {'items': []}
        fns = {s['id']: (_gate if s['id'] == 'gate' else _own if s['id'] == 'own' else _github) for s in SOURCES}
        todo = [s for s in SOURCES if on[s['id']]]
        with ThreadPoolExecutor(6) as ex:
            res = dict(zip([s['id'] for s in todo], ex.map(lambda s: _source(fns[s['id']], s), todo)))
        items, seen = [], set()
        for s in SOURCES:
            sid = s['id']
            if not on[sid]:
                SRC_ST.pop(sid, None)
                continue
            got, err = res[sid]
            if not got and err:   # не скачалось: оставляем прошлые серверы этого источника
                got = [x for x in old['items'] if x['src'] == sid]
            SRC_ST[sid] = {'count': len(got), 'error': err, 'time': time.time()}
            for it in got:
                key = it.get('link') or it['id']
                if key in seen:
                    continue
                seen.add(key)
                items.append(it)
        d = {'time': time.time(), 'items': items, 'sources': dict(SRC_ST)}
        _DATA['d'] = d
        STATE['error'] = None if items else 'не удалось скачать ни один список серверов'
        CACHE.mkdir(exist_ok=True)
        LIST_FILE.write_text(json.dumps(d, ensure_ascii=False), encoding='utf-8')
        log('list', len(items), 'servers', {k: v['count'] for k, v in SRC_ST.items()})
    except Exception as e:   # noqa: BLE001 - покажем в окне
        STATE['error'] = f'ошибка обновления списка: {e}'[:300]
        log('refresh failed', e)
    finally:
        STATE['loading'] = False


def find(sid):
    for s in load()['items']:
        if s['id'] == sid:
            return s
    return None


# ---------------------------------------------------------------- результаты проверки

RES = {'r': None}
RES_LOCK = threading.Lock()


def results():
    if RES['r'] is None:
        try:
            r = json.loads(RES_FILE.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            r = {}
        RES['r'] = {k: v for k, v in r.items() if time.time() - v.get('t', 0) < RES_AGE}
    return RES['r']


def _save_results():
    with RES_LOCK:
        try:
            RES_FILE.write_text(json.dumps(results()), encoding='utf-8')
        except OSError:
            pass


def eff_cc(s, r=None):
    r = r if r is not None else results().get(s['id'])
    return (r or {}).get('cc') or s['cc']


def public_list():
    d = load()
    R = results()
    items = []
    for s in d['items']:
        it = {k: v for k, v in s.items() if k not in ('ovpn', 'link', 'operator')}
        r = R.get(s['id'])
        if r and r.get('cc') and r['cc'] != s['cc']:
            it['cc'], it['country'], it['name_cc'] = r['cc'], country(r['cc']), s['cc']
        items.append(it)
    on = prefs()['on']
    srcs = [{'id': s['id'], 'name': s['name'], 'repo': s['repo'], 'note': s['note'], 'on': on[s['id']],
             **(SRC_ST.get(s['id']) or {})} for s in SOURCES]
    return {'time': d['time'], 'items': items, 'loading': STATE['loading'], 'error': STATE['error'],
            'openvpn': bool(openvpn_exe()), 'ping': R, 'ping_time': TEST['time'], 'test': dict(TEST),
            'sources': srcs, 'xray': xray.version()}


# ---------------------------------------------------------------- проверка

def _icmp(ip, timeout=1500):
    try:
        iph = ctypes.WinDLL('iphlpapi')
        iph.IcmpCreateFile.restype = ctypes.c_void_p
        iph.IcmpSendEcho.argtypes = (ctypes.c_void_p, ctypes.c_ulong, ctypes.c_char_p, ctypes.c_ushort,
                                     ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong)
        iph.IcmpCloseHandle.argtypes = (ctypes.c_void_p,)
        h = iph.IcmpCreateFile()
        if not h or h == ctypes.c_void_p(-1).value:
            return None
        try:
            buf = ctypes.create_string_buffer(128)
            addr = int.from_bytes(socket.inet_aton(ip), 'little')
            n = iph.IcmpSendEcho(h, addr, b'skvoz', 5, None, buf, 128, timeout)
            if n:
                _, status, rtt = struct.unpack_from('<III', buf.raw)
                if status == 0:
                    return max(int(rtt), 1)
        finally:
            iph.IcmpCloseHandle(h)
    except (OSError, AttributeError):
        pass
    return None


def _tcp(host, port, timeout=2.5):
    t = time.perf_counter()
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return max(int((time.perf_counter() - t) * 1000), 1)
    except (OSError, UnicodeError):
        return None


def _gate_ping(s):
    ms = _icmp(s['ip'])
    if ms is None and s['net'] == 'tcp':
        ms = _tcp(s['ip'], s['port'])
    return {'ms': ms, 'ok': ms is not None, 'how': 'icmp', 't': time.time()}


def _spread(items, limit, key):
    """Не больше limit серверов, по кругу между странами - чтобы проверка охватила все страны."""
    by = {}
    for s in items:
        by.setdefault(key(s), []).append(s)
    out, lists = [], list(by.values())
    i = 0
    while len(out) < limit and any(i < len(x) for x in lists):
        for x in lists:
            if i < len(x) and len(out) < limit:
                out.append(x[i])
        i += 1
    return out


def test(cc='', ids=None):
    if TEST['running']:
        return None
    TEST.update(running=True, stage='tcp', done=0, total=0, cc=cc or '')
    threading.Thread(target=_test_safe, args=(cc, ids), daemon=True).start()
    return None


def _test_safe(cc, ids):
    try:
        _test(cc, ids)
    except Exception as e:   # noqa: BLE001
        log('test failed', e)
        STATE['error'] = f'проверка прервалась: {e}'[:300]
    finally:
        TEST.update(running=False, stage='', time=time.time())


def _test(cc='', ids=None):
    with TEST_LOCK:
        items = load()['items']
        R = results()
        if ids:
            want = set(ids)
            items = [s for s in items if s['id'] in want]
        elif cc:
            items = [s for s in items if eff_cc(s) == cc]
        gates = [s for s in items if s['kind'] == 'gate'][:200]
        xs = [s for s in items if s['kind'] == 'x']
        # 1. TCP: по одному серверу на адрес:порт, равномерно по странам
        uniq = {}
        for s in xs:
            uniq.setdefault((s['host'], s['port']), s)
        tcp_list = _spread(list(uniq.values()), 1500 if cc or ids else 900, lambda s: eff_cc(s))
        TEST.update(stage='tcp', done=0, total=len(tcp_list) + len(gates))
        tcp = {}

        def one(s):
            if s['kind'] == 'gate':
                R[s['id']] = _gate_ping(s)
            else:
                tcp[(s['host'], s['port'])] = _tcp(s['host'], s['port'])
            TEST['done'] += 1
        with ThreadPoolExecutor(64) as ex:
            list(ex.map(one, gates + tcp_list))
        # 2. Настоящий запрос через ядро: лучшие по TCP, до 8 на страну (до 60 при выбранной стране)
        alive = [s for s in xs if tcp.get((s['host'], s['port'])) is not None]
        for s in xs:
            if (s['host'], s['port']) in tcp and tcp[(s['host'], s['port'])] is None:
                R[s['id']] = {'ms': None, 'tcp': None, 'ok': False, 'how': 'tcp', 't': time.time(), 'err': 'нет TCP'}
        alive.sort(key=lambda s: tcp[(s['host'], s['port'])])
        per, cap = (60, 240) if cc or ids else (8, 320)
        cnt, real = {}, []
        for s in alive:
            k = eff_cc(s)
            if cnt.get(k, 0) < per and len(real) < cap:
                cnt[k] = cnt.get(k, 0) + 1
                real.append(s)
        if real and not xray.version():
            TEST.update(stage='install', done=0, total=0)
            xray.install()
        TEST.update(stage='real', done=0, total=len(real))
        for i in range(0, len(real), 48):
            _real_batch(real[i:i + 48], tcp, R)
        _save_results()
        ok = sum(1 for s in real if R.get(s['id'], {}).get('ok'))
        log('test', cc or 'all', 'tcp', len(tcp_list), 'real', len(real), 'ok', ok)


def _real_batch(batch, tcp, R):
    parsed = [(s, xray.parse(s['link'])) for s in batch]
    parsed = [(s, p) for s, p in parsed if p]
    if not parsed:
        return
    ports = []
    for _ in parsed:
        ports.append(xray.free_port((ports[-1] + 1) if ports else 31000))
    proc = xray.run(xray.test_config([p['out'] for _, p in parsed], ports, VDIR / 'test.log'), 'test')
    try:
        if not xray.wait_port(ports[-1], proc, 8):
            log('test core failed:', xray.out_tail('test', 300))
            return
        def one(sp):
            (s, _), port = sp
            r = xray.socks_trace(port, 10)
            if r['ok'] and r['ms'] > 6000:   # формально ответил, но пользоваться нельзя
                r = {**r, 'ok': False, 'err': f'слишком медленно ({r["ms"] // 1000} с)'}
            R[s['id']] = {'ms': r.get('ms'), 'tcp': tcp.get((s['host'], s['port'])), 'ok': r['ok'], 'how': 'real',
                          'cc': r.get('cc', ''), 'ip': r.get('ip', ''), 'err': r.get('err', ''), 't': time.time()}
            TEST['done'] += 1
        with ThreadPoolExecutor(len(parsed)) as ex:
            list(ex.map(one, zip(parsed, ports)))
    finally:
        proc.kill()
        try:
            proc.wait(5)
        except subprocess.TimeoutExpired:
            pass


# ---------------------------------------------------------------- подключение (общая часть)

def _run(cmd, timeout=60):
    r = subprocess.run(cmd, capture_output=True, timeout=timeout, creationflags=NOWIN)
    out = (r.stdout + r.stderr).decode('cp866', 'replace')
    return r.returncode, out


def _ps(script, timeout=40):
    return _run(['powershell', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-Command', script],
                timeout)


def _conn_info(s, method):
    return {'id': s['id'], 'cc': eff_cc(s), 'country': country(eff_cc(s)), 'host': s['host'], 'ip': s['host'],
            'city': s.get('city', ''), 'name': s.get('name', ''), 'proto': s['proto'], 'net': s.get('net', ''),
            'sec': s.get('sec', ''), 'method': method, 'src': s['src']}


def connect(sid, method='l2tp'):
    s = find(sid)
    if not s:
        return 'сервер не найден - обновите список'
    if s['kind'] == 'gate' and method == 'openvpn' and not openvpn_exe():
        return 'OpenVPN не установлен (openvpn.net/community-downloads). Или подключайтесь через L2TP.'
    with LOCK:
        if STATE['phase'] == 'connecting':
            return 'уже идёт подключение'
        STATE.update(phase='connecting', msg='', step='', note='', speed=None, gen=STATE.get('gen', 0) + 1,
                     want=eff_cc(s), conn=_conn_info(s, 'xray' if s['kind'] == 'x' else method))
    threading.Thread(target=_connect_bg, args=([s], method, STATE['gen']), daemon=True).start()
    return None


def connect_best(cc=''):
    """Самый быстрый рабочий сервер (в стране cc). Нет свежей проверки - сначала проверяем."""
    with LOCK:
        if STATE['phase'] == 'connecting':
            return 'уже идёт подключение'
        STATE.update(phase='connecting', msg='', step='', note='', speed=None, gen=STATE.get('gen', 0) + 1,
                     want=cc, conn={'cc': cc, 'country': country(cc) if cc else ''})
    threading.Thread(target=_best_bg, args=(cc, STATE['gen']), daemon=True).start()
    return None


def _candidates(cc):
    R = results()
    now = time.time()
    xs = [s for s in load()['items'] if s['kind'] == 'x']
    good = [(R[s['id']]['ms'], s) for s in xs
            if R.get(s['id'], {}).get('ok') and now - R[s['id']]['t'] < 3600 and (not cc or eff_cc(s) == cc)]
    good.sort(key=lambda x: x[0])
    return [s for _, s in good]


def _cancelled(gen):
    """Подключение отменено (кнопкой «Отключить») или его сменило новое."""
    return STATE.get('gen') != gen


def _test_now(cc, gen):
    """Проверка серверов внутри подключения: ждём чужую, затем проводим свою."""
    while TEST['running']:
        if _cancelled(gen):
            return
        time.sleep(0.5)
    TEST.update(running=True, stage='tcp', done=0, total=0, cc=cc)
    _test_safe(cc, None)


def _best_bg(cc, gen):
    try:
        cands = _candidates(cc)
        if not cands:
            STATE['step'] = 'Проверяю серверы' + (f' ({country(cc)})' if cc else '') + '…'
            _test_now(cc, gen)
            cands = _candidates(cc)
        if _cancelled(gen):
            return
        if not cands:
            STATE.update(phase='off', conn=None, step='', msg=_no_servers_msg(cc))
            return
        _connect_bg(cands[:5], 'xray', gen)
    except Exception as e:   # noqa: BLE001
        if not _cancelled(gen):
            STATE.update(phase='off', conn=None, step='', msg=str(e)[:300])


def _no_servers_msg(cc):
    items = [s for s in load()['items'] if not cc or eff_cc(s) == cc]
    gates = sum(1 for s in items if s['kind'] == 'gate')
    gate = (f' Есть серверы VPN Gate ({gates}) - их можно попробовать вручную в списке серверов (L2TP или OpenVPN), '
            'но в РФ их часто режут.') if gates else ''
    if cc == 'RU':
        return ('Рабочих серверов с выходом в России нет. Списки собраны для обхода блокировок из России, '
                'российских серверов в них единицы, и обычно они не работают или пускают только на российские сайты. '
                'А российские сайты (.ru, .рф, российские адреса) и так идут мимо VPN напрямую - для них Россию '
                'подключать не нужно.' + gate)
    if cc and gates and gates == len(items):
        return (f'В стране «{country(cc)}» только серверы VPN Gate ({gates}): подключайтесь к ним вручную в списке '
                'серверов (L2TP или OpenVPN), но в РФ их часто режут.')
    return ('Не нашёл рабочих серверов' + (f' в стране «{country(cc)}»' if cc else '') +
            '. Обновите список или выберите другую страну.')


CANCELLED = 'отменено'


def _connect_bg(cands, method, gen):
    _disconnect_all()
    err = _try(cands, method, gen)
    if err != CANCELLED:
        _finish(gen, err)


def _finish(gen, err, note=''):
    """Итог подключения - в STATE, если его за это время не отменили."""
    with LOCK:
        if _cancelled(gen):
            return
        STATE.update(phase='off' if err else 'on', msg=err or '', step='', note='' if err else note, since=time.time())
        if err:
            STATE['conn'] = None
    if err:
        _save_results()


def _try(cands, method, gen):
    """Пробует серверы по очереди до первого рабочего. -> None (подключён), текст последней ошибки или CANCELLED."""
    err = 'нет серверов для подключения'
    for i, s in enumerate(cands):
        if _cancelled(gen):
            return CANCELLED
        STATE['conn'] = _conn_info(s, 'xray' if s['kind'] == 'x' else method)
        if len(cands) > 1:
            STATE['step'] = f'Пробую сервер {i + 1} из {len(cands)}…'
        try:
            if s['kind'] == 'x':
                err = _xray_connect(s, gen)
            else:
                err = _openvpn(s) if method == 'openvpn' else _l2tp(s)
        except Exception as e:   # noqa: BLE001 - любую ошибку показываем в окне
            err = str(e)[:300]
        log('connect', s['host'], s['proto'], err or 'ok')
        if _cancelled(gen):
            if not err and s['kind'] != 'x':   # ядро Xray при отмене гасит сам _xray_connect
                _disconnect_all()
            return CANCELLED
        if not err:
            return None
        if s['kind'] == 'x':
            results()[s['id']] = {**results().get(s['id'], {}), 'ok': False, 'ms': None, 'err': err[:80],
                                  't': time.time()}
    return err


def _xray_connect(s, gen=None):
    p = xray.parse(s['link'])
    if not p:
        return 'не удалось разобрать ссылку сервера'
    if not xray.version():
        STATE['step'] = 'Скачиваю ядро Xray с GitHub…'
        xray.install()
        STATE['step'] = ''
    socks = xray.free_port(10818)
    http = xray.free_port(socks + 1)
    proc = xray.run(xray.client_config(p['out'], socks, http, VDIR / 'xray.log'), 'client')
    if not xray.wait_port(http, proc):
        proc.kill()
        return 'ядро Xray не запустилось: ' + (xray.out_tail('client', 300) or 'без ошибки')
    r = xray.socks_trace(socks, 12)
    if not r['ok']:
        proc.kill()
        return f'сервер не отвечает ({r.get("err") or "ошибка"})'
    with LOCK:
        if gen is not None and _cancelled(gen):   # пока проверяли, нажали «Отключить» или выбрали другой
            proc.kill()
            return CANCELLED
        xray.proxy_on(http)
        STATE['xproc'] = proc
    STATE['conn'].update(socks=socks, http=http, exit_ip=r['ip'], exit_cc=r['cc'], ms=r['ms'],
                         cc=r['cc'] or STATE['conn']['cc'], country=country(r['cc'] or STATE['conn']['cc']))
    results()[s['id']] = {**results().get(s['id'], {}), 'ok': True, 'ms': r['ms'], 'cc': r['cc'], 'ip': r['ip'],
                          'how': 'real', 't': time.time()}
    return None


def _stop_xray():
    p = STATE.get('xproc')
    if p and p.poll() is None:
        p.kill()
        try:
            p.wait(5)
        except subprocess.TimeoutExpired:
            pass
    STATE['xproc'] = None
    xray.proxy_off()


def _disconnect_all():
    _stop_xray()
    _stop_openvpn()
    if _ras_up(fresh=True):
        try:
            _run(['rasdial', CONN, '/disconnect'], timeout=20)
        except (OSError, subprocess.SubprocessError):
            pass


def disconnect():
    with LOCK:
        STATE['gen'] = STATE.get('gen', 0) + 1   # фоновое подключение увидит и не включит VPN
    _disconnect_all()
    STATE.update(phase='off', conn=None, msg='', step='', note='', speed=None)
    return None


def recover():
    """При запуске программы: ядро от прошлого раза и наш системный прокси - убрать (иначе пропадёт интернет).
    -> True, если VPN через Xray до этого был включён."""
    try:
        xray.stop_all()
    except OSError:
        pass
    return xray.proxy_off()


# ---------------------------------------------------------------- сторож: VPN оборвался -> следующий рабочий сервер

WATCH_EVERY = 5      # жив ли процесс (или подключение Windows), секунд
HEALTH_EVERY = 30    # отвечает ли удалённый сервер
HEALTH_TRIES = 2     # столько неудач подряд (каждая - два разных сайта) = сервер пропал


def _dead(c):
    """Ядро или подключение остановилось? -> причина или None."""
    m = c.get('method')
    if m == 'xray':
        p = STATE.get('xproc')
        if p and p.poll() is None:
            return None
        log('xray core exited:', xray.out_tail('client', 300) or 'no message')
        return 'ядро Xray остановилось'
    if m == 'openvpn':
        p = STATE.get('proc')
        return None if p and p.poll() is None else 'соединение OpenVPN разорвано'
    return None if _ras_up() else 'соединение L2TP разорвано'


def _responds(c):
    return xray.socks_trace(c['socks'], 8)['ok'] or xray.responds(c['http'], 8)


def _internet():
    """Есть ли интернет мимо VPN: без него виноват не сервер, и менять его бесполезно."""
    return any(_tcp(ip, 443, 3) is not None for ip in ('77.88.8.8', '1.1.1.1', '8.8.8.8'))


def watch_once(w):
    """Один шаг сторожа. w - его память между шагами."""
    with LOCK:
        if STATE['phase'] != 'on':
            return
        gen, c = STATE.get('gen', 0), dict(STATE['conn'] or {})
    if w.get('gen') != gen:
        w.update(gen=gen, bad=0, next=time.time() + HEALTH_EVERY)
    why = _dead(c)
    # замер скорости и проверка серверов забивают канал - в это время сервер не судим
    if not why and c.get('method') == 'xray' and time.time() >= w['next'] and not STATE['speeding'] \
            and not TEST['running']:
        if _responds(c):
            w.update(bad=0, next=time.time() + HEALTH_EVERY)
        elif not _internet():
            w.update(bad=0, next=time.time() + 10)
        else:
            w['bad'] += 1
            if w['bad'] >= HEALTH_TRIES:
                why = 'сервер перестал отвечать'
    if why:
        _failover(gen, c, why)


def _failover(gen, c, why):
    with LOCK:
        if STATE['phase'] != 'on' or _cancelled(gen):   # пока проверяли, VPN выключили или сменили сервер
            return
        gen += 1
        STATE.update(gen=gen, phase='connecting', msg='', note='', speed=None, step=f'{_cap(why)}, ищу другой сервер…')
    log('watchdog:', c.get('host'), why)
    if c.get('id'):
        results()[c['id']] = {**results().get(c['id'], {}), 'ok': False, 'ms': None, 'err': why, 't': time.time()}
    was = f'{_cap(why)} ({c["country"]})' if c.get('country') else _cap(why)
    _replace_server(gen, was)


def _cap(s):
    return s[:1].upper() + s[1:]


def _spares(cc):
    """Замена по очереди: сначала выбранная страна, потом остальные (кроме России: ради неё VPN не включают)."""
    first = _candidates(cc)[:4]
    ids = {s['id'] for s in first}
    rest = [s for s in _candidates('') if s['id'] not in ids and eff_cc(s) != 'RU'] if cc else []
    return (first + rest)[:6]


def _replace_server(gen, why):
    """Подключает следующий рабочий сервер; если таких нет - отключает VPN с объяснением."""
    err = None
    try:
        _disconnect_all()   # в том числе вернуть прокси: пока ищем замену, интернет работает напрямую
        for stale in (False, True):   # сначала недавно проверенные, потом - после новой проверки
            if stale:
                if not _internet():
                    err = 'нет подключения к интернету'
                    break
                STATE['step'] = f'{why}. Проверяю серверы…'
                _test_now('', gen)
            if _cancelled(gen):
                return
            cands = _spares(STATE['want'])
            if not cands:
                continue
            err = _try(cands, 'xray', gen)
            if err == CANCELLED:
                return
            if not err:
                _finish(gen, None, f'{why} - подключён другой сервер.')
                return
    except Exception as e:   # noqa: BLE001
        log('watchdog failed', repr(e))
        err = str(e)[:200]
    if _cancelled(gen):
        return
    STATE['unseen'] = True
    _finish(gen, f'VPN отключён. {why}, другой рабочий сервер не нашёлся' + (f': {err}' if err else '') +
            '. Сайты сейчас открываются напрямую, без VPN.')


def _watch():
    w = {}
    while True:
        time.sleep(WATCH_EVERY)
        try:
            watch_once(w)
        except Exception as e:   # noqa: BLE001 - сторож должен жить
            log('watchdog error', repr(e))


def watch_start():
    threading.Thread(target=_watch, daemon=True, name='vpn-watch').start()


# ---------------------------------------------------------------- перезапуск после самообновления

def save_resume():
    """Перед перезапуском: запомнить включённый VPN, чтобы новая версия подключила его снова."""
    if STATE['phase'] == 'off':
        return
    c = STATE['conn'] or {}
    VDIR.mkdir(parents=True, exist_ok=True)
    (VDIR / 'resume.json').write_text(json.dumps({'id': c.get('id', ''), 'method': c.get('method', ''),
                                                  'cc': STATE['want']}), encoding='utf-8')
    if c.get('method') in ('l2tp', 'openvpn'):   # ядро Xray погасит recover() новой версии, эти - некому
        _disconnect_all()


def resume(restarted, was_on=False):
    """После перезапуска при обновлении снова подключает VPN. was_on - прокси был наш, но записи нет (обновление
    с версии 1.1): какой был сервер, неизвестно - берём самый быстрый."""
    f = VDIR / 'resume.json'
    try:
        r = json.loads(f.read_text(encoding='utf-8'))
        f.unlink()
    except (OSError, ValueError):
        r = {} if was_on else None
    if not restarted or not isinstance(r, dict):
        return
    cc, method = str(r.get('cc') or ''), r.get('method')
    s = find(r.get('id'))
    log('resume after update', r)
    if not s or (method == 'openvpn' and not openvpn_exe()):
        connect_best(cc)
        return
    with LOCK:
        gen = STATE.get('gen', 0) + 1
        STATE.update(phase='connecting', msg='', note='', step='Подключаю VPN снова после обновления…', gen=gen,
                     want=cc, conn=_conn_info(s, 'xray' if s['kind'] == 'x' else method))
    threading.Thread(target=_resume_bg, args=(s, method, gen), daemon=True).start()


def _resume_bg(s, method, gen):
    _disconnect_all()
    err = _try([s], method, gen)
    if not err:
        _finish(gen, None)
    elif err != CANCELLED:
        _replace_server(gen, f'После обновления прежний сервер ({country(eff_cc(s))}) не ответил')


def status():
    out = {k: STATE.get(k) for k in ('phase', 'conn', 'msg', 'since', 'step', 'note', 'speed', 'speeding')}
    STATE['unseen'] = False
    if TEST['running']:
        out['test'] = dict(TEST)
    return out


def route():
    """Как сейчас идёт трафик: None - напрямую, иначе {'gen', 'method', 'socks', 'country'}."""
    with LOCK:
        if STATE['phase'] != 'on':
            return None
        c = STATE['conn'] or {}
        return {'gen': STATE.get('gen', 0), 'method': c.get('method'), 'socks': c.get('socks'),
                'country': c.get('country', '')}


def tunnel():
    """VPN Gate (L2TP, OpenVPN) забирает весь трафик компьютера: мимо него ничего не проверить."""
    return STATE['phase'] != 'off' and (STATE['conn'] or {}).get('method') in ('l2tp', 'openvpn')


def speedtest():
    """Пинг и скорость загрузки через текущее подключение (Cloudflare)."""
    if STATE['phase'] != 'on':
        return 'VPN не подключён'
    if STATE['speeding']:
        return None
    STATE['speeding'] = True
    try:
        c = STATE['conn'] or {}
        r = xray.speed(c['http'] if c.get('method') == 'xray' else None)
        STATE['speed'] = {**r, 't': time.time()}
        return r.get('err')
    finally:
        STATE['speeding'] = False


# ---------------------------------------------------------------- ссылка и QR для телефона

def share(sid):
    s = find(sid)
    if not s or s['kind'] != 'x':
        return None
    cc = eff_cc(s)
    title = f'Skvoz {cc} {s.get("city") or country(cc)}'.strip()
    return {'link': xray.share_link(s['link'], title), 'title': title}


def qr_svg(sid):
    sh = share(sid)
    return qr.svg(sh['link']) if sh else None


def phone_subs():
    """Подписки для телефона: отобранные списки с GitHub (+ зеркало jsDelivr) и свои https-подписки."""
    out = []
    for s in SOURCES:
        if not s['repo'] or s['id'] == 'kort':      # kort - ≈7000 без отбора, телефону не по силам
            continue
        for f in s['files']:
            out.append({'id': s['id'], 'name': s['name'], 'note': s['note'],
                        'url': f'https://raw.githubusercontent.com/{s["repo"]}/main/{f}',
                        'mirror': f'https://cdn.jsdelivr.net/gh/{s["repo"]}@main/{f}'})
    n = 0
    for line in subs_text().splitlines():
        line = line.strip()
        if line.lower().startswith(('https://', 'http://')) and len(line) <= 1000:
            n += 1
            out.append({'id': f'own-{n}', 'name': f'Своя подписка {n}', 'note': 'из «Своих подписок»',
                        'url': line, 'mirror': None})
    return out


def phone_sub_qr(sid, mirror=False):
    for s in phone_subs():
        if s['id'] == sid:
            return qr.svg(s['mirror'] if mirror and s['mirror'] else s['url'])
    return None


# ---------------------------------------------------------------- VPN Gate: L2TP/IPsec и OpenVPN

RAS = {
    '691': 'сервер отклонил логин (у VPN Gate он vpn/vpn) - попробуйте другой сервер',
    '789': 'не удалось согласовать IPsec - провайдер режет L2TP или сервер его не поддерживает',
    '809': 'сервер не ответил по L2TP/IPsec (UDP 500/4500): провайдер блокирует L2TP, сервер выключен или за NAT',
    '868': 'не удалось найти адрес сервера',
    '800': 'сервер не ответил',
    '720': 'не удалось настроить сеть VPN',
}


def _l2tp(s):
    ip = s['ip']
    code, out = _ps(
        f"Get-VpnConnection -Name '{CONN}' -ErrorAction SilentlyContinue | Remove-VpnConnection -Force;"
        f"Add-VpnConnection -Name '{CONN}' -ServerAddress '{ip}' -TunnelType L2tp -L2tpPsk 'vpn' "
        "-AuthenticationMethod MSChapv2 -EncryptionLevel Optional -Force -RememberCredential")
    if code:
        return 'не удалось создать подключение Windows: ' + out.strip()[-300:]
    code, out = _run(['rasdial', CONN, 'vpn', 'vpn'], timeout=90)
    if code:
        m = re.search(r'\b(\d{3})\b', out)
        why = RAS.get(m.group(1)) if m else None
        return f'L2TP: {why or out.strip()[-200:]}' + (f' (ошибка {m.group(1)})' if m else '')
    return None


def openvpn_exe():
    for base in (r'C:\Program Files\OpenVPN\bin', r'C:\Program Files (x86)\OpenVPN\bin'):
        p = Path(base) / 'openvpn.exe'
        if p.is_file():
            return p
    return None


SAFE = {'dev', 'proto', 'remote', 'cipher', 'data-ciphers', 'auth', 'resolv-retry', 'nobind', 'persist-key',
        'persist-tun', 'client', 'verb', 'remote-cert-tls', 'tls-client', 'comp-lzo', 'float', 'auth-nocache'}


def safe_config(b64):
    """Конфигурация только из разрешённых строк и встроенных сертификатов (<ca>, <cert>, <key>)."""
    text = base64.b64decode(b64).decode('utf-8', 'replace')
    out, block = [], None
    for raw in text.splitlines():
        line = raw.strip()
        if block:
            if line == f'</{block}>':
                out.append(line)
                block = None
            elif re.fullmatch(r'[A-Za-z0-9+/=\- ]*', line):
                out.append(line)
            continue
        m = re.fullmatch(r'<(ca|cert|key)>', line)
        if m:
            block = m.group(1)
            out.append(line)
            continue
        if not line or line[0] in '#;':
            continue
        if line.split()[0] in SAFE and re.fullmatch(r'[\w .:-]+', line):
            out.append(line)
    if not any(x.startswith('<ca>') for x in out) or not any(x.startswith('remote ') for x in out):
        raise ValueError('конфигурация сервера неполная')
    return '\n'.join(out) + '\n'


def _openvpn(s):
    exe = openvpn_exe()
    VDIR.mkdir(parents=True, exist_ok=True)
    (VDIR / 'server.ovpn').write_text(safe_config(s['ovpn']) + 'data-ciphers AES-256-GCM:AES-128-GCM:AES-128-CBC\n',
                                      encoding='utf-8')
    logf = VDIR / 'openvpn.log'
    proc = subprocess.Popen([str(exe), '--config', 'server.ovpn', '--log', 'openvpn.log', '--connect-retry-max', '2'],
                            cwd=str(VDIR), creationflags=NOWIN)
    STATE['proc'] = proc
    for _ in range(45):
        time.sleep(1)
        log_text = logf.read_text(encoding='utf-8', errors='replace') if logf.exists() else ''
        if 'Initialization Sequence Completed' in log_text:
            return None
        if proc.poll() is not None:
            tail = [x for x in log_text.splitlines() if 'ERROR' in x.upper() or 'fatal' in x.lower()]
            return 'OpenVPN завершился: ' + (tail[-1][-200:] if tail else 'см. cache\\vpn\\openvpn.log')
    _stop_openvpn()
    return 'OpenVPN не подключился за 45 секунд (провайдер, вероятно, блокирует OpenVPN)'


def _stop_openvpn():
    p = STATE.get('proc')
    if p and p.poll() is None:
        p.terminate()
        try:
            p.wait(5)
        except subprocess.TimeoutExpired:
            p.kill()
    STATE['proc'] = None


_ras_cache = [0, False]


def _ras_up(fresh=False):
    if fresh or time.time() - _ras_cache[0] > 3:
        try:
            _, out = _run(['rasdial'], timeout=10)
            _ras_cache[:] = [time.time(), CONN in out]
        except (OSError, subprocess.SubprocessError):
            pass
    return _ras_cache[1]
