"""Card images built from Arena's own files, or else downloaded from Scryfall (cached), and a gallery to show them."""
import json, os, queue, re, threading, time, tkinter as tk, urllib.error, urllib.parse, urllib.request
from tkinter import font as tkfont, ttk
try:
    from PIL import Image, ImageTk
except ImportError:
    Image = None
API = "https://api.scryfall.com/cards/"
GAP = 0.6  # Scryfall allows 2 searches per second; the picture files themselves have no limit
PAUSE = 60  # seconds without calls after a refusal (429) or a network problem
short = lambda name: re.sub(r"[^\w]", "", name.split(" // ")[0].lower())

class Store:
    """Pictures come from the chosen source, or from the other one if it fails; each source has its own files."""
    def __init__(self, folder, local=None, online=True):
        self.local, self.online = local, online  # local: name -> JPEG bytes or None
        self.folder, self.jobs, self.queued, self.version, self.error = folder, queue.LifoQueue(), set(), 0, ""
        self.spare, self.later = set(), []  # (name, online) shown with the other source for now; jobs to try again
        self.links, self.last, self.until = {}, 0, 0  # set code -> {name: picture address}, last API call, end of the pause
        os.makedirs(folder, exist_ok=True)
        threading.Thread(target=self.work, daemon=True).start()

    def path(self, name, online=None):
        online = self.online if online is None else online
        return os.path.join(self.folder, re.sub(r"[^\w]+", "_", name.split(" // ")[0]).strip("_").lower() + (".scryfall.jpg" if online else ".arena.jpg"))

    def want(self, name, code):
        """Path of the saved picture, or None after asking for it."""
        online = self.online
        path = self.path(name, online != ((name, online) in self.spare))
        if os.path.exists(path):
            return path
        if (name, online) not in self.queued and not name.startswith("#"):
            self.queued.add((name, online))
            self.jobs.put((name, code, online))
        return None

    def read(self, address, api=True):
        if api:
            time.sleep(max(0, self.last + GAP - time.time()))
            self.last = time.time()
        request = urllib.request.Request(address, headers={"User-Agent": "VexistoCompanion/1.0", "Accept": "*/*"})
        with urllib.request.urlopen(request, timeout=20) as reply:
            return reply.read()

    def listing(self, code):
        """Picture addresses of a whole set with a few calls, kept on disk for a week."""
        if code in self.links:
            return self.links[code]
        saved, found = os.path.join(self.folder, f"{code}.json"), {}
        if os.path.exists(saved) and time.time() - os.path.getmtime(saved) < 7 * 86400:
            with open(saved, encoding="utf-8") as f:
                found = json.load(f)
        else:
            page = API + "search?" + urllib.parse.urlencode({"q": f"e:{code}", "unique": "cards"})
            try:
                while page:
                    data = json.loads(self.read(page))
                    for card in data["data"]:
                        found.setdefault(short(card["name"]), self.picture(card))
                    page = data.get("next_page")
            except urllib.error.HTTPError as e:
                if e.code != 404:  # 404 = set unknown to Scryfall: look the cards up one by one
                    raise
            with open(saved, "w", encoding="utf-8") as f:
                json.dump(found, f)
        self.links[code] = found
        return found

    @staticmethod
    def picture(card):
        return (card.get("image_uris") or (card.get("card_faces") or [{}])[0].get("image_uris") or {}).get("normal", "")

    def fetch(self, name, code):
        address = self.listing(code).get(short(name)) if code else ""
        if not address:  # not in the set: any printing
            try:
                address = self.picture(json.loads(self.read(API + "named?" + urllib.parse.urlencode({"exact": name.split(" // ")[0]}))))
            except urllib.error.HTTPError as e:
                if e.code != 404:
                    raise
        return self.read(address, api=False) if address else None

    def save(self, name, online, data):
        path = self.path(name, online)
        with open(path + ".part", "wb") as f:
            f.write(data)
        os.replace(path + ".part", path)

    def work(self):
        while True:
            if self.later and time.time() >= self.until:  # the pause is over: try the postponed cards again
                for job in self.later:
                    self.jobs.put(job)
                self.later = []
            try:
                name, code, online = self.jobs.get(timeout=1)
            except queue.Empty:
                continue
            self.error = ""
            for source in (online, not online):
                try:
                    if source and time.time() < self.until:
                        raise OSError("waiting before asking Scryfall again")
                    data = self.fetch(name, code) if source else self.local(name) if self.local else None
                    if data:
                        self.save(name, source, data)
                        (self.spare.discard if source == online else self.spare.add)((name, online))
                        break
                except Exception as e:
                    self.error = f"{name}: {e}"
                    if source and time.time() >= self.until:
                        self.until = time.time() + PAUSE
                    if source and online:
                        self.later.append((name, code, online))
            self.version += 1

class Gallery(ttk.Frame):
    """Groups of cards as images; captions sit under each card so the card itself is never covered."""
    def __init__(self, parent, store, scale):
        super().__init__(parent)
        self.store, self.scale, self.groups, self.photos, self.seen, self.zoom = store, scale, [], {}, 0, None
        self.points = 9  # caption size
        self.canvas = tk.Canvas(self, bg="#1e1f22", highlightthickness=0, yscrollincrement=30)
        bar = ttk.Scrollbar(self, command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda _: self.draw())
        self.canvas.bind("<Button-1>", self.click)
        for event in ("<Enter>", "<Leave>"):
            self.canvas.bind(event, self.wheel)

    def wheel(self, event):
        if event.type == tk.EventType.Enter:
            self.canvas.bind_all("<MouseWheel>", lambda e: self.canvas.yview_scroll(-2 if e.delta > 0 else 2, "units"))
        else:
            self.canvas.unbind_all("<MouseWheel>")

    def show(self, groups):
        """groups: [(title, [(name, set code, caption, border colour or None)])]"""
        if groups != self.groups:
            self.groups, self.zoom = groups, None
            self.canvas.yview_moveto(0)
            self.draw()

    def refresh(self):
        if self.store.version != self.seen and self.winfo_ismapped():
            self.seen = self.store.version
            self.draw()

    def photo(self, path, width):
        if (path, width) not in self.photos:
            try:
                with Image.open(path) as img:
                    small = img.convert("RGB").resize((width, round(width * img.height / img.width)), Image.LANCZOS)
                self.photos[path, width] = ImageTk.PhotoImage(small)
            except OSError:
                return None
        return self.photos[path, width]

    def click(self, event):
        """Click a card to enlarge it, click again to go back."""
        if self.zoom:
            self.zoom = None
        else:
            x, y = self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)
            tags = [t for i in self.canvas.find_overlapping(x, y, x, y) for t in self.canvas.gettags(i)]
            self.zoom = next((self.names[t] for t in tags if t in self.names), None)
        self.draw()

    def draw(self):
        c, self.names = self.canvas, {}
        c.delete("all")
        total = max(c.winfo_width(), 100)
        if Image is None:
            c.create_text(10, 10, anchor="nw", fill="#e6e6e6", width=total - 20,
                          text="Card images need Pillow: run  py -m pip install pillow  and restart the overlay.")
            return
        if self.zoom:
            path = self.store.want(*self.zoom)
            img = path and self.photo(path, min(int(400 * self.scale), total - 16))
            if img:
                c.create_image(total // 2, int(c.canvasy(0)) + 8, anchor="n", image=img)
                c.configure(scrollregion=(0, 0, total, max(c.canvasy(0) + img.height() + 16, c.winfo_height())))
                return
            self.zoom = None
        small = tkfont.Font(family="Segoe UI", size=self.points)
        width, gap, line = int(146 * self.scale), int(8 * self.scale), int(16 * self.scale)
        height, per_row, y = round(width * 680 / 488), max(1, (total - gap) // (width + gap)), gap
        for title, cards in self.groups:
            if title:
                c.create_text(gap, y, anchor="nw", text=title, fill="#9a9da3", font=("Segoe UI", self.points, "bold"))
                y += line + 4
            under = small.metrics("linespace") * max((card[2].count("\n") + 1 for card in cards), default=1) + 6  # room for the captions
            for n, (name, code, caption, border) in enumerate(cards):
                x, top = gap + (n % per_row) * (width + gap), y + (n // per_row) * (height + under + gap)
                tag = f"card{len(self.names)}"
                self.names[tag] = (name, code)
                path = self.store.want(name, code)
                img = path and self.photo(path, width)
                if border:
                    c.create_rectangle(x - 3, top - 3, x + width + 2, top + height + 2, outline=border, width=4)
                if img:
                    c.create_image(x, top, anchor="nw", image=img, tags=tag)
                else:
                    c.create_rectangle(x, top, x + width, top + height, fill="#2b2d31", outline="#404249", tags=tag)
                    c.create_text(x + width // 2, top + height // 2, text=name + "\n\nloading...", width=width - 12,
                                  fill="#e6e6e6", justify="center", tags=tag)
                c.create_text(x + width // 2, top + height + 4, anchor="n", text=caption, fill=border or "#e6e6e6", font=small, width=width + gap - 2, justify="center")
            y += ((len(cards) + per_row - 1) // per_row) * (height + under + gap) + gap
        if self.store.error:
            c.create_text(gap, y, anchor="nw", fill="#ff8080", width=total - 2 * gap, text="Pictures: " + self.store.error)
            y += 3 * line
        c.configure(scrollregion=(0, 0, total, max(y, c.winfo_height())))
