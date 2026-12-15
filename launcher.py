"""Открывает окно Skvoz. Работает от обычного пользователя (окно Edge не должно быть с правами администратора).
Сразу показывает заставку «Skvoz запускается…» (splash.py) с шагами и ошибкой, если не вышло.
Сервер (skvoz.py) уже работает -> просто окно. Сервер один на пользователя (mutex Local\\SkvozServer), но
ready.txt у каждой копии программы свой: если работает копия из другой папки, находим её перебором портов.
Нет сервера -> запускаем с правами: задачей Планировщика (если она от этой папки) или запросом UAC,
следим за процессом, ждём ready.txt и открываем окно; заставка закрывается, когда окно Edge появилось."""
import ctypes
import os
import socket
import subprocess
import sys
import threading
import time
from ctypes import wintypes as W
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / 'cache'
LOG = CACHE / 'skvoz.log'
PORTS = range(47821, 47841)   # skvoz.py берёт 47821 или один из 19 следующих
sys.path.insert(0, str(ROOT))
import winsys  # noqa: E402

k32 = ctypes.WinDLL('kernel32', use_last_error=True)
u32 = ctypes.WinDLL('user32', use_last_error=True)
k32.OpenMutexW.restype = W.HANDLE
k32.OpenMutexW.argtypes = (W.DWORD, W.BOOL, W.LPCWSTR)
k32.CloseHandle.argtypes = (W.HANDLE,)
k32.WaitForSingleObject.argtypes = (W.HANDLE, W.DWORD)
k32.GetExitCodeProcess.argtypes = (W.HANDLE, ctypes.POINTER(W.DWORD))
sh32 = ctypes.WinDLL('shell32', use_last_error=True)
for _f in ('IsWindowVisible', 'GetClassNameW', 'GetWindowTextW'):
    getattr(u32, _f).argtypes = (W.HWND,) + ((W.LPWSTR, ctypes.c_int) if _f != 'IsWindowVisible' else ())
u32.IsIconic.argtypes = u32.SetForegroundWindow.argtypes = (W.HWND,)
u32.ShowWindow.argtypes = (W.HWND, ctypes.c_int)


class SHELLEXECUTEINFOW(ctypes.Structure):
    _fields_ = [('cbSize', W.DWORD), ('fMask', ctypes.c_ulong), ('hwnd', W.HWND), ('lpVerb', W.LPCWSTR),
                ('lpFile', W.LPCWSTR), ('lpParameters', W.LPCWSTR), ('lpDirectory', W.LPCWSTR),
                ('nShow', ctypes.c_int), ('hInstApp', W.HINSTANCE), ('lpIDList', W.LPVOID), ('lpClass', W.LPCWSTR),
                ('hkeyClass', W.HKEY), ('dwHotKey', W.DWORD), ('hIcon', W.HANDLE), ('hProcess', W.HANDLE)]


def ask_status(port, timeout=0.7):
    """-> dict-подобный текст ответа /api/status или None, если там не Skvoz.
    timeout - на подключение: живой локальный сервер принимает сразу (очередь ядра), а отказ на мёртвый порт
    Windows отдаёт только после повторов SYN (~2 с), поэтому большой таймаут лишь тормозит при старом ready.txt."""
    try:
        with socket.create_connection(('127.0.0.1', port), timeout=timeout) as s:
            s.settimeout(5)
            s.sendall(f'GET /api/status HTTP/1.0\r\nHost: 127.0.0.1:{port}\r\n\r\n'.encode())
            data = b''
            while len(data) < 65536:
                chunk = s.recv(8192)
                if not chunk:
                    break
                data += chunk
    except OSError:
        return None
    body = data.partition(b'\r\n\r\n')[2]
    if b'"version"' not in body or b'"zapret"' not in body:
        return None
    try:
        import json
        return json.loads(body.decode('utf-8'))
    except ValueError:
        return {}


def own_port():
    """Порт сервера этой копии по cache/ready.txt (старый порт от упавшего сервера отсеивается проверкой)."""
    try:
        port = int((CACHE / 'ready.txt').read_text(encoding='utf-8').strip())
    except (OSError, ValueError):
        return None
    return port if ask_status(port) is not None else None


def server_mutex_exists():
    h = k32.OpenMutexW(0x00100000, False, 'Local\\SkvozServer')   # SYNCHRONIZE
    if h:
        k32.CloseHandle(h)
        return True
    return ctypes.get_last_error() == 5   # ACCESS_DENIED: mutex есть, но создан процессом с правами администратора


def scan_ports():
    """Ищет работающий сервер Skvoz (любой копии) на портах 47821-47840. -> (port, status) или (None, None)."""
    found = {}

    def probe(p):
        st = ask_status(p)
        if st is not None:
            found[p] = st
    threads = [threading.Thread(target=probe, args=(p,), daemon=True) for p in PORTS]
    for t in threads:
        t.start()
    for t in threads:
        t.join(8)
    if not found:
        return None, None
    p = min(found)
    return p, found[p]


def find_server():
    """-> (port, status) работающего сервера или (None, None)."""
    port = own_port()
    if port:
        return port, None
    if server_mutex_exists():
        return scan_ports()
    return None, None


# ---------------------------------------------------------------- запуск сервера

def start_server(ui):
    """Запускает skvoz.py с правами администратора. -> (handle процесса или None, текст ошибки или None)."""
    script = str(ROOT / 'skvoz.py')
    if winsys.is_admin():
        ui.step(0, 'done', 'уже есть')
        p = subprocess.Popen([winsys.pythonw(), script], cwd=str(ROOT), creationflags=0x08000000 | 0x00000008)
        return p, None
    if winsys.task_is_ours():
        ui.step(0, 'run', 'задача Планировщика')
        if winsys.task_run():
            ui.step(0, 'done', 'без запроса (Планировщик)')
            return None, None
    ui.step(0, 'run', 'подтвердите запрос Windows')
    ui.note('Windows спросит, разрешить ли программе вносить изменения: нажмите «Да». '
            'Права нужны драйверу WinDivert, без них обход не работает.')
    ctypes.windll.ole32.CoInitializeEx(None, 0x2 | 0x4)   # STA, без DDE - так советует MSDN для ShellExecuteEx
    info = SHELLEXECUTEINFOW(cbSize=ctypes.sizeof(SHELLEXECUTEINFOW),
                             fMask=0x40 | 0x100 | 0x400,   # NOCLOSEPROCESS | NOASYNC | FLAG_NO_UI
                             hwnd=ui.hwnd, lpVerb='runas', lpFile=winsys.pythonw(), lpParameters=f'"{script}"',
                             lpDirectory=str(ROOT), nShow=0)
    if not sh32.ShellExecuteExW(ctypes.byref(info)):
        code = ctypes.get_last_error()
        if code == 1223:   # ERROR_CANCELLED
            return None, ('Вы отказали в правах администратора.\nБез них обход не запустится: '
                          'они нужны драйверу WinDivert. Запустите программу ещё раз и нажмите «Да».')
        return None, f'Windows не смогла запустить сервер с правами администратора (код {code}).'
    ui.step(0, 'done', 'получены')
    return info.hProcess, None


def exited(proc):
    """-> None, пока процесс жив, иначе код выхода."""
    if proc is None:
        return None
    if isinstance(proc, subprocess.Popen):
        return proc.poll()
    if k32.WaitForSingleObject(proc, 0) != 0:
        return None
    code = W.DWORD()
    k32.GetExitCodeProcess(proc, ctypes.byref(code))
    return code.value


def log_tail(since):
    """Последняя содержательная строка журнала сервера, если он писал после since."""
    try:
        if LOG.stat().st_mtime < since - 2:
            return ''
        lines = [x.strip() for x in LOG.read_text(encoding='utf-8', errors='replace').splitlines() if x.strip()]
    except OSError:
        return ''
    return lines[-1][-300:] if lines else ''


def wait_server(ui, proc):
    """Ждёт ответа сервера до 40 с. -> (port, status, текст ошибки)."""
    started = time.time()
    scanned = 0
    while time.time() - started < 40:
        port = own_port()
        if port:
            return port, None, None
        code = exited(proc)
        # Сервер вышел сразу или ready.txt долго нет: возможно, работает другая копия (mutex занят).
        if (code is not None or time.time() - started > 4 + scanned * 6) and server_mutex_exists():
            scanned += 1
            port, st = scan_ports()
            if port:
                return port, st, None
        if code is not None:
            time.sleep(0.5)
            if own_port():
                return own_port(), None, None
            tail = log_tail(started)
            msg = 'Сервер Skvoz завершился сразу после запуска'
            if 'another Skvoz server' in tail:
                msg += ': уже работает другая копия программы, но она не отвечает.\nЗакройте её (процесс pythonw.exe в Диспетчере задач) и запустите снова.'
            elif tail:
                msg += f'.\nПоследняя запись журнала:\n{tail}'
            else:
                msg += f' (код {code}).'
            return None, None, msg
        time.sleep(0.4)
    tail = log_tail(started)
    return None, None, ('Сервер не ответил за 40 секунд.' + (f'\nПоследняя запись журнала:\n{tail}' if tail else ''))


# ---------------------------------------------------------------- окно

def find_edge():
    for root in (os.environ.get('ProgramFiles(x86)'), os.environ.get('ProgramFiles'), os.environ.get('LOCALAPPDATA')):
        if root:
            p = Path(root) / 'Microsoft' / 'Edge' / 'Application' / 'msedge.exe'
            if p.exists():
                return p
    return None


EnumProc = ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)


def app_windows(port):
    """Видимые окна Edge с нашей страницей (заголовок «Skvoz» или адрес до загрузки)."""
    found = []
    buf = ctypes.create_unicode_buffer(256)

    def cb(hwnd, _):
        if u32.IsWindowVisible(hwnd):
            u32.GetClassNameW(hwnd, buf, 256)
            if buf.value == 'Chrome_WidgetWin_1':
                u32.GetWindowTextW(hwnd, buf, 256)
                t = buf.value
                if t.startswith('Skvoz') or f'127.0.0.1:{port}' in t:
                    found.append(hwnd)
        return True
    u32.EnumWindows(EnumProc(cb), 0)
    return set(found)


def open_window(ui, port):
    url = f'http://127.0.0.1:{port}/'
    edge = find_edge()
    if not edge:
        import webbrowser
        webbrowser.open(url)
        ui.step(2, 'done', 'в браузере по умолчанию')
        time.sleep(1.5)
        return
    before = app_windows(port)
    if before:   # окно уже открыто (повторный запуск ярлыком): показываем его, а не открываем второе
        hwnd = min(before)
        if u32.IsIconic(hwnd):
            u32.ShowWindow(hwnd, 9)   # SW_RESTORE
        u32.SetForegroundWindow(hwnd)
        ui.step(2, 'done', 'уже открыто')
        time.sleep(0.6)
        return
    subprocess.Popen([str(edge), f'--app={url}', f'--user-data-dir={CACHE / "edge"}', '--no-first-run',
                      '--no-default-browser-check', '--disable-sync', '--window-size=1120,860',
                      '--disable-features=Translate,msEdgeSidebarV2'], creationflags=0x08000000)
    deadline = time.time() + 25
    while time.time() < deadline:
        if app_windows(port) - before:
            ui.step(2, 'done', '')
            time.sleep(0.4)
            return
        time.sleep(0.25)
    ui.step(2, 'done', 'Edge запущен')   # окно не нашли по заголовку - скорее всего, оно всё равно открылось


# ---------------------------------------------------------------- сценарий

def work(ui):
    ui.step(1, 'run', 'проверка')
    port, st = find_server()
    if port:
        ui.step(0, 'skip', 'не нужны')
    else:
        ui.step(1, 'wait', '')
        proc, err = start_server(ui)
        if err:
            ui.step(0, 'fail', '')
            ui.fail(err)
            return
        ui.step(1, 'run', 'ожидание ответа')
        ui.note('Сервер загружает настройки и движок обхода…')
        port, st, err = wait_server(ui, proc)
        if err:
            ui.step(1, 'fail', '')
            ui.fail(err)
            return
    root = (st or {}).get('root')
    other = st is not None and (not root or os.path.normcase(root) != os.path.normcase(str(ROOT)))
    ui.step(1, 'done', f'порт {port}' + (', другая копия' if other else ''))
    ui.note((f'Уже работает Skvoz из папки {root}: открываю его окно.' if root else
             'Уже работает Skvoz из другой папки: открываю его окно.') if other else '')
    ui.step(2, 'run', '')
    open_window(ui, port)
    ui.close()


class NoSplash:
    """Запасной путь, если окно-заставку создать не удалось: только сообщения об ошибках."""
    hwnd = None
    closed = threading.Event()

    def step(self, *a):
        pass

    note = close = step

    def fail(self, text):
        ctypes.windll.user32.MessageBoxW(None, text, 'Skvoz', 0x10)


def main():
    import splash
    ui = splash.Splash('Skvoz запускается…', ['Права администратора', 'Запуск сервера', 'Открытие окна'],
                       icon=str(ROOT / 'web' / 'icon.ico'), log_path=str(LOG))
    worker = []

    def run(u):
        worker.append(threading.current_thread())
        work(u)
    try:
        ui.run(run)
    except Exception:   # noqa: BLE001
        if not worker:
            work(NoSplash())
            return
    # Заставку закрыли раньше времени - запуск всё равно доводим до окна.
    for t in worker:
        t.join(90)


if __name__ == '__main__':
    main()
