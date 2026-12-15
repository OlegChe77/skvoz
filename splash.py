"""Окно-заставка запуска «Skvoz запускается…» на чистом Win32 через ctypes
(во встроенном Python нет tkinter). Окно живёт в главном потоке, работа идёт в отдельном:
он меняет состояние через step()/note()/fail()/close(), окно перерисовывается по WM_APP."""
import ctypes
import os
import threading
import winreg
from ctypes import wintypes as W

u32 = ctypes.WinDLL('user32', use_last_error=True)
g32 = ctypes.WinDLL('gdi32')
k32 = ctypes.WinDLL('kernel32')

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, W.HWND, W.UINT, W.WPARAM, W.LPARAM)


class WNDCLASSW(ctypes.Structure):
    _fields_ = [('style', W.UINT), ('lpfnWndProc', WNDPROC), ('cbClsExtra', ctypes.c_int),
                ('cbWndExtra', ctypes.c_int), ('hInstance', W.HINSTANCE), ('hIcon', W.HICON),
                ('hCursor', W.HANDLE), ('hbrBackground', W.HBRUSH), ('lpszMenuName', W.LPCWSTR),
                ('lpszClassName', W.LPCWSTR)]


class PAINTSTRUCT(ctypes.Structure):
    _fields_ = [('hdc', W.HDC), ('fErase', W.BOOL), ('rcPaint', W.RECT), ('fRestore', W.BOOL),
                ('fIncUpdate', W.BOOL), ('rgbReserved', ctypes.c_byte * 32)]


def _sig(dll, name, res, *args):
    f = getattr(dll, name)
    f.restype, f.argtypes = res, args
    return f


_sig(u32, 'DefWindowProcW', LRESULT, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
_sig(u32, 'RegisterClassW', W.ATOM, ctypes.POINTER(WNDCLASSW))
_sig(u32, 'CreateWindowExW', W.HWND, W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD, ctypes.c_int, ctypes.c_int,
     ctypes.c_int, ctypes.c_int, W.HWND, W.HMENU, W.HINSTANCE, W.LPVOID)
_sig(u32, 'GetMessageW', W.BOOL, ctypes.POINTER(W.MSG), W.HWND, W.UINT, W.UINT)
_sig(u32, 'TranslateMessage', W.BOOL, ctypes.POINTER(W.MSG))
_sig(u32, 'DispatchMessageW', LRESULT, ctypes.POINTER(W.MSG))
_sig(u32, 'PostMessageW', W.BOOL, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
_sig(u32, 'SendMessageW', LRESULT, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
_sig(u32, 'InvalidateRect', W.BOOL, W.HWND, W.LPVOID, W.BOOL)
_sig(u32, 'BeginPaint', W.HDC, W.HWND, ctypes.POINTER(PAINTSTRUCT))
_sig(u32, 'EndPaint', W.BOOL, W.HWND, ctypes.POINTER(PAINTSTRUCT))
_sig(u32, 'DrawTextW', ctypes.c_int, W.HDC, W.LPCWSTR, ctypes.c_int, ctypes.POINTER(W.RECT), W.UINT)
_sig(u32, 'FillRect', ctypes.c_int, W.HDC, ctypes.POINTER(W.RECT), W.HBRUSH)
_sig(u32, 'LoadCursorW', W.HANDLE, W.HINSTANCE, W.LPVOID)
_sig(u32, 'SetCursor', W.HANDLE, W.HANDLE)
_sig(u32, 'LoadImageW', W.HANDLE, W.HINSTANCE, W.LPCWSTR, W.UINT, ctypes.c_int, ctypes.c_int, W.UINT)
_sig(u32, 'GetSystemMetrics', ctypes.c_int, ctypes.c_int)
_sig(u32, 'SetWindowPos', W.BOOL, W.HWND, W.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, W.UINT)
_sig(u32, 'ShowWindow', W.BOOL, W.HWND, ctypes.c_int)
_sig(u32, 'SetForegroundWindow', W.BOOL, W.HWND)
_sig(u32, 'DestroyWindow', W.BOOL, W.HWND)
_sig(u32, 'PostQuitMessage', None, ctypes.c_int)
_sig(u32, 'SetTimer', ctypes.c_size_t, W.HWND, ctypes.c_size_t, W.UINT, W.LPVOID)
_sig(u32, 'KillTimer', W.BOOL, W.HWND, ctypes.c_size_t)
_sig(u32, 'GetDC', W.HDC, W.HWND)
_sig(u32, 'ReleaseDC', ctypes.c_int, W.HWND, W.HDC)
_sig(u32, 'ScreenToClient', W.BOOL, W.HWND, ctypes.POINTER(W.POINT))
_sig(u32, 'GetCursorPos', W.BOOL, ctypes.POINTER(W.POINT))
_sig(k32, 'GetModuleHandleW', W.HMODULE, W.LPCWSTR)
_sig(u32, 'MessageBoxW', ctypes.c_int, W.HWND, W.LPCWSTR, W.LPCWSTR, W.UINT)
_sig(g32, 'CreateSolidBrush', W.HBRUSH, W.COLORREF)
_sig(g32, 'CreatePen', W.HANDLE, ctypes.c_int, ctypes.c_int, W.COLORREF)
_sig(g32, 'DeleteObject', W.BOOL, W.HANDLE)
_sig(g32, 'SelectObject', W.HANDLE, W.HDC, W.HANDLE)
_sig(g32, 'SetTextColor', W.COLORREF, W.HDC, W.COLORREF)
_sig(g32, 'SetBkMode', ctypes.c_int, W.HDC, ctypes.c_int)
_sig(g32, 'GetDeviceCaps', ctypes.c_int, W.HDC, ctypes.c_int)
_sig(g32, 'RoundRect', W.BOOL, W.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int)
_sig(g32, 'CreateFontW', W.HANDLE, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
     W.DWORD, W.DWORD, W.DWORD, W.DWORD, W.DWORD, W.DWORD, W.DWORD, W.DWORD, W.LPCWSTR)

WM_DESTROY, WM_PAINT, WM_CLOSE, WM_ERASEBKGND = 0x02, 0x0F, 0x10, 0x14
WM_SETCURSOR, WM_SETICON, WM_KEYDOWN, WM_TIMER, WM_LBUTTONUP, WM_NCHITTEST = 0x20, 0x80, 0x100, 0x113, 0x202, 0x84
WM_MOUSEMOVE, WM_NCMOUSEMOVE, WM_APP = 0x200, 0xA0, 0x8000
DT_LEFT, DT_CENTER, DT_VCENTER, DT_SINGLELINE, DT_WORDBREAK = 0, 1, 4, 0x20, 0x10
DT_CALCRECT, DT_NOPREFIX, DT_END_ELLIPSIS, DT_PATH_ELLIPSIS = 0x400, 0x800, 0x8000, 0x4000

STEP_MARK = {'wait': '○', 'done': '✓', 'skip': '–', 'fail': '✕'}
SPIN = '◐◓◑◒'


def _rgb(h):
    return int(h[5:7], 16) << 16 | int(h[3:5], 16) << 8 | int(h[1:3], 16)


def _dark():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r'Software\Microsoft\Windows\CurrentVersion\Themes\Personalize') as k:
            return winreg.QueryValueEx(k, 'AppsUseLightTheme')[0] == 0
    except OSError:
        return False


COLORS = {
    False: dict(bg='#ffffff', fg='#1f2328', dim='#6b7280', acc='#2563eb', ok='#16a34a', err='#dc2626',
                btn='#eef2f7', btnh='#e2e8f0', line='#e5e7eb'),
    True: dict(bg='#202124', fg='#e8eaed', dim='#9aa0a6', acc='#8ab4f8', ok='#81c995', err='#f28b82',
               btn='#303134', btnh='#3c4043', line='#3c4043'),
}


class Splash:
    """Splash(title, steps).run(worker): worker(splash) работает в своём потоке.
    Окно закрывается само по close(); после fail() ждёт, пока его закроют. closed - Event: окно закрыто."""

    def __init__(self, title, steps, icon=None, log_path=None):
        self.title, self.icon, self.log_path = title, icon, log_path
        self.steps = [{'name': n, 'state': 'wait', 'detail': ''} for n in steps]
        self.msg, self.error = '', None
        self.closed = threading.Event()
        self.hwnd = None
        self._lock = threading.Lock()
        self._spin = 0
        self._buttons = []   # [(rect, id)]
        self._hover = None

    # ---- из рабочего потока
    def step(self, i, state, detail=None):
        with self._lock:
            self.steps[i]['state'] = state
            if detail is not None:
                self.steps[i]['detail'] = detail
        self._post()

    def note(self, text):
        with self._lock:
            self.msg = text
        self._post()

    def fail(self, text):
        if self.closed.is_set():   # заставку уже закрыли - ошибку всё равно надо показать
            u32.MessageBoxW(None, text, 'Skvoz', 0x10)
            return
        with self._lock:
            for s in self.steps:
                if s['state'] == 'run':
                    s['state'] = 'fail'
            self.error = text
        self._post(1)

    def close(self):
        if self.hwnd:
            u32.PostMessageW(self.hwnd, WM_CLOSE, 0, 0)

    def _post(self, what=0):
        if self.hwnd:
            u32.PostMessageW(self.hwnd, WM_APP, what, 0)

    # ---- окно
    def _px(self, v):
        return int(v * self.scale)

    def run(self, worker):
        try:
            u32.SetProcessDPIAware()
        except Exception:
            pass
        dc = u32.GetDC(None)
        self.scale = g32.GetDeviceCaps(dc, 90) / 96.0   # LOGPIXELSY
        u32.ReleaseDC(None, dc)
        self.c = {k: _rgb(v) for k, v in COLORS[_dark()].items()}
        self.brushes = {k: g32.CreateSolidBrush(v) for k, v in self.c.items()}
        f = lambda size, weight=400, face='Segoe UI': g32.CreateFontW(
            -self._px(size), 0, 0, 0, weight, 0, 0, 0, 1, 0, 0, 5, 0, face)   # CLEARTYPE_QUALITY
        self.f_title, self.f_text, self.f_small = f(17, 600), f(13), f(12)
        self.f_mark = f(14, 400, 'Segoe UI Symbol')

        hinst = k32.GetModuleHandleW(None)
        self._proc = WNDPROC(self._wndproc)   # ссылка нужна, пока живёт окно
        wc = WNDCLASSW(style=0x20000 | 3, lpfnWndProc=self._proc, hInstance=hinst,   # CS_DROPSHADOW|CS_HREDRAW|VREDRAW
                       hCursor=u32.LoadCursorW(None, ctypes.c_void_p(32512)), lpszClassName='SkvozSplash')
        u32.RegisterClassW(ctypes.byref(wc))
        self.w, self.h = self._px(440), self._px(228)
        x = (u32.GetSystemMetrics(0) - self.w) // 2
        y = (u32.GetSystemMetrics(1) - self.h) // 2 - self._px(60)
        self.hwnd = u32.CreateWindowExW(0x40000, 'SkvozSplash', 'Skvoz', 0x80000000 | 0x00800000,   # APPWINDOW; POPUP|BORDER
                                        x, y, self.w, self.h, None, None, hinst, None)
        if not self.hwnd:
            raise OSError(ctypes.get_last_error(), 'CreateWindowExW')
        if self.icon and os.path.exists(self.icon):
            for kind, size in ((1, 32), (0, 16)):
                h = u32.LoadImageW(None, self.icon, 1, self._px(size), self._px(size), 0x10)
                if h:
                    u32.SendMessageW(self.hwnd, WM_SETICON, kind, h)
        u32.ShowWindow(self.hwnd, 5)
        u32.SetForegroundWindow(self.hwnd)
        u32.SetTimer(self.hwnd, 1, 130, None)

        def work():
            try:
                worker(self)
            except Exception as e:   # noqa: BLE001 - любую ошибку показать в окне
                self.fail(f'Внутренняя ошибка запуска: {type(e).__name__}: {e}')
        threading.Thread(target=work, daemon=True).start()

        msg = W.MSG()
        while u32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            u32.TranslateMessage(ctypes.byref(msg))
            u32.DispatchMessageW(ctypes.byref(msg))
        self.closed.set()

    def _resize(self):
        """После ошибки окно подрастает под текст и кнопки."""
        dc = u32.GetDC(self.hwnd)
        old = g32.SelectObject(dc, self.f_text)
        r = W.RECT(0, 0, self.w - self._px(48), 0)
        u32.DrawTextW(dc, self.error, -1, ctypes.byref(r), DT_WORDBREAK | DT_CALCRECT | DT_NOPREFIX)
        g32.SelectObject(dc, old)
        u32.ReleaseDC(self.hwnd, dc)
        self.err_h = r.bottom
        h = self._top_msg() + self.err_h + self._px(70)
        if h != self.h:
            self.h = h
            u32.SetWindowPos(self.hwnd, None, 0, 0, self.w, self.h, 0x2 | 0x4)   # NOMOVE|NOZORDER

    def _top_msg(self):
        return self._px(64) + len(self.steps) * self._px(32) + self._px(10)

    def _wndproc(self, hwnd, m, wp, lp):
        if m == WM_PAINT:
            self._paint(hwnd)
            return 0
        if m == WM_ERASEBKGND:
            return 1
        if m == WM_TIMER:
            self._spin = (self._spin + 1) % len(SPIN)
            if any(s['state'] == 'run' for s in self.steps):
                u32.InvalidateRect(hwnd, None, False)
            return 0
        if m == WM_APP:
            if wp == 1:
                u32.KillTimer(hwnd, 1)
                self._resize()
                u32.ShowWindow(hwnd, 9)
                u32.SetForegroundWindow(hwnd)
            u32.InvalidateRect(hwnd, None, False)
            return 0
        if m == WM_NCHITTEST:   # окно без рамки двигается за любое место, кроме кнопок
            if self._button_at(lp) is None:
                return 2   # HTCAPTION
            return 1
        if m == WM_SETCURSOR and self._hover is not None:
            u32.SetCursor(u32.LoadCursorW(None, ctypes.c_void_p(32649)))   # IDC_HAND
            return 1
        if m in (WM_MOUSEMOVE, WM_NCMOUSEMOVE):
            b = self._button_at(lp, client=True) if m == WM_MOUSEMOVE else None
            if b != self._hover:
                self._hover = b
                u32.InvalidateRect(hwnd, None, False)
            return 0
        if m == WM_LBUTTONUP:
            b = self._button_at(lp, client=True)
            if b == 'log' and self.log_path:
                try:
                    os.startfile(self.log_path)
                except OSError:
                    pass
            elif b == 'close':
                u32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
            return 0
        if m == WM_KEYDOWN and wp == 0x1B:   # Esc
            u32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
            return 0
        if m == WM_CLOSE:
            self.closed.set()
            u32.DestroyWindow(hwnd)
            return 0
        if m == WM_DESTROY:
            u32.PostQuitMessage(0)
            return 0
        return u32.DefWindowProcW(hwnd, m, wp, lp)

    def _button_at(self, lp, client=False):
        if not self._buttons:
            return None
        x, y = ctypes.c_short(lp & 0xFFFF).value, ctypes.c_short((lp >> 16) & 0xFFFF).value
        if not client:
            p = W.POINT(x, y)
            u32.ScreenToClient(self.hwnd, ctypes.byref(p))
            x, y = p.x, p.y
        for r, bid in self._buttons:
            if r.left <= x < r.right and r.top <= y < r.bottom:
                return bid
        return None

    def _text(self, dc, s, rect, font, color, flags):
        g32.SelectObject(dc, font)
        g32.SetTextColor(dc, self.c[color])
        u32.DrawTextW(dc, s, -1, ctypes.byref(rect), flags | DT_NOPREFIX)

    def _paint(self, hwnd):
        ps = PAINTSTRUCT()
        dc = u32.BeginPaint(hwnd, ctypes.byref(ps))
        with self._lock:
            steps = [dict(s) for s in self.steps]
            msg, error = self.msg, self.error
        P = self._px
        u32.FillRect(dc, ctypes.byref(W.RECT(0, 0, self.w, self.h)), self.brushes['bg'])
        u32.FillRect(dc, ctypes.byref(W.RECT(0, 0, self.w, P(4))), self.brushes['err' if error else 'acc'])
        g32.SetBkMode(dc, 1)   # TRANSPARENT
        title = 'Skvoz не запустился' if error else self.title
        self._text(dc, title, W.RECT(P(24), P(20), self.w - P(24), P(52)), self.f_title, 'fg', DT_SINGLELINE | DT_VCENTER)
        y = P(64)
        for s in steps:
            st = s['state']
            mark = SPIN[self._spin] if st == 'run' else STEP_MARK.get(st, '○')
            color = {'run': 'acc', 'done': 'ok', 'fail': 'err'}.get(st, 'dim')
            self._text(dc, mark, W.RECT(P(24), y, P(48), y + P(28)), self.f_mark, color, DT_SINGLELINE | DT_VCENTER | DT_CENTER)
            name = s['name']
            self._text(dc, name, W.RECT(P(56), y, P(250), y + P(28)), self.f_text,
                       'dim' if st in ('wait', 'skip') else 'fg', DT_SINGLELINE | DT_VCENTER)
            if s['detail']:
                self._text(dc, s['detail'], W.RECT(P(250), y, self.w - P(20), y + P(28)), self.f_small,
                           'err' if st == 'fail' else 'dim', DT_SINGLELINE | DT_VCENTER | DT_END_ELLIPSIS)
            y += P(32)
        y = self._top_msg()
        u32.FillRect(dc, ctypes.byref(W.RECT(P(24), y - P(6), self.w - P(24), y - P(5))), self.brushes['line'])
        self._buttons = []
        if error:
            self._text(dc, error, W.RECT(P(24), y + P(4), self.w - P(24), self.h - P(56)), self.f_text, 'err', DT_WORDBREAK)
            bx = self.w - P(24)
            for bid, label in (('close', 'Закрыть'), ('log', 'Журнал')):
                if bid == 'log' and not (self.log_path and os.path.exists(self.log_path)):
                    continue
                r = W.RECT(bx - P(104), self.h - P(48), bx, self.h - P(16))
                pen = g32.CreatePen(0, 1, self.c['line'])
                op = g32.SelectObject(dc, pen)
                ob = g32.SelectObject(dc, self.brushes['btnh' if self._hover == bid else 'btn'])
                g32.RoundRect(dc, r.left, r.top, r.right, r.bottom, P(8), P(8))
                g32.SelectObject(dc, ob)
                g32.SelectObject(dc, op)
                g32.DeleteObject(pen)
                self._text(dc, label, W.RECT(r.left, r.top, r.right, r.bottom), self.f_text, 'fg',
                           DT_SINGLELINE | DT_VCENTER | DT_CENTER)
                self._buttons.append((r, bid))
                bx -= P(116)
        else:
            self._text(dc, msg, W.RECT(P(24), y + P(4), self.w - P(24), self.h - P(10)), self.f_small, 'dim',
                       DT_WORDBREAK | DT_END_ELLIPSIS)
        u32.EndPaint(hwnd, ctypes.byref(ps))
