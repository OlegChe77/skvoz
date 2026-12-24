"""Движок обхода: zapret (winws.exe + драйвер WinDivert). Установка с официального GitHub bol-van/zapret,
сборка параметров, запуск и остановка winws. Нужны права администратора (WinDivert).
"""
import ctypes
import ctypes.wintypes as wt
import hashlib
import io
import json
import os
import re
import shutil
import ssl
import subprocess
import threading
import time
import urllib.request
import zipfile

import idn

ROOT = os.path.dirname(os.path.abspath(__file__))
ZDIR = os.path.join(ROOT, 'zapret')
DATA = os.path.join(ROOT, 'data')
CACHE = os.path.join(ROOT, 'cache')
LOG = os.path.join(CACHE, 'winws.log')
WINWS = os.path.join(ZDIR, 'winws.exe')
NEED = ('winws.exe', 'WinDivert.dll', 'WinDivert64.sys', 'cygwin1.dll')
FAKES = ('tls_clienthello_www_google_com.bin', 'quic_initial_www_google_com.bin')
ZAPRET_REPO = 'bol-van/zapret'
UA = 'skvoz'
FILE = '@'   # приставка имени файла в параметрах winws (@fake/x.bin)

# Списки: пути относительно zapret\ (winws запускается там) - без пробелов и кириллицы в параметрах.
LIST_DEFAULT = '../lists/default.txt'
LIST_EXCLUDE = '../lists/exclude.txt'
LIST_MY = '../data/my-list.txt'
LIST_AUTO = '../data/auto-list.txt'
LIST_MY_EXCLUDE = '../data/exclude.txt'

_ctx = ssl.create_default_context()
_lock = threading.RLock()
_proc = None
_log_f = None


def log(*a):
    try:
        print(time.strftime('%H:%M:%S'), '[engine]', *a, flush=True)
    except Exception:
        pass


def abs_list(rel):
    return os.path.normpath(os.path.join(ZDIR, rel))


def ensure_lists():
    os.makedirs(DATA, exist_ok=True)
    for rel in (LIST_MY, LIST_AUTO, LIST_MY_EXCLUDE):
        p = abs_list(rel)
        if not os.path.exists(p):
            open(p, 'w', encoding='utf-8').close()
        elif rel != LIST_AUTO and idn.fix_file(p):   # кириллица -> punycode: winws сравнивает имя с SNI
            log('list converted to punycode:', os.path.basename(p))


def has_domains(rel):
    try:
        with open(abs_list(rel), encoding='utf-8-sig') as f:
            return any(x.strip() and not x.lstrip().startswith('#') for x in f)
    except OSError:
        return False


# ---------------------------------------------------------------- установка zapret

def installed():
    """Версия установленного zapret или None. missing - каких файлов нет (антивирус мог удалить)."""
    missing = [n for n in NEED if not os.path.isfile(os.path.join(ZDIR, n))]
    missing += ['fake/' + n for n in FAKES if not os.path.isfile(os.path.join(ZDIR, 'fake', n))]
    try:
        with open(os.path.join(ZDIR, 'version.txt'), encoding='utf-8') as f:
            ver = f.read().strip()
    except OSError:
        ver = None
    broken = bool(missing) and (ver is not None or len(missing) < len(NEED) + len(FAKES))
    return {'version': ver if not missing else None, 'missing': missing, 'had': ver, 'broken': broken,
            'button': button_name(missing, broken)}


# Подписи кнопки установки - те же, что в интерфейсе (блок «Движок» и предупреждение сверху): ошибки называют её.
BTN_INSTALL, BTN_REINSTALL, BTN_UPDATE = 'Установить zapret', 'Переустановить zapret', 'Обновить zapret'
BTN_DEFENDER = 'Добавить в исключения Защитника Windows'


def button_name(missing=None, broken=None):
    if missing is None:
        st = installed()
        missing, broken = st['missing'], st['broken']
    return BTN_UPDATE if not missing else BTN_REINSTALL if broken else BTN_INSTALL


def av_hint(st=None):
    """Хвост сообщения о пропавших файлах zapret: что сделать и какую кнопку нажать."""
    st = st or installed()
    return ('. Скорее всего, файлы удалил антивирус: WinDivert (драйвер перехвата пакетов) часто считают '
            '«потенциально опасной программой». Добавьте папку zapret программы в исключения антивируса '
            f'(если это Защитник Windows — кнопкой «{BTN_DEFENDER}» в окне программы) и нажмите '
            f'«{st["button"]}» в блоке «Движок».')


def _get(url, timeout=30):
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': 'application/vnd.github+json'})
    return urllib.request.urlopen(req, timeout=timeout, context=_ctx)


def _read(url, limit, timeout=60):
    buf, total = io.BytesIO(), 0
    with _get(url, timeout) as r:
        while True:
            chunk = r.read(256 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > limit:
                raise ValueError('файл слишком большой')
            buf.write(chunk)
    return buf.getvalue()


def latest_zapret():
    """-> (тег, имя архива, sha256 из API или '')."""
    with _get(f'https://api.github.com/repos/{ZAPRET_REPO}/releases/latest') as r:
        rel = json.loads(r.read(2_000_000).decode('utf-8'))
    tag = str(rel.get('tag_name') or '')
    if not re.match(r'^v\d+(\.\d+)*$', tag):
        raise ValueError('непонятная версия zapret: ' + tag[:30])
    for a in rel.get('assets') or []:
        name = str(a.get('name') or '')
        if re.match(r'^zapret-v[\d.]+\.zip$', name):
            d = str(a.get('digest') or '')
            return tag, name, d[7:].lower() if d.startswith('sha256:') else ''
    raise ValueError('в релизе zapret нет архива для Windows')


def _replace(tmp, dst):
    """Заменяет файл. Драйвер WinDivert остаётся загруженным и после остановки winws, и его файл занят:
    тогда выгружаем драйвер (sc stop) и пробуем ещё раз."""
    for attempt in range(3):
        try:
            os.replace(tmp, dst)
            return
        except PermissionError:
            if attempt == 0 and dst.lower().endswith('.sys'):
                for svc in ('WinDivert', 'WinDivert14'):
                    subprocess.run(['sc.exe', 'stop', svc], capture_output=True, creationflags=0x08000000)
            time.sleep(1.0)
    try:
        os.remove(tmp)
    except OSError:
        pass
    raise ValueError(f'файл {os.path.basename(dst)} занят и не заменяется. '
                     'Перезагрузите компьютер и обновите zapret ещё раз')


def install_zapret():
    """Скачивает последний zapret с GitHub, сверяет SHA-256 и кладёт в zapret\\ только нужное для Windows.
    -> версия. Исключение с понятным текстом при ошибке."""
    tag, name, digest = latest_zapret()
    base = f'https://github.com/{ZAPRET_REPO}/releases/download/{tag}/'
    sums = _read(base + 'sha256sum.txt', 1_000_000, 30).decode('utf-8', 'replace')
    m = re.search(r'^([0-9a-fA-F]{64})\s+\*?' + re.escape(name) + r'\s*$', sums, re.M)
    want = {x for x in (digest, m.group(1).lower() if m else '') if x}
    if not want:
        raise ValueError('не нашёл контрольную сумму архива zapret')
    data = _read(base + name, 60 * 1024 * 1024, 120)
    got = hashlib.sha256(data).hexdigest()
    if any(got != w for w in want):
        raise ValueError('архив zapret не совпал с контрольной суммой - не ставлю')
    zf = zipfile.ZipFile(io.BytesIO(data))
    plan = []
    for i in zf.infolist():
        n = i.filename.replace('\\', '/')
        if i.is_dir() or '..' in n:
            continue
        if '/binaries/windows-x86_64/' in n:
            plan.append((i, os.path.basename(n)))
        elif '/files/fake/' in n and n.endswith('.bin'):
            plan.append((i, 'fake/' + os.path.basename(n)))
    if not any(rel == 'winws.exe' for _, rel in plan):
        raise ValueError('в архиве zapret нет winws.exe для Windows')
    was = running()
    stop()
    os.makedirs(os.path.join(ZDIR, 'fake'), exist_ok=True)
    for info, rel in plan:
        dst = os.path.join(ZDIR, *rel.split('/'))
        body = zf.read(info)
        try:
            with open(dst, 'rb') as f:
                if f.read() == body:
                    continue   # тот же файл: не трогаем (загруженный драйвер заменить нельзя)
        except OSError:
            pass
        tmp = dst + '.new'
        with open(tmp, 'wb') as f:
            f.write(body)
        _replace(tmp, dst)
    with open(os.path.join(ZDIR, 'version.txt'), 'w', encoding='utf-8') as f:
        f.write(tag)
    time.sleep(1.5)   # антивирус проверяет новые файлы - смотрим, что они остались на месте
    st = installed()
    if st['missing']:
        raise ValueError('после установки пропали файлы: ' + ', '.join(st['missing']) + av_hint(st))
    log('zapret installed', tag, 'files', len(plan))
    if was:
        log('was running before install - the caller restarts it')
    return tag


# ---------------------------------------------------------------- параметры

def hostlist_args(settings, auto=True, extra=None):
    """Параметры выбора сайтов для одного профиля winws."""
    out = []
    if settings.get('all_sites'):
        pass   # ко всем сайтам, кроме исключений
    else:
        out += [f'--hostlist={LIST_DEFAULT}']
        if has_domains(LIST_MY):
            out.append(f'--hostlist={LIST_MY}')
        if auto:
            out.append(f'--hostlist-auto={LIST_AUTO}')
        elif has_domains(LIST_AUTO):
            out.append(f'--hostlist={LIST_AUTO}')
        if extra:
            out.append('--hostlist-domains=' + ','.join(extra))
    for rel in (LIST_EXCLUDE, LIST_MY_EXCLUDE):
        if has_domains(rel):
            out.append(f'--hostlist-exclude={rel}')
    return out


def build_args(strategy, settings, extra=None):
    """Полная командная строка winws: HTTP + выбранная стратегия для TLS + QUIC + голос Discord."""
    ensure_lists()
    tls = strategy['args'].split()
    args = ['--wf-tcp=80,443', '--wf-udp=443,19294-19344,50000-50100']
    args += ['--filter-tcp=80'] + hostlist_args(settings, True, extra) + [
        '--dpi-desync=fake,multisplit', '--dpi-desync-split-pos=method+2', '--dpi-desync-fooling=md5sig', '--new']
    args += ['--filter-tcp=443'] + hostlist_args(settings, True, extra) + tls + ['--new']
    if settings.get('quic', True):
        args += ['--filter-udp=443'] + hostlist_args(settings, False, extra) + [
            '--dpi-desync=fake', '--dpi-desync-repeats=6',
            f'--dpi-desync-fake-quic={FILE}fake/quic_initial_www_google_com.bin', '--new']
    args += ['--filter-udp=19294-19344,50000-50100', '--filter-l7=discord,stun', '--dpi-desync=fake',
             '--dpi-desync-repeats=6']
    return args


# ---------------------------------------------------------------- процессы

_k32 = ctypes.WinDLL('kernel32', use_last_error=True)
_psapi = ctypes.WinDLL('psapi', use_last_error=True)
_k32.OpenProcess.restype = wt.HANDLE
_k32.OpenProcess.argtypes = (wt.DWORD, wt.BOOL, wt.DWORD)
_k32.QueryFullProcessImageNameW.argtypes = (wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD))
_k32.TerminateProcess.argtypes = (wt.HANDLE, wt.UINT)
_k32.CloseHandle.argtypes = (wt.HANDLE,)
_k32.WaitForSingleObject.argtypes = (wt.HANDLE, wt.DWORD)


def processes():
    """[(pid, полный путь exe)] - все процессы, которые получилось открыть."""
    arr = (wt.DWORD * 4096)()
    needed = wt.DWORD()
    if not _psapi.EnumProcesses(arr, ctypes.sizeof(arr), ctypes.byref(needed)):
        return []
    out = []
    for pid in arr[:needed.value // 4]:
        if not pid:
            continue
        h = _k32.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            continue
        try:
            buf = ctypes.create_unicode_buffer(1024)
            size = wt.DWORD(1024)
            if _k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                out.append((pid, buf.value))
        finally:
            _k32.CloseHandle(h)
    return out


def _kill(pid):
    h = _k32.OpenProcess(0x0001 | 0x00100000, False, pid)   # TERMINATE | SYNCHRONIZE
    if h:
        try:
            _k32.TerminateProcess(h, 1)
            _k32.WaitForSingleObject(h, 3000)
        finally:
            _k32.CloseHandle(h)


DPI_NAMES = ('winws.exe', 'winws2.exe', 'goodbyedpi.exe', 'nfqws.exe', 'spoofdpi.exe', 'byedpi.exe', 'ciadpi.exe')


def conflicts():
    """Другие обходчики DPI, запущенные не из нашей папки: они делят WinDivert и мешают друг другу."""
    mine = os.path.normcase(ZDIR) + os.sep   # с разделителем: zapret-old\ рядом - уже чужой
    return sorted({p for _, p in processes()
                   if os.path.basename(p).lower() in DPI_NAMES and not os.path.normcase(p).startswith(mine)})


def kill_ours():
    """Останавливает winws из нашей папки, оставшийся от прошлого запуска."""
    target = os.path.normcase(WINWS)
    for pid, p in processes():
        if os.path.normcase(p) == target:
            _kill(pid)


def running():
    return _proc is not None and _proc.poll() is None


def _close_log():
    global _log_f
    if _log_f:
        try:
            _log_f.close()
        except OSError:
            pass
        _log_f = None


def read_log(limit=4000):
    try:
        with open(LOG, encoding='utf-8', errors='replace') as f:
            return f.read()[-limit:]
    except OSError:
        return ''


ERRORS = [
    (r'error\s*5\b|access is denied|отказано в доступе', 'Нет прав администратора для драйвера WinDivert.'),
    (r'error\s*2\b|cannot find the file|не удается найти', 'Не найден файл драйвера WinDivert{hint}'),
    (r'error\s*577\b|1275\b', 'Windows не дала загрузить драйвер WinDivert (антивирус или защита драйверов). '
                              'Добавьте папку zapret в исключения антивируса.'),
    (r'error\s*1058\b', 'Служба драйвера WinDivert отключена. Перезагрузите компьютер.'),
    (r'error\s*(32|183)\b', 'Драйвер WinDivert занят другой программой обхода. Закройте её.'),
]


DENIED_ADMIN = ('Windows не дала загрузить драйвер WinDivert (отказано в доступе), хотя права администратора есть. '
                'Обычно это антивирус: в Bitdefender добавьте папку zapret в исключения с галочкой '
                '«Advanced Threat Defense» (или временно выключите её) и повторите.')


def explain(text):
    if re.search(ERRORS[0][0], text or '', re.I) and ctypes.windll.shell32.IsUserAnAdmin():
        return DENIED_ADMIN
    for rx, msg in ERRORS:
        if re.search(rx, text or '', re.I):
            return msg.replace('{hint}', av_hint()) if '{hint}' in msg else msg
    tail = [x for x in (text or '').strip().splitlines() if x.strip()][-3:]
    if tail and 'capture is started' in tail[-1]:
        # работал без ошибок и пропал: процесс закрыли снаружи
        return ('winws остановился без ошибки: его закрыла другая программа (антивирус, другая копия Skvoz '
                'или другой обходчик блокировок)')
    return 'winws остановился: ' + (' / '.join(tail)[:300] if tail else 'без сообщения')


def start(args):
    """Запускает winws с параметрами. -> None или текст ошибки."""
    global _proc, _log_f
    with _lock:
        stop()
        st = installed()
        if st['missing']:
            return (f'zapret не установлен: нажмите «{st["button"]}» в блоке «Движок»' if not st['broken'] else
                    'Не хватает файлов zapret: ' + ', '.join(st['missing']) + av_hint(st))
        kill_ours()
        os.makedirs(CACHE, exist_ok=True)
        _log_f = open(LOG, 'w', encoding='utf-8', errors='replace')
        try:
            _proc = subprocess.Popen([WINWS] + list(args), cwd=ZDIR, stdin=subprocess.DEVNULL, stdout=_log_f,
                                     stderr=subprocess.STDOUT, creationflags=0x08000000)
        except OSError as e:
            _close_log()
            _proc = None
            return explain(str(e)) if 'winerror 2' not in str(e).lower() else 'Нет winws.exe' + av_hint()
        for _ in range(15):   # winws сразу падает, если не понравились параметры или драйвер
            time.sleep(0.1)
            if _proc.poll() is not None:
                break
        if _proc.poll() is not None:
            _close_log()
            err = explain(read_log())
            _proc = None
            log('winws exited:', err)
            return err
        log('winws started, pid', _proc.pid)
        return None


def stop():
    global _proc
    with _lock:
        p, _proc = _proc, None
        if p and p.poll() is None:
            p.terminate()
            try:
                p.wait(5)
            except subprocess.TimeoutExpired:
                p.kill()
        _close_log()


def died():
    """winws сам остановился после запуска? -> текст причины или None."""
    if _proc is not None and _proc.poll() is not None:
        return explain(read_log())
    return None
