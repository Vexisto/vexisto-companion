"""Ratings drawn over the cards of Arena's draft screen: where Arena's window is, where its cards are, a window that lets every click through.
Card positions come from 17-buddy, https://github.com/ratek-20/17-buddy, and 24spells Draft Overlay, https://github.com/24spells/draft-overlay,
both under the MIT License, whose notice follows in full as it asks.

MIT License

Copyright (c) 2026 Filippo Favali

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""
import ctypes, os, sys, tkinter as tk
from ctypes import wintypes
WINDOWS = sys.platform == "win32"
CLEAR = "#010203"  # this colour is transparent
# cards per row, then left, top, step right, step down, width, height as shares of a 16:9 window
BOTTOM = (8, 0.1711, 0.1624, 0.0834, 0.1843, 0.0706, 0.1770)  # Arena's horizontal deck view, deck under the pack
RIGHT = (5, 0.1439, 0.1697, 0.10209, 0.24815, 0.0934, 0.2309)  # deck list on the right
NARROW = (5, 174.528, 212.7885, 196.992, 268.9736, 184.896, 261.378)  # deck on the right in a 1728 x 1117 window

def card_boxes(count, width, height, bottom=True):
    """(left, top, width, height) of every card of the pack, in pixels inside Arena's window."""
    if bottom or width / height >= 1.7:
        columns, left, top, right, down, w, h = BOTTOM if bottom else RIGHT
        wide, tall = height * 16 / 9, height  # Arena sizes the cards by the height, centred: checked on a real 16:10 screen
        x, y = (width - wide) / 2, 0
        left, right, w, top, down, h = left * wide, right * wide, w * wide, top * tall, down * tall, h * tall
    else:
        columns, left, top, right, down, w, h = NARROW
        scale = min(width / 1728, height / 1117)
        x, y = (width - 1728 * scale) / 2, (height - 1117 * scale) / 2
        left, top, right, down, w, h = (v * scale for v in (left, top, right, down, w, h))
    return [(x + left + i % columns * right, y + top + i // columns * down, w, h) for i in range(count)]

if WINDOWS:
    user = ctypes.WinDLL("user32")
    user.FindWindowW.restype = user.GetForegroundWindow.restype = user.GetAncestor.restype = wintypes.HWND
    user.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    user.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user.WindowFromPoint.restype = wintypes.HWND
    user.WindowFromPoint.argtypes = [wintypes.POINT]
    user.IsIconic.argtypes = user.IsWindowVisible.argtypes = [wintypes.HWND]
    user.SetLayeredWindowAttributes.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_ubyte, wintypes.DWORD]
    user.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user.MonitorFromPoint.restype = wintypes.HANDLE
    user.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
    user.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
    user.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND] + [ctypes.c_int] * 4 + [wintypes.UINT]
    user.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    user.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
    user.GetAsyncKeyState.argtypes, user.GetAsyncKeyState.restype = [ctypes.c_int], ctypes.c_short

def moved(boxes, fix, height):
    """The player's own alignment: shift (shares of the window height) and stretch, both from the first card."""
    if not fix or not boxes:
        return boxes
    dx, dy, sx, sy = fix
    x0, y0 = boxes[0][:2]
    return [(x0 + dx * height + (x - x0) * sx, y0 + dy * height + (y - y0) * sy, w * sx, h * sy) for x, y, w, h in boxes]

def taskbar_button(window):
    """Windows leaves windows without a title bar out of the taskbar: ask for the button, or the reduced window can get lost."""
    if WINDOWS:
        handle = user.GetAncestor(window.winfo_id(), 2)
        user.ShowWindow(handle, 0)
        user.SetWindowLongW(handle, -20, user.GetWindowLongW(handle, -20) & ~0x80 | 0x40000)
        user.ShowWindow(handle, 8)

def keep_on_top(window):
    """Tk does not repeat its own -topmost request, and Windows can drop it when the title bar goes away: check the window itself."""
    if WINDOWS and window.winfo_viewable():
        handle = user.GetAncestor(window.winfo_id(), 2)
        if not user.GetWindowLongW(handle, -20) & 8:
            user.SetWindowPos(handle, wintypes.HWND(-1), 0, 0, 0, 0, 0x13)  # always on top; same place and size, not activated

def mouse_down():
    """A mouse button is held (either one: they can be swapped)."""
    return WINDOWS and any(user.GetAsyncKeyState(key) & 0x8000 for key in (1, 2))

def frame_rect(window):
    """(left, top, right, bottom) of what is seen of a window, title bar included, without Windows' invisible resize border."""
    if not WINDOWS:
        x, y = window.winfo_rootx(), window.winfo_rooty()
        return x, y, x + window.winfo_width(), y + window.winfo_height()
    handle, outer, seen = user.GetAncestor(window.winfo_id(), 2), wintypes.RECT(), wintypes.RECT()
    user.GetWindowRect(handle, ctypes.byref(outer))
    rect = [outer.left, outer.top, outer.right, outer.bottom]
    try:
        if not ctypes.windll.dwmapi.DwmGetWindowAttribute(wintypes.HWND(handle), 9, ctypes.byref(seen), ctypes.sizeof(seen)):
            edges = [seen.left, seen.top, seen.right, seen.bottom]
            if all(abs(a - b) <= 24 for a, b in zip(edges, rect)):  # more than that: another screen scale, numbers not comparable
                return tuple(edges)
    except (AttributeError, OSError):
        pass
    return tuple(rect)

def move_frame(window, dx, dy):
    """Moves a window by that much, same size, not activated."""
    if not WINDOWS:
        x, y = tk.Wm.geometry(window).split("+")[1:3]
        tk.Wm.geometry(window, f"+{int(x) + dx}+{int(y) + dy}")
        return
    handle, outer = user.GetAncestor(window.winfo_id(), 2), wintypes.RECT()
    user.GetWindowRect(handle, ctypes.byref(outer))
    user.SetWindowPos(handle, None, outer.left + dx, outer.top + dy, 0, 0, 0x15)

class Monitor(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("whole", wintypes.RECT), ("work", wintypes.RECT), ("flags", wintypes.DWORD)]

def free_area(x, y):
    """(left, top, right, bottom) of the monitor at that point, without the taskbar."""
    if not WINDOWS:
        return None
    monitor = Monitor(size=ctypes.sizeof(Monitor))
    if not user.GetMonitorInfoW(user.MonitorFromPoint(wintypes.POINT(x, y), 2), ctypes.byref(monitor)):
        return None
    return monitor.work.left, monitor.work.top, monitor.work.right, monitor.work.bottom

def arena_minimised():
    window = user.FindWindowW("UnityWndClass", "MTGA") if WINDOWS else None
    return bool(window and user.IsIconic(window))

def arena_window():
    """(x, y, width, height, in front) of Arena's window, without its title bar; None if it is closed or minimised."""
    if not WINDOWS:
        return None
    window = user.FindWindowW("UnityWndClass", "MTGA")
    if not window or user.IsIconic(window):
        return None
    size, corner, owner = wintypes.RECT(), wintypes.POINT(), wintypes.DWORD()
    if not user.GetClientRect(window, ctypes.byref(size)) or not user.ClientToScreen(window, ctypes.byref(corner)) or size.right < 300 or size.bottom < 200:
        return None
    seen = 0
    for across in (0.2, 0.4, 0.6, 0.8):  # what lies on the cards now, whatever window is active; click-through overlays do not count
        for down in (0.25, 0.42):
            top = user.GetAncestor(user.WindowFromPoint(wintypes.POINT(corner.x + int(across * size.right), corner.y + int(down * size.bottom))), 2)
            user.GetWindowThreadProcessId(top, ctypes.byref(owner))
            seen += top == window or owner.value == os.getpid() or bool(user.GetWindowLongW(top, -20) & 0x80000)
    free = seen >= 4
    return corner.x, corner.y, size.right, size.bottom, free

class Plates:
    """One transparent window as large as Arena's, with a small number on each card."""
    def __init__(self, root):
        self.window = tk.Toplevel(root)
        self.window.withdraw()
        self.window.overrideredirect(True)
        self.window.attributes("-topmost", True)
        self.canvas = tk.Canvas(self.window, bg=CLEAR, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        if WINDOWS:
            self.window.attributes("-transparentcolor", CLEAR)
        self.drawn, self.boxes, self.shown = None, [], False
        self.aligning, self.fix, self.under = False, None, ()
        self.canvas.bind("<Button-1>", self.press)
        self.canvas.bind("<B1-Motion>", self.drag)

    def draw(self, place, labels, bottom, fix=None, tag=True):
        """labels: (text, background, text colour, suggested) for every card of the pack in Arena's order; None = no number. tag: the small SUGGESTED label on the bottom edge."""
        self.fix = tuple(fix) if fix else (0, 0, 1, 1)
        state = (tuple(place[:4]), tuple(labels), bottom, self.fix, self.aligning, tag)
        if state == self.drawn:
            return
        x, y, width, height = place[:4]
        self.drawn, self.plain = state, card_boxes(len(labels), width, height, bottom)
        self.boxes = moved(self.plain, self.fix, height)
        self.window.geometry(f"{width}x{height}{x:+d}{y:+d}")
        self.canvas.delete("all")
        self.under = ()
        for i, ((left, top, w, h), label) in enumerate(zip(self.boxes, labels)):
            if label:
                text, back, fore, best = label
                if best:  # the suggested card
                    edge = max(2, round(0.03 * w))
                    self.canvas.create_rectangle(left, top, left + w, top + h, outline="#ffd54a", width=edge, tags=f"card{i}")
                    if tag:  # small and on the bottom edge: the top edge and the middle stay free for Arena's own marks
                        size = max(8, round(0.075 * w))
                        self.canvas.create_rectangle(left + 0.23 * w, top + h - 0.75 * size, left + 0.77 * w, top + h + 0.75 * size, fill="#ffd54a", outline="#111111", tags=f"card{i}")
                        self.canvas.create_text(left + w / 2, top + h, text="SUGGESTED", fill="#111111", font=("Segoe UI", -size, "bold"), tags=f"card{i}")
                x1, x2, y1 = left + 0.63 * w, left + 0.98 * w, top + 0.10 * h
                y2 = y1 + 0.2 * w
                self.canvas.create_rectangle(x1, y1, x2, y2, fill=back, outline="#111111", tags=f"card{i}")
                self.canvas.create_text((x1 + x2) / 2, (y1 + y2) / 2, text=text, fill=fore, font=("Segoe UI", -max(9, round(0.135 * w)), "bold"), tags=f"card{i}")

        if self.aligning:
            for i, (left, top, w, h) in enumerate(self.boxes):
                self.canvas.create_rectangle(left, top, left + w, top + h, outline="#ff4fd8", width=3)
                if i in (0, len(self.boxes) - 1):
                    size = 0.22 * w
                    self.canvas.create_rectangle(left + w / 2 - size, top + h / 2 - size, left + w / 2 + size, top + h / 2 + size, fill="#ff4fd8")
                    self.canvas.create_text(left + w / 2, top + h / 2, text="1" if i == 0 else "2", font=("Segoe UI", -round(size * 1.3), "bold"))

    def press(self, event):
        """Alignment: 1 on the first card moves everything, 2 on the last card stretches."""
        self.held = None
        for i in (len(self.boxes) - 1, 0):
            left, top, w, h = self.boxes[i]
            if left <= event.x <= left + w and top <= event.y <= top + h:
                self.held = i, event.x - left, event.y - top

    def drag(self, event):
        if not self.aligning or not self.held:
            return
        i, gx, gy = self.held
        (x0, y0), (x, y) = self.plain[0][:2], self.plain[i][:2]
        height = self.drawn[0][3]
        dx, dy, sx, sy = self.fix
        if i == 0:
            dx, dy = (event.x - gx - x0) / height, (event.y - gy - y0) / height
        else:
            sx = max(0.5, min(2, (event.x - gx - x0 - dx * height) / (x - x0))) if x - x0 > 1 else sx
            sy = max(0.5, min(2, (event.y - gy - y0 - dy * height) / (y - y0))) if y - y0 > 1 else sx
        self.changed((round(dx, 5), round(dy, 5), round(sx, 5), round(sy, 5)))

    def align(self, on):
        """Alignment on: the window takes the mouse; off: every click goes to Arena again."""
        self.aligning, self.shown = on, False

    def show(self, on):
        if on == self.shown:
            return
        self.shown = on
        if not on:
            self.window.withdraw()
            return
        self.window.deiconify()
        self.window.attributes("-topmost", True)
        self.window.update_idletasks()
        self.styles()

    def styles(self):
        """Clicks go through to Arena, no taskbar button, never the active window, one colour transparent.
        Tk can rebuild the window at any time (it does when the program starts) and forget all this: then the numbers are invisible. Called again and again."""
        if not WINDOWS or not self.shown:
            return
        window = user.GetAncestor(self.window.winfo_id(), 2)
        now = user.GetWindowLongW(window, -20)
        style = now | 0x80000 | 0x80 | 0x08000000
        style = style & ~0x20 if self.aligning else style | 0x20
        if style != now:
            user.SetWindowLongW(window, -20, style)
        user.SetLayeredWindowAttributes(window, int(CLEAR[5:7] + CLEAR[3:5] + CLEAR[1:3], 16), 255, 1)
        if not user.IsWindowVisible(window):
            user.ShowWindow(window, 8)

    def clear_zoom(self, keep_all):
        """Arena enlarges the card under the pointer beside it, about 3.5 cards wide (right if there is room, else left): only the numbers there step aside."""
        card, under = None if keep_all or self.aligning else self.hovered(), ()
        if card:
            left, _, w, _ = card
            start = left + w if left + 4.5 * w <= self.drawn[0][2] else left - 3.5 * w
            under = tuple(i for i, b in enumerate(self.boxes) if b is not card and b[0] + 0.98 * b[2] > start and b[0] + 0.63 * b[2] < start + 3.5 * w)
        if under != self.under:
            for i in set(self.under) ^ set(under):
                self.canvas.itemconfigure(f"card{i}", state="hidden" if i in under else "normal")
            self.under = under

    def hovered(self):
        """The box of the card under the pointer, or None."""
        if not self.drawn:
            return None
        x, y = self.window.winfo_pointerx() - self.drawn[0][0], self.window.winfo_pointery() - self.drawn[0][1]
        return next((b for b in self.boxes if b[0] <= x <= b[0] + b[2] and b[1] <= y <= b[1] + b[3]), None)

def guess_layout(picture, count):
    """True = deck under the pack, False = deck on the right, None = cannot tell. In the right layout the gaps between cards are plain background."""
    gray = picture.convert("L")
    width, height = gray.size
    noise = {}
    for bottom in (True, False):
        found = []
        for left, top, w, h in card_boxes(count, width, height, bottom):
            half = max(1, round(0.02 * w))
            for x in (left - 0.045 * w, left + 1.045 * w):  # a thin vertical strip on each side of the card
                strip = gray.crop((round(x) - half, round(top + 0.08 * h), round(x) + half + 1, round(top + 0.9 * h)))
                if strip.width and strip.height:
                    values = strip.resize((1, 40)).tobytes()
                    mean = sum(values) / 40
                    found.append((sum((v - mean) ** 2 for v in values) / 40) ** 0.5)
        found.sort()
        noise[bottom] = found[len(found) // 2]
    low = min(noise, key=noise.get)
    return low if noise[low] * 1.6 + 2 < noise[not low] else None

def look(place, count):
    """Looks at Arena's window (in memory, nothing is saved) to tell which layout it uses."""
    try:
        from PIL import ImageGrab
        x, y, w, h = place[:4]
        return guess_layout(ImageGrab.grab((x, y, x + w, y + h), all_screens=True), count)
    except (ImportError, OSError, ValueError):
        return None
