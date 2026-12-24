"""Проверка, открываются ли сайты: DNS -> TCP -> TLS -> загрузка страницы (не меньше min байт, чтобы поймать
обрыв после ~16 КБ - так режет DPI). Только стандартная библиотека.
"""
import json
import socket
import ssl
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import idn

# Сайты для подбора стратегии. min - сколько байт нужно получить (обрыв раньше = замедление/блок DPI).
TARGETS = [
    {'id': 'youtube', 'name': 'YouTube', 'url': 'https://www.youtube.com/', 'min': 65536},
    {'id': 'ytvideo', 'name': 'YouTube видео', 'url': 'https://redirector.googlevideo.com/report_mapping?di=no',
     'min': 1},
    {'id': 'ytimg', 'name': 'Картинки YouTube', 'url': 'https://i.ytimg.com/vi/jNQXAC9IVRw/hqdefault.jpg',
     'min': 16384},
    {'id': 'discord', 'name': 'Discord', 'url': 'https://discord.com/', 'min': 65536},
    {'id': 'x', 'name': 'X (Twitter)', 'url': 'https://x.com/', 'min': 32768},
    {'id': 'instagram', 'name': 'Instagram', 'url': 'https://www.instagram.com/', 'min': 32768},
    {'id': 'facebook', 'name': 'Facebook', 'url': 'https://www.facebook.com/', 'min': 32768},
    {'id': 'rutracker', 'name': 'RuTracker', 'url': 'https://rutracker.org/forum/index.php', 'min': 32768},
    {'id': 'tor', 'name': 'Tor Project', 'url': 'https://www.torproject.org/', 'min': 16384},
    {'id': 'cloudflare', 'name': 'Сайты на Cloudflare', 'url': 'https://speed.cloudflare.com/__down?bytes=131072',
     'min': 131072},
]
CONTROL = {'id': 'control', 'name': 'Контроль: ya.ru', 'url': 'https://ya.ru/', 'min': 8192, 'control': True}

UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36'
CONNECT_TIMEOUT = 5
READ_TIMEOUT = 6
TOTAL_TIMEOUT = 14

TEXT = {
    'ok': 'открывается',
    'refused': 'сайт отвечает, но отказывает в доступе',
    'dns': 'имя не нашлось (DNS)',
    'tcp': 'нет соединения с сервером (блок по IP?)',
    'reset': 'соединение сброшено (DPI)',
    'tls-timeout': 'зависло на шифровании (DPI)',
    'cert': 'чужой сертификат (подмена провайдером)',
    'stall': 'загрузка оборвалась (замедление DPI)',
    'timeout': 'сервер не ответил',
    'error': 'ошибка',
}
# Через VPN провайдер ни при чём: причины другие
TEXT_VPN = {
    'tcp': 'нет соединения через VPN',
    'reset': 'соединение через VPN оборвалось',
    'tls-timeout': 'сайт не ответил через VPN',
    'cert': 'чужой сертификат (соединение подменяют)',
    'stall': 'загрузка через VPN оборвалась',
    'timeout': 'сайт не ответил через VPN',
}
# Сайт ответил отказом. Связь с ним есть, то есть обход сработал; почему отказ - по коду не узнать:
# 403 бывает и у защиты от ботов, и у ограничения по стране.
REFUSED = (403, 451)


def targets_for(domains):
    """Свои сайты пользователя -> цели проверки."""
    out = []
    for d in domains or []:
        d = idn.to_ascii(d)
        if d:
            out.append({'id': 'u:' + d, 'name': idn.to_unicode(d), 'url': f'https://{d}/', 'min': 16384, 'own': True})
    return out


def host_of(t):
    return urllib.parse.urlsplit(t['url']).hostname


# ---------------------------------------------------------------- DNS

# Без системного прокси: при включённом VPN он ведёт в туннель, а подбору нужны адреса, видимые напрямую
_direct = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                      urllib.request.HTTPSHandler(context=ssl.create_default_context()))


def _doh_json(url):
    req = urllib.request.Request(url, headers={'Accept': 'application/dns-json', 'User-Agent': 'skvoz'})
    with _direct.open(req, timeout=6) as r:
        data = json.loads(r.read(200_000).decode('utf-8'))
    return [a['data'] for a in data.get('Answer') or [] if a.get('type') == 1]


def doh(name):
    """Адреса имени через DNS-over-HTTPS (Google, запасной - Cloudflare): провайдер их не подменит.
    -> список IPv4 или None (DoH недоступен)."""
    q = urllib.parse.quote(name)
    for url in (f'https://dns.google/resolve?name={q}&type=A',
                f'https://cloudflare-dns.com/dns-query?name={q}&type=A'):
        try:
            return _doh_json(url)
        except Exception:
            continue
    return None


def system_dns(name):
    try:
        return sorted({a[4][0] for a in socket.getaddrinfo(name, 443, socket.AF_INET, socket.SOCK_STREAM)})
    except OSError:
        return []


def resolve_all(hosts):
    """{host: {'sys': [...], 'doh': [...] | None, 'ip': адрес для проверки, 'poisoned': bool}}"""
    def one(h):
        s, d = system_dns(h), doh(h)
        ip = (d or s or [None])[0]
        # Разные адреса - ещё не подмена (у CDN они зависят от места запроса). Подмену подтверждает check_all:
        # по адресу из DoH сайт открылся, а по системному - нет. Системный DNS не дал ничего - подмена сразу.
        return h, {'sys': s, 'doh': d, 'ip': ip, 'differs': bool(d) and bool(s) and not set(s) & set(d),
                   'poisoned': bool(d) and not s}
    with ThreadPoolExecutor(12) as ex:
        return dict(ex.map(one, sorted(set(hosts))))


# ---------------------------------------------------------------- проверка

def check(t, ip=None, connect=None, vpn=False):
    """Одна проверка сайта. connect(host) -> готовое соединение (через VPN), без него - напрямую по адресу ip.
    vpn - трафик идёт через VPN: больше ждём и иначе объясняем ошибки.
    -> {'ok', 'refused', 'code', 'text', 'ms', 'bytes', 'status'}; отказ сайта (403, 451) - тоже ok: связь есть."""
    u = urllib.parse.urlsplit(t['url'])
    host, path = u.hostname, (u.path or '/') + ('?' + u.query if u.query else '')
    need = int(t.get('min') or 1)
    t0 = time.monotonic()
    res = {'ok': False, 'refused': False, 'code': 'error', 'ms': 0, 'bytes': 0, 'status': None}
    read_timeout, total_timeout = (10, 22) if vpn else (READ_TIMEOUT, TOTAL_TIMEOUT)

    def done(code, ok=False):
        res.update(code=code, ok=ok, text=(vpn and TEXT_VPN.get(code)) or TEXT.get(code, code), ms=int((time.monotonic() - t0) * 1000))
        return res

    if not ip and not connect:
        ips = system_dns(host)
        if not ips:
            return done('dns')
        ip = ips[0]
    try:
        sock = connect(host) if connect else socket.create_connection((ip, 443), timeout=CONNECT_TIMEOUT)
    except OSError:
        return done('tcp')
    try:
        sock.settimeout(read_timeout)
        ctx = ssl.create_default_context()
        try:
            ss = ctx.wrap_socket(sock, server_hostname=host)
        except ssl.SSLCertVerificationError:
            return done('cert')
        except (ConnectionResetError, ConnectionAbortedError):
            return done('reset')
        except (socket.timeout, TimeoutError):
            return done('tls-timeout')
        except (ssl.SSLError, OSError):
            return done('reset')
        with ss:
            ss.sendall((f'GET {path} HTTP/1.1\r\nHost: {host}\r\nUser-Agent: {UA}\r\n'
                        'Accept: text/html,*/*\r\nAccept-Encoding: identity\r\nAccept-Language: ru,en\r\n'
                        'Connection: close\r\n\r\n').encode())
            got, head, eof = 0, b'', False
            while got < need:
                if time.monotonic() - t0 > total_timeout:
                    break
                try:
                    chunk = ss.recv(65536)
                except (socket.timeout, TimeoutError):
                    break
                except (ConnectionResetError, ConnectionAbortedError, ssl.SSLError, OSError):
                    break
                if not chunk:
                    eof = True
                    break
                got += len(chunk)
                if not head:
                    head = chunk[:200]
            res['bytes'] = got
            line = head.split(b'\r\n', 1)[0].decode('latin-1', 'replace')
            if line.startswith('HTTP/'):
                try:
                    res['status'] = int(line.split()[1])
                except (IndexError, ValueError):
                    pass
            if res['status'] in REFUSED and (eof or got >= need):
                res['refused'] = True
                return done('refused', True)
            if res['status'] and (eof or got >= need):
                return done('ok', True)
            if got == 0:
                return done('timeout')
            return done('stall')
    finally:
        try:
            sock.close()
        except OSError:
            pass


def tls_ok(ip, host):
    """Проходит ли TLS с проверкой сертификата по этому адресу (для проверки подмены DNS)."""
    try:
        with socket.create_connection((ip, 443), timeout=4) as s:
            s.settimeout(5)
            with ssl.create_default_context().wrap_socket(s, server_hostname=host):
                return True
    except Exception:
        return False


def check_all(targets, dns=None, workers=12, connect=None, vpn=False):
    """Проверяет сайты параллельно. dns - результат resolve_all (адреса из DoH, чтобы не мешала подмена DNS).
    -> {id: результат}"""
    dns = dns or {}

    def one(t):
        info = dns.get(host_of(t)) or {}
        r = check(t, info.get('ip'), connect, vpn)
        if r['ok'] and info.get('differs') and 'checked' not in info:
            info['checked'] = True
            info['poisoned'] = not tls_ok(info['sys'][0], host_of(t))
        return t['id'], r
    with ThreadPoolExecutor(workers) as ex:
        return dict(ex.map(one, targets))
