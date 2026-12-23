"""Windows helpers: is Arena running, start with Windows, one overlay at a time. They do nothing on other systems."""
import ctypes, os, sys, zlib
from ctypes import wintypes
HERE = os.path.dirname(sys.executable if getattr(sys, "frozen", False) else os.path.abspath(__file__))
SHOW = os.path.join(HERE, "show.flag")  # left by a second start: the running overlay shows itself
FROZEN = getattr(sys, "frozen", False)  # the installed program: its own startup entry, so a script copy keeps its own
RUN, ENTRY = r"Software\Microsoft\Windows\CurrentVersion\Run", "Vexisto Companion (app)" if FROZEN else "Vexisto Companion"
OLD_ENTRY = None if FROZEN else "ALC overlay"  # the name up to build 3
WINDOWS = sys.platform == "win32"

class Entry(ctypes.Structure):
    _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", wintypes.LONG), ("dwFlags", wintypes.DWORD),
                ("szExeFile", wintypes.WCHAR * 260)]

def arena_running():
    """True or False from the names of the running programs; None if that cannot be told."""
    if not WINDOWS:
        return None
    kernel = ctypes.WinDLL("kernel32")
    kernel.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    kernel.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    for name in ("Process32FirstW", "Process32NextW"):
        getattr(kernel, name).argtypes = [ctypes.c_void_p, ctypes.POINTER(Entry)]
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    snapshot = kernel.CreateToolhelp32Snapshot(2, 0)  # 2 = list of processes
    if snapshot in (None, ctypes.c_void_p(-1).value):
        return None
    entry = Entry(dwSize=ctypes.sizeof(Entry))
    found, more = False, kernel.Process32FirstW(snapshot, ctypes.byref(entry))
    while more and not found:
        found = entry.szExeFile.lower() == "mtga.exe"
        more = kernel.Process32NextW(snapshot, ctypes.byref(entry))
    kernel.CloseHandle(snapshot)
    return found

def command():
    script = [] if getattr(sys, "frozen", False) else [os.path.join(HERE, "overlay.pyw")]
    return " ".join(f'"{part}"' for part in [sys.executable] + script) + " --wait"

def set_startup(on):
    """Adds or removes the overlay from this user's startup programs (no administrator rights needed)."""
    if not WINDOWS:
        return
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN) as key:
        if on:
            winreg.SetValueEx(key, ENTRY, 0, winreg.REG_SZ, command())
        for name in filter(None, (OLD_ENTRY,) if on else (ENTRY, OLD_ENTRY)):
            try:
                winreg.DeleteValue(key, name)
            except FileNotFoundError:
                pass

def first_instance():
    """False if this folder's overlay is already open; the mutex lives as long as the program."""
    if not WINDOWS:
        return True
    global mutex
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.restype = ctypes.c_void_p
    kernel.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
    mutex = kernel.CreateMutexW(None, False, f"Vexisto-Companion-{zlib.crc32(HERE.lower().encode())}")
    return ctypes.get_last_error() != 183  # ERROR_ALREADY_EXISTS

def ask_to_show():
    with open(SHOW, "w"):
        pass

def asked_to_show():
    if os.path.exists(SHOW):
        os.remove(SHOW)
        return True
    return False
