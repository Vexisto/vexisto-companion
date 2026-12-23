"""Icon next to the clock (installed program only). Runs its own message loop in a thread; choices arrive in a queue."""
import ctypes, queue, sys, threading
from ctypes import wintypes

ITEMS = (("open", "Open"), ("switch", "Windows ON / OFF"), ("update", "Check for program update..."), (None, None), ("quit", "Quit"))
MESSAGE, CLOSE = 0x0400 + 1, 0x0010  # WM_USER + 1, WM_CLOSE

class Tray:
    def __init__(self, icon_path, title):
        self.events, self.icon_path, self.title, self.window, self.shown = queue.Queue(), icon_path, title[:127], None, False
        self.ready = threading.Event()
        self.thread = threading.Thread(target=self.run, daemon=True)
        if sys.platform == "win32":
            self.thread.start()
            self.ready.wait(5)

    def run(self):
        try:
            self.loop()
        finally:
            self.ready.set()

    def loop(self):
        user, shell, kernel = (ctypes.WinDLL(n, use_last_error=True) for n in ("user32", "shell32", "kernel32"))
        LRESULT = ctypes.c_ssize_t
        PROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

        class WindowClass(ctypes.Structure):
            _fields_ = [("style", wintypes.UINT), ("proc", PROC), ("cls_extra", ctypes.c_int), ("wnd_extra", ctypes.c_int),
                        ("instance", wintypes.HINSTANCE), ("icon", wintypes.HICON), ("cursor", wintypes.HANDLE),
                        ("background", wintypes.HBRUSH), ("menu", wintypes.LPCWSTR), ("name", wintypes.LPCWSTR)]

        class IconData(ctypes.Structure):
            _fields_ = [("size", wintypes.DWORD), ("window", wintypes.HWND), ("id", wintypes.UINT), ("flags", wintypes.UINT),
                        ("message", wintypes.UINT), ("icon", wintypes.HICON), ("tip", wintypes.WCHAR * 128), ("state", wintypes.DWORD),
                        ("state_mask", wintypes.DWORD), ("info", wintypes.WCHAR * 256), ("version", wintypes.UINT),
                        ("info_title", wintypes.WCHAR * 64), ("info_flags", wintypes.DWORD), ("guid", ctypes.c_byte * 16), ("balloon", wintypes.HICON)]

        def declare(function, result, *arguments):
            function.restype, function.argtypes = result, list(arguments)

        declare(user.DefWindowProcW, LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
        declare(user.CreateWindowExW, wintypes.HWND, wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int, ctypes.c_int,
                ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID)
        declare(user.LoadImageW, wintypes.HANDLE, wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT, ctypes.c_int, ctypes.c_int, wintypes.UINT)
        declare(user.CreatePopupMenu, wintypes.HMENU)
        declare(user.AppendMenuW, wintypes.BOOL, wintypes.HMENU, wintypes.UINT, ctypes.c_size_t, wintypes.LPCWSTR)
        declare(user.TrackPopupMenu, ctypes.c_int, wintypes.HMENU, wintypes.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.LPVOID)
        declare(user.DestroyMenu, wintypes.BOOL, wintypes.HMENU)
        declare(user.SetForegroundWindow, wintypes.BOOL, wintypes.HWND)
        declare(user.PostMessageW, wintypes.BOOL, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
        declare(user.DestroyWindow, wintypes.BOOL, wintypes.HWND)
        declare(user.GetMessageW, wintypes.BOOL, ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT)
        declare(user.DispatchMessageW, LRESULT, ctypes.POINTER(wintypes.MSG))
        declare(kernel.GetModuleHandleW, wintypes.HMODULE, wintypes.LPCWSTR)
        declare(shell.Shell_NotifyIconW, wintypes.BOOL, wintypes.DWORD, ctypes.POINTER(IconData))
        data = IconData(size=ctypes.sizeof(IconData), id=1, flags=7, message=MESSAGE, tip=self.title)  # 7 = message, icon, tip
        data.icon = user.LoadImageW(None, self.icon_path, 1, user.GetSystemMetrics(49), user.GetSystemMetrics(50), 0x10)  # from file
        restarted = user.RegisterWindowMessageW("TaskbarCreated")  # Explorer restarted: the icon must be added again

        def menu(window):
            popup = user.CreatePopupMenu()
            for number, (key, text) in enumerate(ITEMS, 1):
                user.AppendMenuW(popup, 0 if key else 0x800, number, text)
            point = wintypes.POINT()
            user.GetCursorPos(ctypes.byref(point))
            user.SetForegroundWindow(window)  # without this the menu does not close when clicking elsewhere
            chosen = user.TrackPopupMenu(popup, 0x100 | 0x2, point.x, point.y, 0, window, None)  # return the choice, right button too
            user.DestroyMenu(popup)
            if chosen:
                self.events.put(ITEMS[chosen - 1][0])

        def handle(window, message, wparam, lparam):
            if message == MESSAGE:
                if lparam == 0x202:  # left button up
                    self.events.put("open")
                elif lparam == 0x205:  # right button up
                    menu(window)
                return 0
            if message == restarted:
                self.shown = bool(shell.Shell_NotifyIconW(0, ctypes.byref(data)))
                return 0
            if message == CLOSE:
                shell.Shell_NotifyIconW(2, ctypes.byref(data))
                user.DestroyWindow(window)
                return 0
            if message == 0x0002:  # destroyed
                user.PostQuitMessage(0)
                return 0
            return user.DefWindowProcW(window, message, wparam, lparam)

        self.proc = PROC(handle)  # kept alive as long as the window
        kind = WindowClass(proc=self.proc, instance=kernel.GetModuleHandleW(None), name="VexistoCompanionTray")
        user.RegisterClassW(ctypes.byref(kind))
        self.window = user.CreateWindowExW(0, kind.name, self.title, 0, 0, 0, 0, 0, None, None, kind.instance, None)
        if not self.window:
            return
        data.window = self.window
        self.shown = bool(shell.Shell_NotifyIconW(0, ctypes.byref(data)))
        self.post = user.PostMessageW
        self.ready.set()
        message = wintypes.MSG()
        while user.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            user.TranslateMessage(ctypes.byref(message))
            user.DispatchMessageW(ctypes.byref(message))

    def close(self):
        if self.window and self.thread.is_alive():
            self.post(self.window, CLOSE, 0, 0)
            self.thread.join(3)
