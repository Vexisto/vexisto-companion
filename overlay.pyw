"""Vexisto Companion: reads MTG Arena's Player.log and ranks the current pack with pod and 17lands data."""
import argparse, csv, ctypes, glob, json, os, re, sqlite3, sys, textwrap, threading, time, zlib, tkinter as tk
from tkinter import font as tkfont, ttk, filedialog, messagebox, simpledialog
import advisor, arena_art, collections, images, mulligan, multiprocessing, queue, random, shutil, traceback, updater, winstart, onscreen, selfupdate, userguide, tray

HERE = os.path.dirname(sys.executable if getattr(sys, "frozen", False) else os.path.abspath(__file__))
LOG = os.path.expandvars(r"%USERPROFILE%\AppData\LocalLow\Wizards Of The Coast\MTGA\Player.log")
DB_DIRS = [r"C:\Program Files\Wizards of the Coast\MTGA\MTGA_Data\Downloads\Raw",
           r"C:\Program Files (x86)\Wizards of the Coast\MTGA\MTGA_Data\Downloads\Raw",
           r"C:\Program Files (x86)\Steam\steamapps\common\MTGA\MTGA_Data\Downloads\Raw"]
COPY = ""  # name of the person this copy was made for
APP_NAME = "Vexisto Companion"
OLD_NAME = "ALC overlay"  # the name up to build 3: its data folder is renamed at the first start
EDITION = ""  # keeps the author's data apart from the public copies on the same PC

PERSONAL = ("settings.json", "drafts.json", "my_ratings.json", "images")

def folder_name(name):
    return " - ".join(x for x in (name, EDITION or COPY) if x)

def pointer():
    """Small file that remembers which data folder was chosen; it stays when the program folder is deleted."""
    base = os.environ.get("LOCALAPPDATA") if sys.platform == "win32" else None
    return os.path.join(base, folder_name(APP_NAME), "location.txt") if base else ""

def chosen_data():
    try:
        with open(pointer(), encoding="utf-8") as f:
            folder = f.read().strip()
        return folder if os.path.isdir(folder) else ""
    except OSError:
        return ""

def use_data(folder, source=HERE):
    """Makes `folder` the data folder and brings the player's files there, never over newer ones."""
    os.makedirs(folder, exist_ok=True)
    names = [n for n in os.listdir(source) if n in PERSONAL or n.endswith("_synergy.json") or source != HERE and n.endswith("_cards.csv")] if os.path.isdir(source) else []
    for name in names:
        old, new = os.path.join(source, name), os.path.join(folder, name)
        if not os.path.exists(new):
            (shutil.copytree if os.path.isdir(old) else shutil.copy2)(old, new)
    os.makedirs(os.path.dirname(pointer()), exist_ok=True)
    with open(pointer(), "w", encoding="utf-8") as f:
        f.write(folder)

def move_old_data(base):
    """Data kept under the old name takes the new one; if Windows refuses, it stays where it is and is still used."""
    old, new = (os.path.join(base, folder_name(name)) for name in (OLD_NAME, APP_NAME))
    old_pointer, new_pointer = os.path.join(old, "location.txt"), os.path.join(new, "location.txt")
    if os.path.exists(new_pointer):
        return
    try:
        with open(old_pointer, encoding="utf-8") as f:
            folder = f.read().strip()
    except OSError:
        return
    if not os.path.isdir(folder):
        return
    usual = os.path.normcase(os.path.normpath(folder)) == os.path.normcase(os.path.normpath(old))
    named = os.path.basename(folder) == f"{OLD_NAME} data"
    target = new if usual else os.path.join(os.path.dirname(folder), f"{APP_NAME} data") if named else folder
    if target != folder and not os.path.exists(target):
        try:
            os.rename(folder, target)
            folder = target
        except OSError:
            pass  # a file is open: keep the old place
    os.makedirs(new, exist_ok=True)
    with open(new_pointer, "w", encoding="utf-8") as f:
        f.write(folder)
    if not usual:
        try:
            os.remove(old_pointer)
            os.rmdir(old)
        except OSError:
            pass

def ask_data():
    """First start: where should settings, drafts, pictures and statistics go?"""
    window = tk.Tk()
    window.withdraw()
    window.attributes("-topmost", True)
    usual = os.path.dirname(pointer())
    folder = usual
    if not messagebox.askyesno(APP_NAME, "Settings, drafts, pictures and statistics are kept in a separate folder, so you can delete and unzip the program again.\n\n"
                               f"Use this folder?\n{usual}\n\nNo = choose another one. You can change it later in the gear menu.", parent=window):
        picked = filedialog.askdirectory(parent=window, title=f"Folder for the {APP_NAME} data")
        folder = os.path.join(os.path.normpath(picked), f"{APP_NAME} data") if picked else usual
        if os.path.basename(os.path.normpath(picked or "")) in (f"{APP_NAME} data", f"{OLD_NAME} data"):
            folder = os.path.normpath(picked)
    try:
        use_data(folder)
    except OSError as error:
        messagebox.showwarning(APP_NAME, f"That folder cannot be used ({error}). Using {usual}", parent=window)
        use_data(usual)
    window.destroy()

DATA = chosen_data() or HERE

def newest(name):
    """The most recent copy of a data file: the one in the zip or the one updated on this PC."""
    found = [p for p in (os.path.join(HERE, name), os.path.join(DATA, name)) if os.path.exists(p)]
    return max(found, key=os.path.getmtime, default=os.path.join(DATA, name))

SETTINGS = os.path.join(DATA, "settings.json")
IMAGES = os.path.join(DATA, "images")
DRAFTS = os.path.join(DATA, "drafts.json")  # history of seen drafts
RATINGS = os.path.join(DATA, "my_ratings.json")  # the player's own 0-10 card ratings
COLS = [("card", "Card", 210), ("col", "Col", 40), ("gih", "GIH%", 48), ("pod", "Pods", 44), ("l17", "17L", 40),
        ("stay", "Stay%", 46), ("sw", "Sw%", 40), ("my", "Mine", 48), ("note", "Note", 70)]
# slices of the deck pie, in the order they are drawn: (type number in Arena's database, label, colour); the first match counts
CARD_TYPES = (("5", "Lands", "#b08d57"), ("2", "Creatures", "#6fcf97"), ("4", "Instants", "#4f9cff"), ("10", "Sorceries", "#ff7b6b"),
              ("1", "Artifacts", "#b9c2cf"), ("3", "Enchantments", "#c792ea"), ("8", "Planeswalkers", "#ffd54a"))
FONTS = {"ui": ("Segoe UI", 9, "normal"), "ui bold": ("Segoe UI", 9, "bold"), "text": ("Segoe UI", 10, "normal"),
         "text bold": ("Segoe UI", 10, "bold"), "mono": ("Consolas", 10, "normal")}
TABS = {"Draft": "Draft", "Deck": "Deck suggestion", "Mulligan": "Mulligan", "Missing": "Missing", "Tracker": "Tracker"}
KINDS = [("Creature", "CREATURES"), ("Instant", "INSTANTS"), ("Sorcery", "SORCERIES"), ("Enchantment", "ENCHANTMENTS"),
         ("Artifact", "ARTIFACTS"), ("Planeswalker", "PLANESWALKERS"), ("Battle", "BATTLES"), ("Land", "LANDS"), ("", "OTHER")]
XLSX = {"Card": "card", "Color": "colors", "Copies": "copies", "Pick pods": "pod_pick", "Pick 17lands": "l17_pick",
        "GIH WR %": "gih_wr", "Stay n": "early_takers", "Stay %": "stay_pct", "Switch n": "new_color_takers", "Switch %": "join_pct"}
front = lambda name: re.sub(r"[^\w]", "", name.split(" // ")[0].lower())  # match key: ignore spacing and punctuation
num = lambda v: float(v) if v not in (None, "") else None

# Pick, deck and mulligan advice only in these Arena events; anything else (or unknown) is tournament mode
ALLOWED = re.compile(r"(?!.*[Cc][Uu][Bb][Ee])(QuickDraft|PremierDraft|TradDraft|PickTwoDraft|PickTwoTradDraft)_")  # anything else may be a tournament; a cube is never advised
CUBE = "cube_-_powered"  # the only cube 17Lands data is taken for, so far

DISCLAIMER = ("Vexisto Companion is a free, unofficial tool provided \"as is\", without warranty of any kind (MIT License).\n\n"
              "Running it is your own choice and at your own risk: like any program, it could cause problems on your computer. "
              "Download it only from github.com/Vexisto/vexisto-companion.\n\n"
              "What it does on your PC: it reads Arena's log and card database, writes only in its own data folder, downloads statistics (17Lands), "
              "card pictures (Scryfall), two Python libraries at the first start (Pillow, UnityPy) and, only if you say yes each time, its own updates (GitHub).\n\n"
              "You are responsible for how you use it, including for following the rules of Magic: The Gathering Arena and of any event you play in. "
              "Its numbers and suggestions are statistics and opinions, not guarantees. The author is not liable for any damage, loss, account action "
              "or result that comes from using it.\n\nData: 17Lands public datasets (CC BY 4.0). Card pictures: Scryfall or your own Arena. Unofficial Fan Content permitted under the Fan Content Policy, not approved/endorsed by Wizards; portions of the materials used are property of Wizards of the Coast.\n\nFull licence and credits: LICENSE.txt and THIRD-PARTY-NOTICES.txt, in the program folder or on github.com/Vexisto/vexisto-companion.")

TERMS = 1  # raise it whenever the DISCLAIMER text changes in substance: everybody is then asked to agree again

def agree_dialog(root):
    """The terms with two buttons: True only after "I agree". Closing the window is a no."""
    if messagebox.askyesno.__module__ != "tkinter.messagebox":
        return True  # the automatic tests replace the message boxes: nobody is there to press a button
    answer, win = [False], tk.Toplevel(root)
    win.title(APP_NAME)
    win.configure(bg="#1e1f22", padx=16, pady=12)
    win.attributes("-topmost", True)
    tk.Label(win, bg="#1e1f22", fg="#ffd54a", justify="left", anchor="w", font=("Segoe UI", 10, "bold"), wraplength=560,
             text="Please read: you can use Vexisto Companion only if you agree.").pack(fill="x")
    tk.Label(win, bg="#1e1f22", fg="#e6e6e6", justify="left", anchor="w", font=("Segoe UI", 9), wraplength=560, text=DISCLAIMER).pack(fill="x", pady=(8, 12))
    row = tk.Frame(win, bg="#1e1f22")
    row.pack(fill="x")
    def choose(ok):
        answer[0] = ok
        win.destroy()
    ttk.Button(row, text="I agree", command=lambda: choose(True)).pack(side="right")
    ttk.Button(row, text="I do not agree (close the program)", command=lambda: choose(False)).pack(side="right", padx=8)
    win.protocol("WM_DELETE_WINDOW", lambda: choose(False))
    win.update_idletasks()
    win.geometry(f"+{max(0, (win.winfo_screenwidth() - win.winfo_width()) // 2)}+{max(0, (win.winfo_screenheight() - win.winfo_height()) // 3)}")
    win.grab_set()
    root.wait_window(win)
    return answer[0]

def set_of(event):
    """Code of the set an event is drafted with, as in the names of the data files; empty if the name does not say."""
    if "cube" in event.lower():
        return CUBE
    found = re.match(r"[A-Za-z]+Draft_([A-Za-z0-9]+)_", event)
    return found.group(1).lower() if found else ""
BLOCKED = "Tournament mode: no pick, deck or mulligan advice."
NO_CUBE = "Cube: too many strategies and synergies for reliable advice, so pick, deck and mulligan advice is off. The 17Lands numbers stay."

def why_blocked(event):
    return NO_CUBE if "cube" in event.lower() else BLOCKED

def read_rows(code):
    """Card table from the CSV, or from a newer weekly workbook (sheet 'cards') if openpyxl is installed."""
    path = newest(f"{code}_cards.csv")
    book = os.path.join(HERE, f"ALC {code.upper()} stats.xlsx")
    if os.path.exists(book) and os.path.getmtime(book) > os.path.getmtime(path):
        try:
            from openpyxl import load_workbook
            wb = load_workbook(book, read_only=True)
            if "Cards" in wb.sheetnames:
                it = wb["Cards"].iter_rows(values_only=True)
                head = [XLSX.get(h, h) for h in next(it)]
                return [dict(zip(head, ["" if v is None else str(v) for v in r])) for r in it]
        except ImportError:
            pass
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))

def raw_dir(folder):
    """The card database folder under whatever was picked: the MTGA folder, MTGA_Data, Downloads or Raw."""
    for part in ("", "MTGA_Data/Downloads/Raw", "Downloads/Raw", "Raw", "MTGA/MTGA_Data/Downloads/Raw"):
        path = os.path.normpath(os.path.join(folder, part))
        if glob.glob(os.path.join(glob.escape(path), "Raw_CardDatabase_*.mtga")):
            return path
    return ""

def installed_dir(log):
    """Arena writes its own install folder in the first lines of Player.log."""
    for path in (log, os.path.join(os.path.dirname(log), "Player-prev.log")):
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                found = re.search(r"Mono path\[0\] = '(.+?)/MTGA_Data/Managed'", f.read(4000))
        except OSError:
            continue
        if found and raw_dir(found.group(1)):
            return raw_dir(found.group(1))
    return ""

class Cards:
    def __init__(self, db_dirs):
        self.places, self.focus = {}, ""  # focus: set of the draft on screen, its numbers come first
        self.load_sets()
        files = [f for d in db_dirs for f in glob.glob(os.path.join(glob.escape(d), "Raw_CardDatabase_*.mtga"))]
        self.files, self.cache, self.kinds, self.details = sorted(files, key=os.path.getmtime, reverse=True), {}, {}, {}

    def load_sets(self):
        codes = sorted({os.path.basename(p)[:-len("_cards.csv")] for d in (HERE, DATA) for p in glob.glob(os.path.join(glob.escape(d), "*_cards.csv"))})
        self.sets = {c: {front(r["card"]): r for r in read_rows(c)} for c in codes}  # a new set is just one more CSV
        self.details, self.extra, self.measured = {}, {}, {}
        for code in codes:
            data = load_json(newest(f"{code}_synergy.json"))
            data = data if data.get("v") == 3 else {}
            self.extra[code] = {part: {front(n): v for n, v in data.get(part, {}).items()} for part in ("arch", "play")}
            self.extra[code]["again"] = {front(n): v for n, v in data.get("copies", {}).get("cards", {}).items()}
            self.measured[code] = data
        points = [(num(r.get("pod_pick") or r.get("l17_pick")), num(r.get("gih_wr"))) for d in self.sets.values() for r in d.values()]
        self.line = advisor.trend([p for p in points if None not in p])

    def has_pods(self):
        return any(r.get("pod_pick") for data in self.sets.values() for r in data.values())

    def kind(self, grp):
        """Section of a card from Arena's own database; any creature counts as a creature."""
        if grp not in self.kinds:
            for path in self.files:
                try:
                    db = updater.read_only(path)
                    row = db.execute("SELECT Types FROM Cards WHERE GrpId = ?", (grp,)).fetchone()
                    names = dict(db.execute("SELECT e.Value, l.Loc FROM Enums e JOIN Localizations_enUS l ON e.LocId = l.LocId "
                                            "WHERE e.Type = 'CardType' ORDER BY l.Formatted DESC"))
                    db.close()
                except sqlite3.Error:
                    continue
                if row:
                    types = {names.get(int(v)) for v in re.findall(r"\d+", str(row[0]))}
                    self.kinds[grp] = next((k for k, _ in KINDS if k in types), "")
                    break
        return self.kinds.get(grp, "")

    def instants(self, code):
        """[(name, mana value, coloured symbols)] of the instants and flash cards of a set."""
        found = {}
        for path in self.files:
            try:
                db = updater.read_only(path)
                instant = {str(v) for v, in db.execute("SELECT e.Value FROM Enums e JOIN Localizations_enUS l ON e.LocId = l.LocId WHERE e.Type = 'CardType' AND l.Loc = 'Instant'")}
                flash = {str(i) for i, in db.execute("SELECT LocId FROM Localizations_enUS WHERE Loc = 'Flash'")}
                for grp, types, abilities, cost in db.execute("SELECT GrpId, Types, AbilityIds, OldSchoolManaText FROM Cards WHERE ExpansionCode = ? AND IsToken = 0 AND IsPrimaryCard = 1", (code.upper(),)):
                    if set(re.findall(r"\d+", str(types or ""))) & instant or {part.split(":")[-1] for part in str(abilities or "").split(",")} & flash:
                        found[self.name(grp)] = advisor.symbols(cost or "")
                db.close()
                break
            except sqlite3.Error:
                continue
        return [(name, value, pips) for name, (value, pips) in found.items()]

    def name(self, grp):
        if grp not in self.cache:
            for path in self.files:
                try:
                    db = updater.read_only(path)
                    row = db.execute("SELECT l.Loc FROM Cards c JOIN Localizations_enUS l ON c.TitleId = l.LocId "
                                     "WHERE c.GrpId = ? ORDER BY l.Formatted LIMIT 1", (grp,)).fetchone()
                    db.close()
                except sqlite3.Error:
                    continue
                if row:
                    self.cache[grp] = re.sub(r"<[^>]+>", "", row[0])
                    break
        return self.cache.get(grp, f"#{grp}")

    def info(self, grp):
        """Everything the advisor needs about one card: cost and rules text come from Arena's database."""
        if grp not in self.details:
            cost, text, types = "", "", ""
            for path in self.files:
                try:
                    db = updater.read_only(path)
                    row = db.execute("SELECT OldSchoolManaText, AbilityIds, Types FROM Cards WHERE GrpId = ?", (grp,)).fetchone()
                    if row:
                        cost, types = row[0] or "", str(row[2] or "")
                        for part in str(row[1] or "").split(","):
                            loc = part.split(":")[-1]
                            hit = db.execute("SELECT Loc FROM Localizations_enUS WHERE LocId = ? ORDER BY Formatted LIMIT 1",
                                             (loc,)).fetchone() if loc.isdigit() else None
                            text += re.sub(r"<[^>]+>", "", hit[0]) + " " if hit else ""
                    db.close()
                except sqlite3.Error:
                    continue
                if row:
                    break
            name = self.name(grp)
            d, (value, pips) = self.stats(name), advisor.symbols(cost)
            added = " ".join(re.findall(r"Add ([^.]*)", text))
            gih, pick, copies = num(d.get("gih_wr")), num(d.get("pod_pick") or d.get("l17_pick")), num(d.get("copies"))
            # a land's win rate is mostly that of its deck: value it by how early it is taken
            trust = 0.4 * copies / (copies + 10) if d.get("pod_pick") and copies else 0.25  # few copies in the pods: trust them less
            code = next((c for c in self.by_focus() if front(name) in self.sets[c]), "")
            self.details[grp] = {"name": name, "worth": advisor.worth(gih, pick, 1.0 if self.kind(grp) == "Land" else trust, self.line), "kind": self.kind(grp), "value": value, "pips": pips,
                                 "types": set(types.split(",")),
                                 "gih": num(d.get("gih_wr")), "pod": num(d.get("pod_pick") or d.get("l17_pick")),
                                 "removal": self.kind(grp) != "Land" and advisor.removes(text), "trick": advisor.trick(set(types.split(",")), text),
                                 "interact": self.kind(grp) != "Land" and bool(advisor.REMOVAL.search(text) or advisor.INTERACT.search(text)), "piece": advisor.piece(text), "worlds": "differently named lands" in text,
                                 "basic": name in advisor.NAMES.values(), "fix": advisor.fixing(text),
                                 "set": code, "key": front(name),
                                 "again": self.extra.get(code, {}).get("again", {}).get(front(name), self.measured.get(code, {}).get("copies", {}).get("groups", {}).get(advisor.group_of(self.kind(grp), value))),
                                 "arch": self.extra.get(code, {}).get("arch", {}).get(front(name), {}), "play": self.extra.get(code, {}).get("play", {}).get(front(name), {}),
                                 "makes": set(re.findall(r"\{o([WUBRG])\}", added))
                                 | {c for c, basic in advisor.NAMES.items() if basic == name}}
        return self.details[grp]

    def order(self, grp):
        """Where Arena shows the card in a pack, from the order columns of its own database: rarity, lands last, colour, name."""
        if grp not in self.places:
            self.places[grp] = (9, 0, 0, self.name(grp))
            for path in self.files:
                try:
                    db = updater.read_only(path)
                    row = db.execute("SELECT Order_MythicToCommon, Order_LandLast, Order_ColorOrder, Order_Title FROM Cards WHERE GrpId = ?", (grp,)).fetchone()
                    db.close()
                except sqlite3.Error:
                    continue
                if row:
                    self.places[grp] = tuple(x or 0 for x in row[:3]) + (str(row[3] or ""),)
                    break
        return self.places[grp]

    def by_focus(self):
        """Set codes: the one being looked at, then the ordinary sets, then the cubes (their cards also belong to other sets)."""
        return sorted(self.sets, key=lambda c: (c != self.focus, c.startswith("cube"), c))

    def look_at(self, code):
        if code != self.focus:
            self.focus, self.details = code, {}  # what was worked out with the numbers of another set

    def source(self):
        """One line on where the numbers of the set on screen come from, and how fresh they are."""
        code = self.focus
        if not code:
            return ""
        if code not in self.sets:
            return f"Not enough data for {code.upper()} yet: 17Lands publishes the public data about 3 weeks after a set is released. Until then the cards have no numbers."
        games, path = self.measured.get(code, {}).get("games"), newest(f"{code}_cards.csv")
        day = time.strftime("%d %b %Y", time.localtime(os.path.getmtime(path))).lstrip("0") if os.path.exists(path) else ""
        return "Numbers: 17Lands, GIH% = win rate with the card in hand" + (f" | {code.upper()}: {games:,} games" if games else f" | {code.upper()}") + (f" | data of {day}" if day else "")

    def stats(self, name):
        for code in self.by_focus():
            if front(name) in self.sets[code]:
                return self.sets[code][front(name)]
        return {}

def missing(record, event):
    """For every pack seen again: (pack, first pick, later pick, cards the others took, cards I had taken)."""
    lag = 4 if event.startswith("PickTwo") else 8  # players in the pod: turns before the same pack returns
    found = []
    for (pack, pick), now in sorted(record["packs"].items()):
        first = record["packs"].get((pack, pick - lag))
        if first is None or collections.Counter(now) - collections.Counter(first):  # not the same pack
            continue
        mine = record["picks"].get((pack, pick - lag), [])
        gone = collections.Counter(first) - collections.Counter(now) - collections.Counter(mine)
        found.append((pack, pick - lag, pick, list(gone.elements()), mine))
    return found

def load_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}

class LogReader:
    """Incremental parser; returns True when the pack or the pool changes. Every draft seen is kept in history."""
    def __init__(self, path, history=None):
        self.path, self.pos, self.tail = path, 0, ""
        self.history = history if history is not None else {}
        self.event, self.stamp = "", time.time()
        self.scene, self.before = "", ""  # the screen Arena is on, as written in the log, and the one before
        self.saved_deck = []  # main deck as Arena saved it last time (button Done)
        self.draft_id, self.pack, self.pack_no, self.pick_no = "", [], 0, 0
        self.done = False  # the live draft is over: its pool stays for the deck and the games, but no pack is coming
        self.match = mulligan.MatchReader()
        self.picks, self.pool = {}, []  # picks keyed by (pack, pick), so reading a line twice is harmless

    def drafting(self):
        """Arena is on the draft screen (or the log does not say where it is)."""
        return not self.scene or "Draft" in self.scene and "Queue" not in self.scene

    def start(self, draft_id):
        self.draft_id, self.done = draft_id, False
        record = self.history.setdefault(draft_id, {"event": self.event, "when": self.stamp, "picks": {}, "packs": {}})
        record["event"] = self.event if draft_id == "unknown" else record["event"] or self.event
        self.picks = record["picks"]
        self.refresh_pool()

    def refresh_pool(self):
        self.pool = [i for k in sorted(self.picks) for i in self.picks[k]]

    def check_draft(self, s):
        m = re.search(r'"[Dd]raftId":\s*"([^"]+)"', s)
        if m and m.group(1) != self.draft_id:
            self.pack = []
            self.start(m.group(1))
        return bool(m)

    def place_picks(self, picked, pack_no, pick_no):
        """Quick Draft lists my cards in one row: give each its (pack, pick), or (0, n) if that cannot be told."""
        packs, before = self.history[self.draft_id]["packs"], len(picked) - (pick_no - 1)
        size = before // (pack_no - 1) if pack_no > 1 else 99
        if before == size * (pack_no - 1) or pack_no == 1 and before == 0:
            keys = [(i // size + 1, i % size + 1) for i in range(len(picked))]
            if all(card in packs.get(key, [card]) for key, card in zip(keys, picked)):
                return {key: [card] for key, card in zip(keys, picked)}
        return {(0, i): [card] for i, card in enumerate(picked)}

    def replay(self, path):
        if os.path.exists(path):
            self.stamp = os.path.getmtime(path)
            with open(path, encoding="utf-8", errors="replace") as f:
                for line in f:
                    try:
                        self.read(line)
                    except (ValueError, KeyError, TypeError, AttributeError, IndexError):
                        continue

    def poll(self):
        if not os.path.exists(self.path):
            return False
        if os.path.getsize(self.path) < self.pos:  # Arena restarted and truncated the log
            self.pos, self.tail = 0, ""
        with open(self.path, "rb") as f:
            f.seek(self.pos)
            chunk = f.read()
            self.pos = f.tell()
        lines = (self.tail + chunk.decode("utf-8", "replace")).split("\n")
        self.tail = lines.pop()
        self.stamp = time.time() if self.pos > len(chunk) else os.path.getmtime(self.path)
        changed = False
        for line in lines:
            try:
                changed = self.read(line) or changed
            except (ValueError, KeyError, TypeError, AttributeError, IndexError):  # unexpected log line: skip it
                continue
        return changed

    def read(self, line):
        if '"greToClientEvent"' in line:
            self.match.feed(line)
            return False
        self.match.sideboard(line)
        if "Client.SceneChange" in line:
            found = re.search(r'"toSceneName":\s*"([^"]+)"', line)
            self.before, self.scene = self.scene, found.group(1) if found else ""
            self.match.running = False  # back in the menus
            return False
        s = line.replace("\\", "")
        if "==> EventSetDeck" in s:
            main = re.search(r'"MainDeck":\s*\[(.*?)\]', s)
            if main:
                self.saved_deck = [int(card) for card, copies in re.findall(r'"cardId":\s*(\d+),\s*"quantity":\s*(\d+)', main.group(1)) for _ in range(int(copies))]
            return False
        if "matchGameRoomStateChangedEvent" in s:
            found = re.search(r'"eventId":\s*"([^"]+)"', s)
            self.match.event = found.group(1) if found else ""
            if "MatchGameRoomStateType_MatchCompleted" in s:
                self.match.running = False
        # Arena restarted in the middle of a draft: no EventJoin, but the course list says which ones are open
        opened = set(re.findall(r'"InternalEventName":\s*"([^"]+)",\s*"CurrentModule":\s*"(?:PlayerDraft|BotDraft)"', s))
        if opened and not self.event and len(opened) == 1:  # with several open drafts the event stays unknown
            self.event = opened.pop()
        if "DraftCompleteDraft" in s:
            self.event = ""  # a later draft must announce its own event
            self.done = bool(self.draft_id)
            return self.parse(s) or self.done
        return self.parse(s)

    def parse(self, s):
        def val(key):
            m = re.search(rf'"{key}":\s*"?(\d+)', s)
            return int(m.group(1)) if m else 0
        def ids(key):
            m = re.search(rf'"{key}":\s*(\[[^\]]*\]|"[\d,]*")', s)
            return [int(x) for x in re.findall(r"\d+", m.group(1))] if m else []
        if re.search(r"==> Event_?Join ", s):  # any event: its name need not contain "Draft"
            m = re.search(r'"EventName":\s*"([^"]+)"', s)
            self.event = m.group(1) if m else ""
            if "Draft" in self.event:  # joining something else leaves a paused draft as it is
                self.draft_id, self.picks, self.pool, self.pack, self.done = "", {}, [], [], False
                return True
            return False
        if "MakePick" in s or re.search(r"BotDraft_?DraftPick", s):
            if "==>" not in s:
                return False
            self.check_draft(s)
            picked = [i for i in ids("GrpIds") or ids("CardIds") or [val("GrpId") or val("CardId")] if i]
            key = (val("Pack") or val("PackNumber") + 1, val("Pick") or val("PickNumber") + 1) if '"Pick' in s else (0, len(self.picks))
            self.picks[key] = picked
            self.refresh_pool()
            last = self.history.get(self.draft_id, {}).get("packs", {}).get(key)
            self.done = bool(last) and key[0] >= 3 and len(last) <= len(picked)  # the last cards of the third pack
            self.pack = []
            return True
        for key, pack_key, pick_key, base in (("PackCards", "SelfPack", "SelfPick", 0),
                                              ("CardsInPack", "PackNumber", "PickNumber", 0),
                                              ("DraftPack", "PackNumber", "PickNumber", 1)):
            cards = ids(key)
            if not cards:
                continue
            pack_no, pick_no = val(pack_key) + base, val(pick_key) + base
            if not self.check_draft(s) and (not self.draft_id or (pack_no, pick_no) == (1, 1)):
                new = f"quick-{zlib.crc32(str(cards).encode())}" if (pack_no, pick_no) == (1, 1) else "unknown"
                if new == "unknown":
                    self.history.pop(new, None)  # do not mix it with an older unknown draft
                self.start(new)
            self.pack, self.pack_no, self.pick_no = cards, pack_no, pick_no
            self.history[self.draft_id]["packs"][(pack_no, pick_no)] = cards
            picked = ids("PickedCards")
            if picked:
                self.picks.clear()
                self.picks.update(self.place_picks(picked, pack_no, pick_no))
                self.refresh_pool()
            return True
        return False

def load_history():
    try:
        with open(DRAFTS) as f:
            data = json.load(f)
        return {d: {"event": r["event"], "when": r["when"], "picks": {(a, b): c for a, b, c in r["picks"]},
                    "packs": {(a, b): c for a, b, c in r["packs"]}} for d, r in data.items()}
    except (OSError, ValueError, KeyError):
        return {}

def save_history(history):
    newest = sorted((d for d in history if history[d]["picks"]), key=lambda d: history[d]["when"], reverse=True)[:30]
    with open(DRAFTS, "w") as f:
        json.dump({d: {"event": history[d]["event"], "when": history[d]["when"],
                       **{k: [[a, b, c] for (a, b), c in sorted(history[d][k].items())] for k in ("picks", "packs")}}
                   for d in newest}, f)

def evaluate(cards, pack, pick_no, pool):
    lead = advisor.lead_pair([cards.info(g) for g in pool])
    rows = []
    for grp in pack:
        name = cards.name(grp)
        d = cards.stats(name)
        pod, gih, colors = num(d.get("pod_pick")), num(d.get("gih_wr")), d.get("colors", "")
        notes = []
        usual = pod if pod is not None else num(d.get("l17_pick"))
        if usual is not None and pick_no:
            if pick_no - usual >= 3:
                notes.append("OPEN")
            elif usual >= pick_no + 8:
                notes.append("wheels")
        if d.get("copies") and num(d["copies"]) < 10:
            notes.append("few")
        stay = d.get("stay_pct", "") if (num(d.get("early_takers")) or 0) >= 10 else ""
        switch = d.get("join_pct", "") if (num(d.get("new_color_takers")) or 0) >= 10 else ""
        mine = bool(lead) and colors not in ("", "C") and all(c in lead for c in colors)
        rows.append({"grp": grp, "kind": cards.kind(grp), "card": name, "col": colors, "gih": gih, "pod": pod, "l17": num(d.get("l17_pick")),
                     "stay": stay, "sw": switch, "note": " ".join(notes), "mine": mine})
    return rows, "".join(c for c in "WUBRG" if c in lead)

DARK = "#1e1f22"

class Rows:
    """Lines of text that are changed in place: nothing is destroyed at a refresh, so the lists do not flicker."""
    def __init__(self, app, box, padx=4):
        self.app, self.box, self.padx, self.rows, self.used = app, box, padx, [], 0

    def begin(self):
        self.used = 0

    def line(self, cells, back=DARK, gap=0, click=None):
        """cells: (text, font, colour, width, side[, background]). Reuses the line that is already in this place."""
        if self.used == len(self.rows):
            row = tk.Frame(self.box, bg=back)
            row.labels, row.last, row.back, row.packed = [], [], back, False
            self.rows.append(row)
        row = self.rows[self.used]
        self.used += 1
        row.card, row.click = None, click
        if [c[4] for c in row.last] != [c[4] for c in cells]:  # another layout: new labels inside the same line
            for label in row.labels:
                label.destroy()
            row.labels, row.last = [], [(None,) * 4 + (c[4],) for c in cells]
            for cell in cells:
                label = tk.Label(row, pady=0, anchor="w" if cell[4] == "left" else "e")
                label.pack(side=cell[4], padx=gap)
                label.bind("<ButtonRelease-1>", lambda _, r=row: r.click and r.click())
                row.labels.append(label)
        for i, (label, cell) in enumerate(zip(row.labels, cells)):
            if row.last[i] != cell:
                text, font, color, width = cell[:4]
                label.config(text=text, font=self.app.fonts[font], fg=color, width=width, bg=cell[5] if len(cell) > 5 else back)
        row.last = list(cells)
        if row.back != back:
            row.config(bg=back)
            row.back = back
        if not row.packed:
            row.pack(fill="x", padx=self.padx)
            row.packed = True
        return row

    def end(self):
        for row in self.rows[self.used:]:
            if row.packed:
                row.pack_forget()
                row.packed, row.card = False, None
        if not self.used:  # an emptied frame keeps its old size unless it is told
            self.box.config(width=1, height=1)

class View:
    """A list with its title line and buttons. It never gets narrower while it is open, so it does not jump at every change."""
    def __init__(self, app, window):
        self.app, self.box = app, tk.Frame(window, bg=DARK)
        self.head = tk.Frame(self.box, bg=DARK)
        self.head.pack(fill="x")
        side = tk.Frame(self.head, bg=DARK)
        side.pack(side="left")
        self.canvas = tk.Canvas(self.box, bg=DARK, highlightthickness=0, width=1, height=1)  # a list longer than the rows chosen in the menu scrolls inside it
        self.canvas.pack(fill="both")
        self.inner = tk.Frame(self.canvas, bg=DARK)
        self.item = self.canvas.create_window(0, 0, window=self.inner, anchor="nw")
        self.body = tk.Frame(self.inner, bg=DARK)
        self.body.pack(fill="both")
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self.item, width=e.width))
        window.bind("<MouseWheel>", self.wheel, add="+")  # the wheel anywhere on the window: several lists can share it, only the one on show moves
        self.strut = tk.Frame(self.box, bg=DARK, width=1, height=1)
        self.strut.pack()
        self.parts, self.small = [self.canvas], False
        self.title, self.rows, self.buttons, self.shape = Rows(app, side), Rows(app, self.body), {}, None
        self.line = self.rows.line

    def button(self, key, text, command, side="right", style="TButton", width=2, padx=1):
        if key not in self.buttons:
            self.buttons[key] = ttk.Button(self.head, width=width)
            self.buttons[key].pack(side=side, padx=padx, pady=1)
        button = self.buttons[key]
        button.command = command
        if (text, style) != getattr(button, "last", None):
            button.config(text=text, style=style, command=lambda: button.command())
            button.last = text, style

    def begin(self, title, small, shape=None):
        """small: only the title line stays; the list is put away as it is and comes back as it was. shape: what allows a narrower list."""
        self.small = small
        if (small, shape, self.app.scale) != self.shape:
            self.shape = small, shape, self.app.scale
            self.strut.config(width=1)
        for part in self.parts:
            if small and part.winfo_manager():
                part.pack_forget()
            elif not small and not part.winfo_manager():
                part.pack(fill="both", before=self.strut)
        self.title.begin()
        self.title.line(title)
        self.title.end()
        if not small:
            self.rows.begin()

    def wheel(self, event):
        if self.box.winfo_manager() and not self.small and self.canvas.winfo_height() < self.inner.winfo_reqheight():
            self.canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")

    def end(self):
        if not self.small:
            self.rows.end()
            self.inner.update_idletasks()
            width, height = self.inner.winfo_reqwidth(), self.inner.winfo_reqheight()
            row = next((r.winfo_reqheight() for r in self.rows.rows if r.packed), 18)
            limit = getattr(self.app, "list_rows", None) and self.app.list_rows.get() * row  # 0 = no limit
            self.canvas.config(width=width, height=min(height, limit) if limit else height, scrollregion=(0, 0, width, height), yscrollincrement=3 * row)
            if not limit or height <= limit:
                self.canvas.yview_moveto(0)
        self.box.update_idletasks()
        if self.box.winfo_reqwidth() > int(self.strut.cget("width")):
            self.strut.config(width=self.box.winfo_reqwidth())

def put_rows(tree, rows):
    """Writes [(values, tags)] in a table changing only what is different; the scroll position stays."""
    have = tree.get_children()
    for i, (values, tags) in enumerate(rows):
        if i >= len(have):
            tree.insert("", "end", values=values, tags=tags)
        elif (tuple(map(str, tree.item(have[i], "values"))), tuple(tree.item(have[i], "tags"))) != (tuple(map(str, values)), tuple(tags)):
            tree.item(have[i], values=values, tags=tags)
    if len(have) > len(rows):
        tree.delete(*have[len(rows):])

class Panel:
    """A thin window over Arena with its own title line: drag it anywhere, [-] leaves only that line, [x] turns it off. It moves with Arena."""
    def __init__(self, app, name, spot, saved):
        self.app, self.name, self.spot = app, name, saved.get("spot") or spot
        self.small, self.on = saved.get("small", False), tk.BooleanVar(value=saved.get("on", True))
        self.drawn = None
        self.window = tk.Toplevel(app.root, bg=DARK)
        self.window.withdraw()
        self.view = View(app, self.window)
        self.view.box.pack(fill="both", expand=True)
        self.line = self.view.line
        self.window.overrideredirect(True)
        self.window.attributes("-topmost", True)
        app.draggable(self.window, self.window, self.dropped)

    def data(self):
        return {"spot": list(self.spot), "small": self.small, "on": self.on.get()}

    def dropped(self, _=None):
        if self.app.moving is self.window:
            self.spot = self.app.snap(self.window, self.window.winfo_x(), self.window.winfo_y())[2]
        self.app.root.after_idle(lambda: setattr(self.app, "moving", None) if self.app.moving is self.window else None)

    def update(self, visible, state, title, fill):
        """title: cells of the first line; fill() adds the others."""
        if not visible or not self.on.get():
            if self.window.state() != "withdrawn":
                self.window.withdraw()
            return
        state = (state, self.small, self.app.scale)
        if state != self.drawn:
            self.drawn = state
            view = self.view
            view.button("close", "\u00d7", lambda: (self.on.set(False), self.app.closed_one()))
            view.button("small", "+" if self.small else "\u2013", self.shrink, padx=(6, 1))
            view.begin(title, self.small)
            if not self.small:
                fill()
            view.end()
        if self.app.moving is not self.window:
            self.app.show_at(self.window, self.spot)

    def shrink(self):
        self.small = not self.small
        self.app.draw_slim()

class App:
    """One window with five tabs; remembers its place and can shrink to a single line."""
    def __init__(self, args):
        try:
            with open(SETTINGS) as f:
                saved = json.load(f)
        except (OSError, ValueError):
            saved = {}
        self.folder = saved.get("mtga", "")  # chosen by hand; empty = find it
        found = raw_dir(self.folder) if self.folder else ""
        found = found or installed_dir(args.log)
        self.cards = Cards([args.db_dir] if args.db_dir else [found] if found else DB_DIRS)
        self.log = LogReader(args.log, load_history())
        self.log.replay(os.path.join(os.path.dirname(args.log), "Player-prev.log"))
        self.log.poll()
        save_history(self.log.history)
        self.chosen, self.index, self.drafts, self.advised = None, 0, [], ()  # chosen None = live draft
        if sys.platform == "win32":  # sharp text and correct coordinates on two monitors
            try:
                ctypes.windll.shcore.SetProcessDpiAwareness(1)
            except (AttributeError, OSError):
                pass
        if sys.platform == "win32":  # our own button in the taskbar, not Python's
            try:
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Vexisto.Companion")
            except (AttributeError, OSError):
                pass
        self.root = root = tk.Tk()
        root.report_callback_exception = lambda *_: self.failed()  # errors in buttons and menus: Windows would swallow them
        root.title(APP_NAME + (f" - copy for {COPY}" if COPY else "") + " - data: 17Lands" + (", Limited Level-Ups" if self.cards.has_pods() else ""))
        root.attributes("-topmost", True)
        if sys.platform == "win32":
            try:
                root.iconbitmap(default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "alc.ico"))  # every window
            except tk.TclError:
                pass  # icon file missing: the standard one
        self.dpi = max(1.0, root.winfo_fpixels("1i") / 96)
        self.size = tk.IntVar(value=saved.get("size", 100))
        self.scale = self.dpi * self.size.get() / 100
        self.fonts = {n: tkfont.Font(family=f, size=s, weight=w) for n, (f, s, w) in FONTS.items()}
        self.alpha = tk.DoubleVar(value=saved.get("alpha", 0.92))
        self.sort = tk.StringVar(value=saved.get("order", "arena"))
        self.compact = tk.BooleanVar(value=saved.get("compact", True))
        self.auto = tk.BooleanVar(value=saved.get("shrink", False))
        self.tracked = None
        self.pictures = tk.BooleanVar(value=saved.get("pictures", False))
        self.widths = {"narrow": 500, "compact": 500, "table": 580, "pictures": saved.get("wide", 800), **saved.get("widths", {})}
        self.mode, self.places = "compact", saved.get("places", {})  # places: last position of each separate window
        self.apart = {name: tk.BooleanVar(value=False) for name in TABS}
        self.art = arena_art.ArenaArt(self.cards.files)
        self.real = tk.BooleanVar(value=saved.get("real_cards", True))
        self.store = images.Store(IMAGES, self.art.render, self.real.get())
        self.ratings, self.row_grp = load_json(RATINGS), {}
        self.news, self.updating, self.asked, self.tried = "", False, False, set()
        self.push = tk.BooleanVar(value=saved.get("prefer_splash", False))
        self.copies = tk.BooleanVar(value=saved.get("copies_cost", True))
        self.needs, self.weigh, self.pieces = (tk.BooleanVar(value=saved.get(k, True)) for k in ("pick_needs", "weigh_splash", "pieces"))
        self.why_on = tk.BooleanVar(value=saved.get("slim_why", True))
        self.cols_on = tk.BooleanVar(value=saved.get("track_heads", False))
        self.past_on = tk.BooleanVar(value=saved.get("foe_past", True))  # best of three: the opponent's cards of the earlier games stay listed
        self.side_on, self.side_open = tk.BooleanVar(value=saved.get("track_side", True)), False
        self.strict = tk.BooleanVar(value=saved.get("strict", False))  # tournament mode by hand, whatever name Arena gives the event
        self.list_rows = tk.IntVar(value=saved.get("list_rows", 24))  # longest Slim list in rows, then the mouse wheel scrolls it; 0 = no limit
        self.slim_why = ""
        advisor.COPIES, advisor.NEEDS, advisor.SPLASH, advisor.PIECES = self.copies.get(), self.needs.get(), self.weigh.get(), self.pieces.get()
        self.autoupdate = tk.BooleanVar(value=saved.get("autoupdate", True))
        self.autocheck = tk.BooleanVar(value=saved.get("autocheck", True))  # newer program: look at the start, then every 3 hours
        self.releases, self.release, self.offered = queue.Queue(), None, 0
        self.next_check, self.picked = time.time() + 5, 0
        self.follow = tk.BooleanVar(value=saved.get("follow_arena", False))
        self.trace, self.traced = getattr(args, "trace", None), None
        self.welcomed = saved.get("welcomed", False)  # the guide was offered once
        self.agreed = saved.get("agreed") == TERMS  # this version of the terms was accepted with the "I agree" button
        self.arena, self.looked = winstart.arena_running(), time.time()
        self.collapsed, self.by_hand, self.full_height = False, False, saved.get("height", 500)
        self.anchors, self.corner, self.moving = saved.get("anchors", {}), None, None  # where each one-line window was left; Arena seen last; window being dragged
        self.line_job = None
        self.full_spot = None  # where the whole main window was before it became one line
        self.docked = set()  # separate windows already watched for docking
        self.small, self.heads = set(), {}  # separate windows reduced to one line, their title lines
        self.slim = tk.BooleanVar(value=saved.get("slim", False))
        self.keep_all = tk.BooleanVar(value=saved.get("keep_all", False))
        self.plates_on = tk.BooleanVar(value=saved.get("plates", True))
        self.tag_on = tk.BooleanVar(value=saved.get("tag", True))
        self.deck_view = tk.StringVar(value=saved.get("deck_view", "auto"))
        self.bottom, self.checked = saved.get("bottom", True), None  # layout found last time; pack already checked, when, how often
        self.fixes = saved.get("fixes", {})  # my alignment of the numbers, one for each Arena layout
        self.slim_place, self.slim_small, self.slim_drawn = saved.get("slim_place"), False, None
        self.deck_on = tk.BooleanVar(value=saved.get("deck_list", True))
        self.deck_place, self.deck_small, self.list_mode = saved.get("deck_place"), False, "pack"
        self.track_on = tk.BooleanVar(value=saved.get("track_list", True))
        self.track_place, self.track_small = saved.get("track_place"), saved.get("track_small", False)
        panels = saved.get("panels", {})
        self.panels = {name: Panel(self, name, spot, panels.get(name, {})) for name, spot in (("opponent", ("arena", 0.60, 0.005)), ("tricks", ("beside", 0.005, 0.24)))}
        self.hover_on, self.hover = tk.BooleanVar(value=saved.get("hover", True)), (None, 0, None)  # card under the pointer, since when, what is on screen
        self.preview = tk.Toplevel(root, bg="#111111")
        self.preview.withdraw()
        self.preview.overrideredirect(True)
        self.preview.attributes("-topmost", True)
        self.preview_label = tk.Label(self.preview, bg="#111111", fg="#e6e6e6", font=self.fonts["ui"], borderwidth=0)
        self.preview_label.pack(padx=2, pady=2)
        self.instants = {}  # set: every instant and card with flash
        self.was_running = False
        self.deck_cache, self.ticked, self.slim_grab = (None, {}), set(), None
        self.slim_window, self.plates = tk.Toplevel(root), onscreen.Plates(root)
        self.plates.changed = self.set_fix
        self.slim_window.withdraw()
        self.slim_window.overrideredirect(True)
        self.slim_window.attributes("-topmost", True)
        self.slim_window.configure(bg=DARK)
        self.views, self.deck_columns = {}, []
        self.draggable(self.slim_window, self.slim_window, self.slim_moved)
        self.style()
        self.build_bar()
        self.body = ttk.Frame(root)
        self.body.pack(fill="both", expand=True)
        self.error = tk.Label(root, bg="#7a1f1f", fg="#ffffff", font=self.fonts["ui"], anchor="w", justify="left", wraplength=450)
        self.error.bind("<Button-1>", lambda _: (self.error.config(text=""), self.error.pack_forget()))  # a click removes the message
        self.pages = {name: tk.Frame(self.body, bg="#1e1f22") for name in TABS}  # plain frames: Windows can turn them into windows
        for name, label in TABS.items():  # title line of a separate window
            head = self.heads[name] = ttk.Frame(self.pages[name])
            title = ttk.Label(head, text=label, font=self.fonts["ui bold"])
            title.pack(side="left", padx=6)
            button = ttk.Button(head, text="\u2013", width=2, command=lambda n=name: self.shrink(n, n not in self.small))
            button.pack(side="right", padx=2, pady=1)
            head.button = button
            for widget in (head, title):
                self.draggable(widget, self.pages[name], lambda _, n=name: self.settle(n))
                widget.bind("<Double-Button-1>", lambda _, n=name: self.shrink(n, n not in self.small))
        self.covers = {name: ttk.Frame(self.pages[name]) for name in TABS}
        for name, cover in self.covers.items():
            note = ttk.Frame(cover)
            note.place(relx=0.5, rely=0.4, anchor="center")
            ttk.Label(note, text="Arena is closed", font=self.fonts["ui bold"]).pack(pady=(0, 6))
            ttk.Label(note, text="Past drafts: choose one in the list above." if name == "Draft" else "Past drafts: choose one in the Draft tab.").pack()
            if name == "Draft":
                ttk.Label(note, text="The list keeps 30 drafts at most: the newest made while this program was installed, plus those still in Arena's log.", foreground="#9a9da3", justify="center", wraplength=int(300 * self.scale)).pack(pady=(8, 0))
        self.build_draft(self.pages["Draft"])
        row, self.build_no, self.build_buttons = ttk.Frame(self.pages["Deck"]), 0, []
        self.pie_on = tk.BooleanVar(value=saved.get("pie", False))  # off until asked: not everybody likes a chart
        row.pack(fill="x", padx=4, pady=(4, 0))
        for n in range(3):
            button = ttk.Button(row, text="-", command=lambda n=n: self.pick_build(n))
            button.pack(side="left", fill="x", expand=True, padx=1)
            self.build_buttons.append(button)
        ttk.Checkbutton(row, text="Chart", style="Toolbutton", variable=self.pie_on, command=self.deck).pack(side="left", padx=(6, 1))
        self.pie = tk.Canvas(self.pages["Deck"], bg="#2b2d31", highlightthickness=0, height=1)
        self.pie.pack(side="bottom", fill="x", padx=4, pady=(0, 4))
        self.deck_text = self.text_page(self.pages["Deck"], self.fonts["text"])
        ttk.Button(self.pages["Mulligan"], text="Sample hand (practice)", command=self.sample).pack(fill="x", padx=6, pady=4)
        self.mull_text = self.text_page(self.pages["Mulligan"], self.fonts["mono"])
        self.build_tracker(self.pages["Tracker"])
        self.miss_text = self.text_page(self.pages["Missing"], self.fonts["text"])
        self.miss_text.tag_configure("title", foreground="#ffd54a", font=self.fonts["text bold"])
        self.miss_text.tag_configure("mine", foreground="#4f9cff")
        self.deck_gallery = images.Gallery(self.pages["Deck"], self.store, self.scale)
        self.hand_gallery = images.Gallery(self.pages["Mulligan"], self.store, self.scale)
        self.tab, self.mull_serial, self.playing = "Draft", self.log.match.serial, self.log.match.playing
        for table in (self.tree, self.track):
            table.bind("<Configure>", lambda e: self.stretch(e.widget))
        self.columns()
        self.switch_view()
        self.place(saved)
        root.protocol("WM_DELETE_WINDOW", self.leave)
        self.tray = None
        if winstart.FROZEN and sys.platform == "win32" or os.environ.get("VEXISTO_TRAY"):
            self.tray = tray.Tray(os.path.join(os.path.dirname(os.path.abspath(__file__)), "alc.ico"), APP_NAME)
            self.tray_job = root.after(200, self.tray_events)
        self.apply_alpha()
        self.list_drafts()
        self.choose(0 if self.log.pack or not self.drafts or self.arena is False else 1)  # Arena closed: Live, which shows nothing of the last session
        self.resize()
        self.open("Draft")
        root.update_idletasks()
        for name in saved.get("apart", []):
            if name in TABS:
                self.apart[name].set(True)
                self.separate(name)
        for name in saved.get("small", []):
            if name in TABS and self.apart[name].get():
                self.shrink(name, True)
        self.tick()
        self.follow_cards()
        if self.slim.get():
            self.collapse(True, True)
        if self.autoupdate.get():
            self.update_data()
        if getattr(args, "wait", False) and not self.arena:
            self.hide()  # started with Windows: wait in the taskbar until Arena opens
        elif self.problems():
            root.after(800, self.check_setup)
        if not self.agreed:
            self.terms_job = root.after(600, self.terms)  # everybody, once for each version of the terms: nothing else is asked or offered before
        elif not self.welcomed and not self.away():
            root.after(1500, self.welcome)
        if self.follow.get():
            self.startup(True)  # the folder or Python may have moved

    def style(self):
        dark, field, text = "#1e1f22", "#2b2d31", "#e6e6e6"
        style = ttk.Style()
        style.theme_use("clam")
        self.root.configure(bg=dark)
        style.configure(".", background=dark, foreground=text, fieldbackground=field, font=self.fonts["ui"],
                        bordercolor=field, lightcolor=field, darkcolor=field)
        for name in ("TButton", "TMenubutton"):
            style.configure(name, background=field, padding=(6, 2))
            style.map(name, background=[("active", "#404249")])
        style.configure("On.TButton", background="#3874c8", foreground="white", padding=(6, 2))
        for name in ("Tab.TButton", "Tab.On.TButton"):
            style.configure(name, padding=(3, 2))
        style.map("On.TButton", background=[("active", "#4a86da")])
        style.configure("Toolbutton", background=field, padding=(6, 2))
        style.map("Toolbutton", background=[("disabled", "#1e1f22"), ("selected", "#3874c8"), ("active", "#404249")], foreground=[("disabled", "#5c5f66")])
        style.configure("Treeview", background=field, fieldbackground=field, foreground=text, borderwidth=0)
        style.configure("Treeview.Heading", font=self.fonts["ui bold"], background=dark, foreground="#9a9da3", relief="flat")
        style.map("Treeview", background=[("selected", "#3874c8")])
        style.map("TCombobox", fieldbackground=[("readonly", field)], foreground=[("readonly", text)])

    def build_bar(self):
        self.head = ttk.Frame(self.root)
        self.head.pack(fill="x")
        bar = ttk.Frame(self.head)
        bar.pack(fill="x", padx=4, pady=3)
        self.switch = ttk.Checkbutton(self.head, style="Toolbutton", variable=self.slim, command=self.all_windows)  # shown when the rest is closed
        self.toggle = ttk.Button(bar, text="\u2013", width=2, command=lambda: self.collapse(not self.collapsed, True))
        self.toggle.pack(side="right")
        self.options = options = ttk.Menubutton(bar, text="\u2699", width=2)
        menu = tk.Menu(options, tearoff=False)
        menu.add_checkbutton(label="Compact columns", variable=self.compact, command=self.columns)
        menu.add_checkbutton(label="Shrink during matches", variable=self.auto)
        menu.add_checkbutton(label="Card images", variable=self.pictures, command=self.switch_view)
        menu.add_radiobutton(label="Pictures: real cards (Scryfall)", value=True, variable=self.real, command=self.source)
        menu.add_radiobutton(label="Pictures: built from Arena's files (no download)", value=False, variable=self.real, command=self.source)
        menu.add_checkbutton(label="Prefer splash (+1 point)", variable=self.push, command=lambda: self.showing("Deck") and self.deck())
        menu.add_checkbutton(label="Tournament mode always on (no pick, deck or mulligan advice)", variable=self.strict, command=self.set_copies)
        menu.add_checkbutton(label="More copies of a card count less", variable=self.copies, command=self.set_copies)
        menu.add_checkbutton(label="Pick: count creatures and answers you already have", variable=self.needs, command=self.set_copies)
        menu.add_checkbutton(label="Pick: weigh a splash by its sources", variable=self.weigh, command=self.set_copies)
        menu.add_checkbutton(label="Sources: count Planet makers as half a source", variable=self.pieces, command=self.set_copies)
        menu.add_command(label="Prepare all card images", command=self.preload)
        menu.add_command(label="Choose MTGA folder...", command=self.choose_folder)
        menu.add_command(label="Check setup", command=self.check_setup)
        menu.add_command(label="Open data folder", command=self.open_data)
        menu.add_command(label="Move data folder...", command=self.move_data)
        menu.add_command(label="Update data from 17Lands", command=lambda: self.update_data(True))
        menu.add_checkbutton(label="Update data automatically", variable=self.autoupdate)
        menu.add_checkbutton(label="Open and close with Arena", variable=self.follow, command=self.set_follow)
        menu.add_command(label="How to use", command=self.how_to)
        menu.add_command(label="Where the numbers come from", command=self.about_numbers)
        menu.add_command(label="Disclaimer and credits", command=self.notice)
        menu.add_command(label="Check for program update...", command=self.program_update)
        menu.add_checkbutton(label="Look for program updates automatically", variable=self.autocheck)
        menu.add_command(label="Quit overlay", command=self.close)
        menu.add_command(label="Export draft", command=self.export)
        menu.add_separator()
        menu.add_radiobutton(label="Pack order, as in Arena", value="arena", variable=self.sort, command=lambda: self.show())
        menu.add_radiobutton(label="Sort by GIH win rate", value="gih", variable=self.sort, command=lambda: self.show())
        menu.add_radiobutton(label="Sort by average pick", value="pod", variable=self.sort, command=lambda: self.show())
        menu.add_radiobutton(label="Sort by my rating", value="my", variable=self.sort, command=lambda: self.show())
        sizes, windows = tk.Menu(menu, tearoff=False), tk.Menu(menu, tearoff=False)
        for percent in (60, 70, 80, 90, 100, 115, 130, 150):
            sizes.add_radiobutton(label=f"{percent}%", value=percent, variable=self.size, command=self.resize)
        for name, label in TABS.items():
            windows.add_checkbutton(label=label, variable=self.apart[name], command=lambda n=name: self.separate(n))
        menu.insert_cascade(0, label="Size", menu=sizes)
        menu.insert_cascade(1, label="Separate windows", menu=windows)
        slim = tk.Menu(menu, tearoff=False)
        slim.add_checkbutton(label="On", variable=self.slim, command=self.set_slim)
        slim.add_checkbutton(label="Ratings on Arena's cards", variable=self.plates_on, command=self.draw_slim)
        slim.add_checkbutton(label="'Suggested' label on the suggested card", variable=self.tag_on, command=self.draw_slim)
        slim.add_checkbutton(label="Reason for the suggestion", variable=self.why_on, command=self.draw_slim)
        slim.add_checkbutton(label="Deck list in Arena's deck builder", variable=self.deck_on, command=self.draw_slim)
        slim.add_checkbutton(label="Tracker during the games", variable=self.track_on, command=self.draw_slim)
        slim.add_checkbutton(label="Column titles in the tracker", variable=self.cols_on, command=self.draw_slim)
        slim.add_checkbutton(label="Sideboard in the tracker", variable=self.side_on, command=self.draw_slim)
        longest = tk.Menu(slim, tearoff=False)
        for rows in (12, 18, 24, 30, 0):
            longest.add_radiobutton(label=f"{rows} rows, then scroll with the mouse wheel" if rows else "No limit", value=rows, variable=self.list_rows, command=self.relist)
        slim.add_cascade(label="Longest list", menu=longest)
        slim.add_checkbutton(label="Opponent's cards during the games", variable=self.panels["opponent"].on, command=self.draw_slim)
        slim.add_checkbutton(label="Best of three: keep the opponent's cards of earlier games", variable=self.past_on, command=self.relist)
        slim.add_checkbutton(label="Instants the opponent could have", variable=self.panels["tricks"].on, command=self.draw_slim)
        slim.add_checkbutton(label="Card preview when pointing at a name", variable=self.hover_on)
        slim.add_checkbutton(label="Keep the numbers over the enlarged card too", variable=self.keep_all, command=self.draw_slim)
        slim.add_separator()
        slim.add_radiobutton(label="Arena layout: recognise it", value="auto", variable=self.deck_view, command=self.draw_slim)
        slim.add_radiobutton(label="Arena layout: deck under the pack (horizontal)", value="bottom", variable=self.deck_view, command=self.draw_slim)
        slim.add_radiobutton(label="Arena layout: deck on the right (vertical)", value="right", variable=self.deck_view, command=self.draw_slim)
        slim.add_separator()
        slim.add_command(label="Align the numbers with the cards...", command=self.align)
        slim.add_command(label="Forget my alignment", command=lambda: (self.fixes.clear(), self.draw_slim()))
        menu.insert_cascade(0, label="Slim view for picks", menu=slim)
        menu.insert_separator(3)
        options["menu"] = self.menu = menu
        options.pack(side="right", padx=2)
        self.fader = ttk.Button(bar, width=5, command=self.opacity)  # shows the value, opens a wide slider
        self.fader.pack(side="right", padx=4)
        self.tabs = ttk.Frame(bar)
        self.tabs.pack(side="left")
        self.tab_buttons = {}
        for name, label in TABS.items():
            self.tab_buttons[name] = ttk.Button(self.tabs, text=label, width=0, style="Tab.TButton", command=lambda n=name: self.open(n))
            self.tab_buttons[name].bind("<Button-3>", lambda _, n=name: (self.apart[n].set(not self.apart[n].get()), self.separate(n)))
            self.tab_buttons[name].pack(side="left", padx=1)
        self.mini = ttk.Label(bar, anchor="w", font=self.fonts["ui bold"], foreground="#ffd54a")
        for widget in (bar, self.mini):  # the whole line can be grabbed
            self.draggable(widget, self.root, lambda _: self.settle("main"))
            widget.bind("<Double-Button-1>", lambda _: self.collapse(False))

    def build_draft(self, page):
        nav = self.draft_nav = ttk.Frame(page)
        nav.pack(fill="x", padx=4)
        ttk.Button(nav, text="Advice", width=7, command=self.advise).pack(side="right")
        ttk.Checkbutton(nav, text="Slim", style="Toolbutton", variable=self.slim, command=self.set_slim).pack(side="right", padx=(0, 6))
        self.image_button = ttk.Checkbutton(nav, text="Images", style="Toolbutton", variable=self.pictures, command=self.switch_view)
        self.image_button.pack(side="right", padx=(0, 6))
        ttk.Button(nav, text="\u25b6", width=2, command=lambda: self.step(1)).pack(side="right", padx=(0, 6))
        ttk.Button(nav, text="\u25c0", width=2, command=lambda: self.step(-1)).pack(side="right", padx=1)
        self.picker = ttk.Combobox(nav, font=self.fonts["ui"], state="readonly", width=10, postcommand=self.list_drafts)
        self.picker.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self.picker.bind("<<ComboboxSelected>>", lambda _: self.choose(self.picker.current()))
        self.status, self.summary, self.hint, self.origin = (ttk.Label(page, anchor="w") for _ in range(4))
        self.status.pack(fill="x", padx=6, pady=(3, 0))
        self.summary.pack(fill="x", padx=6)
        self.origin.config(foreground="#8a8f98")
        self.origin.pack(fill="x", padx=6)
        self.hint.config(foreground="#ffd54a", font=self.fonts["text bold"])
        self.hint.pack(fill="x", padx=6)
        for label in (self.status, self.summary, self.hint, self.origin):
            label.bind("<Configure>", lambda e: e.widget.config(wraplength=e.width))
        self.tree = ttk.Treeview(page, columns=[c[0] for c in COLS], show="headings")
        for key, text, _ in COLS:
            self.tree.heading(key, text=text)
        for tag, back, fore in (("mine", "", "#8fd19e"), ("advised", "#ffd54a", "#111111"),
                                ("taken", "#2f5d9e", "#ffffff"), ("section", "#17181a", "#9a9da3"),
                                ("gone", "#232427", "#9a9da3"), ("own", "#232427", "#6fa8ff")):
            self.tree.tag_configure(tag, background=back, foreground=fore)
        self.tree.bind("<Button-3>", self.rate)
        self.tree.pack(fill="both", expand=True, padx=4, pady=4)
        self.gallery = images.Gallery(page, self.store, self.scale)

    def build_tracker(self, page):
        self.track_info = ttk.Label(page, anchor="w", justify="left")
        self.track_info.pack(fill="x", padx=6, pady=(2, 0))
        cols = (("card", "Card", 180), ("left", "Left", 44), ("hand", "Hand", 48), ("out", "Played", 58), ("draw", "Draw %", 62))
        self.track = ttk.Treeview(page, columns=[c[0] for c in cols], show="headings")
        for key, text, width in cols:
            self.track.heading(key, text=text)
        self.track_cols = cols
        self.track.tag_configure("gone", foreground="#6c6f76")
        self.track.tag_configure("section", background="#17181a", foreground="#9a9da3")
        self.track.pack(fill="both", expand=True, padx=4, pady=4)

    def no_match(self):
        """Why there is nothing to track, or an empty text: only the match being played, and only if it is played with the draft chosen in the Draft tab."""
        match = self.log.match
        if not match.running or not match.deck or self.arena is False:
            return "Not in a game."
        if self.chosen:
            picked = collections.Counter(self.cards.name(g) for g in self.full_pool())
            deck = collections.Counter(self.cards.name(g) for g in match.deck if not self.cards.info(g)["basic"])
            if deck - picked:
                return "The match being played is not with the draft chosen in the Draft tab (choose Live to follow it)."
        return ""

    def tracker(self):
        """Copies left in the library, in hand and already played, with the chance to draw each card next."""
        match = self.log.match
        hand, out, theirs, library = match.snapshot()
        note = self.no_match()
        state = (note, tuple(match.deck), tuple(sorted(hand)), tuple(sorted(out)), tuple(sorted(theirs)), library)
        if state == self.tracked:
            return
        self.tracked = state
        table = []
        if note:
            put_rows(self.track, table)
            self.track_info.config(text=note)
            return
        rows, size, lands = self.left_cards(hand, out, library)
        self.track_info.config(text=f"Library {size} cards | {lands} lands ({lands / max(size, 1):.0%})"
                               f" | hand {len(hand)} | played {len(out)}")
        for land, title in ((False, "SPELLS"), (True, "LANDS")):
            table.append(([title, "", "", "", ""], ("section",)))
            for is_land, value, card, left, copies, in_hand, played in rows:
                if is_land == land:
                    table.append(([card if land else f"{value}  {card}", f"{left}/{copies}", in_hand or "", played or "",
                                   f"{left / max(size, 1):.0%}" if left else ""], () if left else ("gone",)))
        if theirs:
            table.append((["OPPONENT (in sight)", "", "", "", ""], ("section",)))
            for card, copies in sorted(collections.Counter(map(self.cards.name, theirs)).items()):
                table.append(([card, "", "", copies, ""], ()))
        put_rows(self.track, table)

    def left_cards(self, hand, out, library):
        """([(is a land, mana value, card, left, copies, in hand, played)], cards in the library, lands in it)."""
        name, match = self.cards.name, self.log.match
        total, held, used = (collections.Counter(map(name, ids)) for ids in (match.deck, hand, out))
        grp = {name(g): g for g in match.deck}
        lands = left_cards = 0
        rows = []
        for card, copies in total.items():
            info = self.cards.info(grp[card])
            left = max(copies - held[card] - used[card], 0)
            left_cards += left
            lands += left if info["kind"] == "Land" else 0
            rows.append((info["kind"] == "Land", info["value"], card, left, copies, held[card], used[card]))
        return sorted(rows), library or left_cards, lands

    def text_page(self, page, font):
        text = tk.Text(page, wrap="word", font=font, bg="#2b2d31", fg="#e6e6e6", relief="flat", padx=8, pady=6)
        text.pack(fill="both", expand=True, padx=4, pady=4)
        return text

    def columns(self):
        shown = ("card", "col", "gih", "pod", "my", "note") if self.compact.get() else tuple(c[0] for c in COLS)
        if not self.cards.has_pods():
            shown = tuple(dict.fromkeys("l17" if c == "pod" else c for c in shown if c not in ("stay", "sw")))
        self.tree["displaycolumns"] = shown
        for table, cols in ((self.tree, COLS), (self.track, self.track_cols)):
            for key, _, width in cols:
                if table is self.tree and self.compact.get() and key == "card":
                    width = 170
                table.column(key, width=int(width * self.scale), minwidth=int(30 * self.scale), stretch=key == "card",
                             anchor="w" if key in ("card", "note") else "center")
            self.stretch(table)
        self.mode = "narrow" if self.tab in ("Tracker", "Missing") else "pictures" if self.pics() else "compact" if self.compact.get() else "table"
        self.width = int(self.widths[self.mode] * self.scale)
        if self.root.winfo_ismapped() and not self.collapsed:
            self.root.geometry(f"{self.width}x{self.root.winfo_height()}")

    def stretch(self, table):
        """The card column takes all the room the others leave."""
        shown = table["displaycolumns"]
        rest = sum(table.column(c, "width") for c in (table["columns"] if "#all" in shown else shown) if c != "card")
        if table.winfo_width() - rest > 120 * self.scale:
            table.column("card", width=table.winfo_width() - rest - 4)

    def pics(self):
        """Pictures only where the cards can still be read; the choice itself is kept for when the size grows again."""
        return self.pictures.get() and self.size.get() >= 80

    def resized(self, event):
        """The player dragged the border: keep that width for this kind of tab."""
        if event.widget is self.root and not self.collapsed and event.width > 200 and self.root.winfo_ismapped():
            self.widths[self.mode], self.width = event.width / self.scale, event.width

    def resize(self):
        """Size menu: text, tables, pictures and windows together."""
        old, self.scale = self.scale, self.dpi * self.size.get() / 100
        height, state = self.root.winfo_height() / old, "normal" if self.size.get() >= 80 else "disabled"
        self.image_button.config(state=state)
        self.menu.entryconfig("Card images", state=state)
        for name, (_, size, _) in FONTS.items():
            self.fonts[name].configure(size=max(5, round(size * self.size.get() / 100)))
        ttk.Style().configure("Treeview", rowheight=self.fonts["ui"].metrics("linespace") + 4)
        for gallery in (self.gallery, self.deck_gallery, self.hand_gallery):
            gallery.scale, gallery.points, gallery.photos = self.scale, max(5, round(9 * self.size.get() / 100)), {}
            gallery.draw()
        if self.collapsed:
            self.one_line(self.root, self.head)
        else:
            self.root.minsize(int(340 * self.scale), 1)
        self.switch_view()
        if self.root.winfo_ismapped() and not self.collapsed:
            self.root.geometry(f"{self.width}x{int(height * self.scale)}")
        if old != self.scale:
            for name in TABS:
                if name in self.small:
                    self.one_line(self.pages[name], self.heads[name])
                elif self.apart[name].get():
                    page = self.pages[name]
                    tk.Wm.geometry(page, f"{int(page.winfo_width() * self.scale / old)}x{int(page.winfo_height() * self.scale / old)}")

    def switch_view(self):
        """Table and text, or card images; the window is wider for images."""
        for table, gallery in ((self.tree, self.gallery), (self.deck_text, self.deck_gallery), (None, self.hand_gallery)):
            gallery.pack_forget()
            if table:
                table.pack_forget()
        if self.pics():
            self.gallery.pack(fill="both", expand=True, padx=4, pady=4)
            self.deck_text.configure(height=9)
            self.deck_text.pack(fill="x", padx=4, pady=4)
            self.deck_gallery.pack(fill="both", expand=True, padx=4, pady=4)
            self.mull_text.configure(height=13)
            self.mull_text.pack_configure(expand=False, fill="x")
            self.hand_gallery.pack(fill="both", expand=True, padx=4, pady=4)
        else:
            self.tree.pack(fill="both", expand=True, padx=4, pady=4)
            self.deck_text.pack(fill="both", expand=True, padx=4, pady=4)
            self.mull_text.pack_configure(expand=True, fill="both")
        self.columns()
        if self.root.winfo_ismapped() and self.pics() and not self.collapsed:
            self.root.geometry(f"{self.width}x{max(self.root.winfo_height(), int(720 * self.scale))}")
            self.root.update_idletasks()  # so that open() below keeps the new height
        if self.root.winfo_ismapped() and not self.collapsed:
            self.open(self.tab)  # redraw the current tab for the new view
        for name in TABS:
            if self.apart[name].get():
                self.fill(name)

    def code(self, name):
        return next((c for c, data in self.cards.sets.items() if front(name) in data), "")

    def picture(self, grp, caption="", border=None):
        name = self.cards.name(grp)
        return name, self.code(name), caption, border

    def source(self):
        self.store.online = self.real.get()
        self.store.version += 1  # redraw with the other pictures

    def preload(self):
        for code, data in self.cards.sets.items():
            for row in data.values():
                self.store.want(row["card"], code)

    def on_screen(self, x, y):
        left, top, right, bottom = 0, 0, self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        if sys.platform == "win32":  # all the monitors together
            metric = ctypes.windll.user32.GetSystemMetrics
            left, top = metric(76), metric(77)
            right, bottom = left + metric(78), top + metric(79)
        return left - 50 <= x <= right - 100 and top <= y <= bottom - 80

    def place(self, saved):
        """Last position if it is still on a screen, otherwise the right edge of the main screen."""
        x, y = saved.get("x", self.root.winfo_screenwidth() - self.width - 20), saved.get("y", 80)
        if not self.on_screen(x, y):
            x, y = 40, 80
        self.root.minsize(int(340 * self.scale), 1)
        self.root.geometry(f"{self.width}x{int(self.full_height * self.scale)}+{x}+{y}")
        self.root.bind("<Configure>", self.resized, add="+")
        self.fit(self.root)
        self.dockable(self.root)
        self.root.bind("<Map>", lambda e: self.show_windows(True) if e.widget is self.root and not self.away() else None, add="+")  # clicked in the taskbar

    def separate(self, name):
        """Tab into its own window, where it was last time, or back into the main window."""
        page, button = self.pages[name], self.tab_buttons[name]
        if self.apart[name].get():
            others = [n for n in TABS if n != name and not self.apart[n].get()]
            if not others:  # the main window keeps at least one tab
                self.apart[name].set(False)
                return
            if self.tab == name:
                self.open(others[0])
            page.pack_forget()
            button.pack_forget()
            w, h, x, y = self.places.get(name) or (420, 480, self.root.winfo_x() + 40, self.root.winfo_y() + 60)
            if not self.on_screen(x, y):
                x, y = 60, 100
            self.heads[name].pack(fill="x", before=page.pack_slaves()[0])
            self.root.wm_manage(page)
            tk.Wm.title(page, f"{TABS[name]} - {APP_NAME}")
            tk.Wm.geometry(page, f"{int(w * self.scale)}x{int(h * self.scale)}+{x}+{y}")
            tk.Wm.protocol(page, "WM_DELETE_WINDOW", lambda: (self.apart[name].set(False), self.separate(name)))
            self.apply_alpha()
            self.show_windows(not self.away())
            self.fill(name)
            self.fit(page)
            if name not in self.docked:
                self.docked.add(name)
                self.dockable(page)
        else:
            self.shrink(name, False)
            self.note_place(name)
            self.heads[name].pack_forget()
            self.root.wm_forget(page)
            for other in TABS:  # same order as before
                self.tab_buttons[other].pack_forget()
            for other in TABS:
                if not self.apart[other].get():
                    self.tab_buttons[other].pack(side="left", padx=1)
            self.open(name)

    def note_place(self, name):
        page = self.pages[name]
        if page.winfo_ismapped() and page.winfo_width() > 50:
            size = re.match(r"(\d+)x(\d+)\+(-?\d+)\+(-?\d+)", tk.Wm.geometry(page))
            if size:
                w, h, x, y = map(int, size.groups())
                if name not in self.small or name not in self.places:  # one line: keep the place of the whole window
                    self.places[name] = (round(w / self.scale), round(h / self.scale), x, y)

    def draggable(self, widget, window, done=None):
        """Drag a window without a title bar by one of its parts."""
        def press(event):
            self.grip = event.x_root - window.winfo_x(), event.y_root - window.winfo_y()
        def move(event):
            if tk.Wm.overrideredirect(window):  # with a title bar, that is the handle
                self.moving = window
                x, y, _ = self.snap(window, event.x_root - self.grip[0], event.y_root - self.grip[1])
                tk.Wm.geometry(window, f"+{x}+{y}")
        widget.bind("<Button-1>", press)
        widget.bind("<B1-Motion>", move)
        def release(event):  # quick movements can lose the last steps: go to where the button was released
            if abs(event.x_root - self.grip[0] - window.winfo_x()) + abs(event.y_root - self.grip[1] - window.winfo_y()) > 3:
                move(event)
                self.root.update_idletasks()
            if done:
                done(event)
        widget.bind("<ButtonRelease-1>", release)

    def line_window(self, name):
        """The window of that name if it is one line now."""
        return self.root if name == "main" and self.collapsed else self.pages[name] if name in self.small else None

    def area_of(self, x, y):
        """(kind, left, top, right, bottom): Arena's window if the point is on it, otherwise the monitor of that point without its taskbar."""
        arena = onscreen.arena_window()
        if arena and arena[0] <= x < arena[0] + arena[2] and arena[1] <= y < arena[1] + arena[3]:
            return "arena", arena[0], arena[1], arena[0] + arena[2], arena[1] + arena[3]
        return "screen", *(onscreen.free_area(x, y) or (0, 0, self.root.winfo_screenwidth(), self.root.winfo_screenheight()))

    def snap(self, window, x, y):
        """Near a border (22 pixels) the window sticks to it: (x, y, spot to remember). A spot is
        [arena or screen, left/right/free, share of the width, top/bottom/free, share of the height, a point of that monitor]."""
        w, h, near = window.winfo_width(), window.winfo_height(), int(22 * self.dpi)
        kind, left, top, right, bottom = self.area_of(x + w // 2, y + h // 2)
        across = "left" if x - left < near else "right" if right - w - x < near else "free"
        down = "top" if y - top < near else "bottom" if bottom - h - y < near else "free"
        x = {"left": left, "right": right - w}.get(across, x)
        y = {"top": top, "bottom": bottom - h}.get(down, y)
        return x, y, [kind, across, (x - left) / (right - left), down, (y - top) / (bottom - top), x + w // 2, y + h // 2]

    def fit(self, window, at=None, near=0):
        """A whole window stays inside one monitor (the one of the point `at`, or of its middle), never across two;
        with `near`, a border closer than that takes it (Arena's border if the window lies on Arena)."""
        window.update_idletasks()
        if tk.Wm.state(window) != "normal":
            return
        x, y, right, bottom = onscreen.frame_rect(window)
        w, h = right - x, bottom - y
        px, py = at or (x + w // 2, y + h // 2)
        if near:
            _, left, top, far, low = self.area_of(px, py)
        else:
            left, top, far, low = onscreen.free_area(px, py) or (0, 0, self.root.winfo_screenwidth(), self.root.winfo_screenheight())
        nx = left if x - left < near else far - w if far - right < near else x
        ny = top if y - top < near else low - h if low - bottom < near else y
        nx, ny = max(left, min(nx, far - w)), max(top, min(ny, low - h))
        if (nx, ny) != (x, y):
            onscreen.move_frame(window, nx - x, ny - y)

    def dockable(self, window):
        """A window with its title bar sticks to the borders too: looked at when the player lets go of it."""
        state = {"job": None, "held": False}
        def framed():  # a tab put back into the main window is not a window any more
            try:
                return not tk.Wm.overrideredirect(window)
            except tk.TclError:
                return False
        def check():
            state["job"] = None
            if onscreen.mouse_down():
                state["held"], state["job"] = True, self.root.after(80, check)
            elif state["held"]:
                state["held"] = False
                if framed():
                    self.fit(window, near=int(22 * self.dpi))
        def configured(event):
            if str(event.widget) == str(window) and state["job"] is None and framed():
                state["held"], state["job"] = bool(onscreen.mouse_down()), self.root.after(80, check)
        window.bind("<Configure>", configured, add="+")

    def modern(self, spot, line=False):
        """Places saved by older versions: [kind, x, y]."""
        if len(spot) != 3:
            return spot
        kind, x, y = spot
        if kind == "beside":  # first place of a list: beside the tracker
            return ["arena", "beside", x, "free", y, 0, 0]
        if kind == "arena":
            side = lambda v, low, high: low if v <= 0.001 else high if v >= 0.999 else "free"
            return ["arena", side(x, "left", "right") if line else "free", x * (0.92 if line else 1), side(y, "top", "bottom") if line else "free", y * (0.96 if line else 1), 0, 0]
        left, top, right, bottom = onscreen.free_area(x + 20, y + 10) or (0, 0, self.root.winfo_screenwidth(), self.root.winfo_screenheight())
        return ["screen", "free", (x - left) / (right - left), "free", (y - top) / (bottom - top), x + 20, y + 10]

    def put(self, window, spot, w, h):
        """Moves the window to its spot, whole inside Arena or its monitor. Nothing happens if it is already there."""
        kind, across, x, down, y, px, py = self.modern(spot)
        arena = onscreen.arena_window()
        if kind == "arena" and arena:
            left, top, right, bottom = arena[0], arena[1], arena[0] + arena[2], arena[1] + arena[3]
        elif kind == "arena":  # no Arena to lie over: stay
            if window.winfo_viewable():
                return
            left, top, right, bottom = onscreen.free_area(0, 0) or (0, 0, self.root.winfo_screenwidth(), self.root.winfo_screenheight())
        else:
            left, top, right, bottom = onscreen.free_area(int(px), int(py)) or (0, 0, self.root.winfo_screenwidth(), self.root.winfo_screenheight())
        free = left + x * (right - left) + (262 * self.scale if across == "beside" else 0)
        x = {"left": left, "right": right - w}.get(across, free)
        y = {"top": top, "bottom": bottom - h}.get(down, top + y * (bottom - top))
        x, y = round(max(left, min(x, right - w))), round(max(top, min(y, bottom - h)))
        if (x, y) != (window.winfo_x(), window.winfo_y()) or not window.winfo_viewable():
            tk.Wm.geometry(window, f"+{x}+{y}")

    def settle(self, name):
        """A line was dropped: remember where."""
        window, moved, self.moving = self.line_window(name), self.moving, None
        if window and moved is window:
            self.anchors[name] = self.snap(window, window.winfo_x(), window.winfo_y())[2]
            self.to_anchor(name)

    def to_anchor(self, name):
        """Move a line to the place where it was left; green border = fixed to Arena."""
        window = self.line_window(name)
        if not window or name not in self.anchors or self.moving is window:
            return
        spot = self.anchors[name] = self.modern(self.anchors[name], True)
        color = "#4caf6a" if spot[0] == "arena" else "#ffd54a"
        if str(window.cget("highlightbackground")) != color:
            window.configure(highlightbackground=color, highlightcolor=color)
        window.update_idletasks()
        self.put(window, spot, window.winfo_width(), window.winfo_height())

    def follow_anchor(self):
        """Arena moved or changed size: the lines fixed to it follow."""
        arena = onscreen.arena_window()
        if arena and arena[:4] != self.corner and not self.moving:
            self.corner = arena[:4]
            for name in list(self.anchors):
                if self.modern(self.anchors[name], True)[0] == "arena":
                    self.to_anchor(name)

    def frame(self, window, on):
        """Windows' title bar and border on or off."""
        if bool(tk.Wm.overrideredirect(window)) == on:
            tk.Wm.withdraw(window)
            if sys.platform != "win32":
                self.root.update()  # other systems need a moment
            tk.Wm.overrideredirect(window, not on)
            tk.Wm.deiconify(window)
            tk.Wm.attributes(window, "-topmost", True)
            window.configure(highlightthickness=0 if on else 2, highlightbackground="#ffd54a", highlightcolor="#ffd54a")  # a yellow edge: small, but easy to see
            if not on:
                window.update_idletasks()
                onscreen.taskbar_button(window)
            onscreen.keep_on_top(window)

    def one_line(self, window, line):
        """The window becomes as large as one line."""
        tk.Wm.minsize(window, 1, 1)
        self.root.update_idletasks()
        tk.Wm.geometry(window, f"{max(line.winfo_reqwidth() + 14, int(150 * self.dpi))}x{line.winfo_reqheight() + 10}")  # the margins too, or the + is cut

    def shrink(self, name, small):
        """A separate window becomes one line with its name, or comes back."""
        if small == (name in self.small):
            return
        page = self.pages[name]
        if small:
            self.note_place(name)
            self.small.add(name)
            self.frame(page, False)
            self.one_line(page, self.heads[name])
            self.to_anchor(name)
        else:
            self.small.discard(name)
            self.frame(page, True)
            w, h, x, y = self.places.get(name) or (420, 480, 60, 100)
            tk.Wm.geometry(page, f"{int(w * self.scale)}x{int(h * self.scale)}" + (f"+{x}+{y}" if self.on_screen(x, y) else ""))
            self.fill(name)
            self.fit(page)
        self.heads[name].button.config(text="+" if small else "\u2013")

    def show_windows(self, on):
        """The separate windows follow the main one when it hides or comes back."""
        if on:
            if self.line_job:
                self.root.after_cancel(self.line_job)
            self.line_job = self.root.after(300, self.keep_line)
        for name in TABS:
            if self.apart[name].get():
                (tk.Wm.deiconify if on else tk.Wm.withdraw)(self.pages[name])
                if on:
                    tk.Wm.attributes(self.pages[name], "-topmost", True)

    def keep_line(self):
        """Back from the taskbar: still one line if it was one line."""
        if self.collapsed and self.root.state() == "normal" and not self.root.overrideredirect():
            self.frame(self.root, False)
            self.one_line(self.root, self.head)

    def showing(self, name):
        return self.apart[name].get() or self.tab == name and not self.collapsed

    def open(self, name, quiet=False):
        """quiet: change the tab but leave the window reduced to one line."""
        if self.apart[name].get():
            self.fill(name)
            return
        self.tab = name
        for other, page in self.pages.items():
            if not self.apart[other].get():
                page.pack_forget()
            self.tab_buttons[other].config(style="Tab.On.TButton" if other == name else "Tab.TButton")
        self.pages[name].pack(fill="both", expand=True)
        self.columns()
        if self.collapsed and quiet:
            self.one_line(self.root, self.head)
        elif self.collapsed:
            self.collapse(False)
        self.fill(name)

    def leave_trace(self):
        if self.trace:
            now = {"arena": self.arena, "covered": bool(self.covers["Draft"].place_info()), "past draft": bool(self.chosen), "window": self.root.state(), "tray": bool(self.tray and self.tray.shown)}
            if now != self.traced:
                self.traced = now
                with open(self.trace, "a", encoding="utf-8") as f:
                    f.write(time.strftime("%H:%M:%S ") + json.dumps(now) + "\n")

    def closed_cover(self):
        """With Arena closed the log still holds the last session: Live shows nothing of it, in any tab or separate window. A past draft chosen in the Draft tab is shown as usual."""
        hide = self.arena is False and not self.chosen
        for name, cover in self.covers.items():
            above = self.draft_nav if name == "Draft" else self.heads[name]  # the draft list stays in reach
            top = above.winfo_y() + above.winfo_height() if hide and above.winfo_ismapped() else 0
            if not hide:
                cover.place_forget()
            elif cover.place_info().get("y") != str(top) or not cover.winfo_ismapped():
                cover.place(x=0, y=top, relwidth=1, relheight=1, height=-top)
                cover.lift()

    def fill(self, name):
        """Fresh content for one tab, wherever it is."""
        if name == "Tracker":
            self.tracked = None
        {"Draft": self.show, "Deck": self.deck, "Mulligan": self.mulligan, "Missing": self.gone, "Tracker": self.tracker}[name]()

    def collapse(self, small, by_hand=False):
        if getattr(self, "fade", None):
            self.fade.withdraw()
        if small == self.collapsed:
            return
        self.collapsed, self.by_hand = small, by_hand and small
        line = None if small else (self.root.winfo_rootx() + self.root.winfo_width() // 2, self.root.winfo_rooty() + self.root.winfo_height() // 2)
        if small:
            self.full_height = self.root.winfo_height() / self.scale
            self.error.pack_forget()
            for part in (self.tabs, self.body, self.options, self.fader):
                part.pack_forget()
            self.full_spot = tuple(map(int, re.search(r"\+(-?\d+)\+(-?\d+)$", self.root.geometry()).groups()))
            self.mini.config(text=APP_NAME)
            self.mini.pack(side="left", padx=4)
            self.label_switch()
            self.switch.pack(fill="x", padx=8, pady=(0, 3))
            self.frame(self.root, False)
            self.one_line(self.root, self.head)
            self.to_anchor("main")
        else:
            self.mini.pack_forget()
            self.switch.pack_forget()
            self.options.pack(side="right", padx=2)
            self.fader.pack(side="right", padx=4)
            self.tabs.pack(side="left")
            self.body.pack(fill="both", expand=True)
            if self.error.cget("text"):  # it happened while the window was one line
                self.error.pack(fill="x", padx=6, pady=2, before=self.body)
            self.frame(self.root, True)
            self.root.minsize(int(340 * self.scale), 1)
            x, y = self.full_spot or (40, 80)
            self.root.geometry(f"{self.width}x{int(self.full_height * self.scale)}" + (f"+{x}+{y}" if self.on_screen(x, y) else "+40+80"))
            self.fit(self.root, line)
            self.root.after(150, lambda: None if self.collapsed else self.fit(self.root, line))  # again once the new size is in
            if self.slim.get():  # the whole window is open: this is not the Slim view any more
                self.slim.set(False)
                self.label_switch()
                self.draw_slim()
        self.toggle.config(text="+" if small else "\u2013")

    def opacity(self):
        """Small window under the percentage with a slider wide enough to use."""
        if not getattr(self, "fade", None):
            self.fade = tk.Toplevel(self.root)
            self.fade.withdraw()
            self.fade.overrideredirect(True)
            self.fade.attributes("-topmost", True)
            box = ttk.Frame(self.fade, padding=8, relief="solid", borderwidth=1)
            box.pack()
            ttk.Label(box, text="Opacity").pack(side="left", padx=(0, 8))
            ttk.Scale(box, from_=0.3, to=1.0, variable=self.alpha, length=220, command=lambda _: self.apply_alpha()).pack(side="left")
            self.fade_value = ttk.Label(box, width=5, anchor="e", text=f"{round(self.alpha.get() * 100)}%")
            self.fade_value.pack(side="left")
            self.root.bind_all("<Button-1>", self.fade_away, add="+")
            self.fade.bind("<Escape>", lambda _: self.fade.withdraw())
        if self.fade.winfo_ismapped():
            return self.fade.withdraw()
        self.fade.update_idletasks()
        x = self.fader.winfo_rootx() + self.fader.winfo_width() - self.fade.winfo_reqwidth()
        self.fade.geometry(f"+{x}+{self.fader.winfo_rooty() + self.fader.winfo_height() + 2}")
        self.fade.deiconify()
        self.fade.lift()

    def fade_away(self, event):
        """A click anywhere else in the program closes the opacity slider."""
        if str(event.widget) != str(self.fader) and not str(event.widget).startswith(str(self.fade)):
            self.fade.withdraw()

    def apply_alpha(self):
        text = f"{round(self.alpha.get() * 100)}%"
        self.fader.config(text=text)
        if getattr(self, "fade", None):
            self.fade_value.config(text=text)
            self.fade.attributes("-alpha", max(self.alpha.get(), 0.8))
        self.root.attributes("-alpha", self.alpha.get())
        for window in (self.slim_window, *(p.window for p in self.panels.values())):
            window.attributes("-alpha", self.alpha.get())
        for name in TABS:
            if self.apart[name].get():
                tk.Wm.attributes(self.pages[name], "-alpha", self.alpha.get())

    def label(self, draft_id):
        record = self.log.history[draft_id]
        event = "_".join(record["event"].split("_")[:2]).replace("_", " ") or "Draft"
        return f"{event}  -  {time.strftime('%d %b %H:%M', time.localtime(record['when']))}  ({len(record['picks'])} picks)"

    def list_drafts(self):
        history = self.log.history
        self.drafts = sorted((d for d in history if history[d]["packs"]), key=lambda d: history[d]["when"], reverse=True)
        self.picker["values"] = ["Live"] + [self.label(d) for d in self.drafts]

    def choose(self, position):
        self.chosen = self.drafts[position - 1] if position > 0 else None
        self.picker.current(position)
        self.index = 0
        self.closed_cover()
        self.redraw()
        if self.showing("Missing"):
            self.gone()
        if self.apart["Deck"].get():
            self.deck()

    def step(self, delta):
        if self.chosen:
            self.index = max(0, min(len(self.log.history[self.chosen]["packs"]) - 1, self.index + delta))
            self.redraw()

    def redraw(self):
        self.advised = ()
        self.hint.config(text="")
        self.show()

    def view(self):
        """(pack, pack number, pick number, pool before the pick, cards taken) of what is on screen."""
        waiting = self.waiting()
        if not self.chosen and not waiting:
            return self.log.pack, self.log.pack_no, self.log.pick_no, self.log.pool, []
        record = self.log.history[self.chosen or self.log.draft_id]
        key = waiting or sorted(record["packs"])[self.index]
        pool = [i for k in sorted(record["picks"]) if k < key for i in record["picks"][k]]
        return record["packs"][key], key[0], key[1], pool, record["picks"].get(key, [])

    def waiting(self):
        """Between two packs of the live draft: the key of the last pack, which stays on screen until the next one comes."""
        packs = self.log.history.get(self.log.draft_id, {}).get("packs", {})
        return None if self.chosen or self.log.pack or self.log.done or not self.log.pool or not packs else max(packs)

    def blocked(self):
        """True when the draft on screen is not one of the allowed events."""
        record = self.log.history.get(self.chosen or self.log.draft_id, {})
        return self.strict.get() or not ALLOWED.match(record.get("event") or self.log.event)

    def show(self):
        pack, pack_no, pick_no, pool, taken = self.view()
        self.cards.look_at(set_of(self.log.history.get(self.chosen or self.log.draft_id, {}).get("event") or self.log.event))
        off = bool(pack or pool) and self.blocked()  # tournament mode: stats only
        rows, lead = evaluate(self.cards, pack, pick_no, pool)
        for r in rows:
            r["my"] = self.ratings.get(r["card"])
        self.row_grp = {}
        if off:
            lead, self.advised = "", ()
            self.hint.config(text=why_blocked(self.log.history.get(self.chosen or self.log.draft_id, {}).get("event") or self.log.event))
            for r in rows:
                r["mine"], r["note"] = False, "few" if "few" in r["note"].split() else ""
        elif self.hint.cget("text") in (BLOCKED, NO_CUBE):
            self.hint.config(text="")
        key, usual = self.sort.get(), "pod" if self.cards.has_pods() else "l17"
        key = usual if key == "pod" else key
        if key == "my":
            rows.sort(key=lambda r: (r["my"] is None, -(r["my"] or 0)))
        elif key == "arena":
            rows.sort(key=lambda r: self.cards.order(r["grp"]))
        else:
            rows.sort(key=lambda r: (r[key] is None, -(r[key] or 0) if key == "gih" else (r[key] or 0)))
        if not off and rows and not self.advised:  # always marked, like on Arena's cards
            event = self.log.history.get(self.chosen or self.log.draft_id, {}).get("event") or self.log.event
            ranked = advisor.rank([self.cards.info(g) for g in pack], [self.cards.info(g) for g in pool], pick_no, len(pool), pack_no)
            self.advised = tuple(pack[i] for _, i, _ in ranked[:2 if event.startswith("PickTwo") else 1])
        self.tree.delete(*self.tree.get_children())
        for r in rows:
            item = self.tree.insert("", "end", values=["" if r[c[0]] is None else r[c[0]] for c in COLS],
                             tags=("advised",) if r["grp"] in self.advised else ("taken",) if r["grp"] in taken
                             else ("mine",) if r["mine"] else ())
            self.row_grp[item] = r["grp"]
        first, gone = self.gone_here(pack_no, pick_no, pool) if rows else (0, [])
        if gone:
            self.tree.insert("", "end", values=[f"GONE SINCE PICK {first} ({sum(not r['own'] for r in gone)})"], tags=("section",))
            for r in gone:
                item = self.tree.insert("", "end", values=["" if r[c[0]] is None else r[c[0]] for c in COLS], tags=("own" if r["own"] else "gone",))
                self.row_grp[item] = r["grp"]
        if not self.cards.files:
            text = "MTGA not found: gear menu > Choose MTGA folder"
        elif not os.path.exists(self.log.path):
            text = "Player.log not found"
        elif not rows:
            text = (f"Draft finished ({len(pool)} picks): the deck is in the Deck suggestion tab. To see the picks again, choose the draft in the list above." if pool and self.log.done and not self.chosen
                    else f"Waiting for the next pack ({len(pool)} picks so far)" if pool
                    else "Waiting for a pack (enable Detailed Logs in Arena, then restart Arena)")
        else:
            text = (f"Waiting for the next pack ({len(self.log.pool)} picks so far). Last one: " if self.waiting() else "") + f"Pack {pack_no} pick {pick_no} | " + (f"{len(pool)} picks" if off else f"your colors: {lead or '-'} ({len(pool)} picks)")
            if taken:
                text += " | you took " + ", ".join(self.cards.name(i) for i in taken)
        self.status.config(text=text)
        if self.pics():
            caption = lambda r: "  ".join(x for x in (f"GIH {r['gih']}" if r["gih"] is not None else "",
                                                       f"{'pod' if usual == 'pod' else 'pick'} {r[usual]}" if r[usual] is not None else "") if x) + "\n" + r["note"]
            border = lambda r: ("#ffd54a" if r["grp"] in self.advised else "#4f9cff" if r["grp"] in taken
                                else "#4caf6a" if r["mine"] else None)
            self.gallery.show([("", [self.picture(r["grp"], caption(r), border(r)) for r in rows])]
                              + ([(f"GONE SINCE PICK {first}", [self.picture(r["grp"], caption(r), "#4f9cff" if r["own"] else "#6c6f76") for r in gone])]
                                 if gone else []) if rows else [])
        self.draw_slim(rows, gone, first, lead, pack_no, pick_no, pool, off)
        have = [self.cards.kind(g) for g in pool]
        self.summary.config(text="Pool: " + (", ".join(f"{title.lower()} {have.count(k)}" for k, title in KINDS if k in have) or "-"))
        self.origin.config(text=self.cards.source())

    def set_slim(self):
        """Slim view: numbers on Arena's cards and the small windows; the main window becomes its name and the switch.
        Switching it off leaves just that: the whole window is opened only with [+]."""
        if self.slim.get():
            self.collapse(True, True)
        self.label_switch()
        self.draw_slim()

    def label_switch(self):
        self.switch.config(text="\u25cf  Windows ON" if self.slim.get() else "\u25cb  Windows OFF")

    def all_windows(self):
        """The switch under the name: on brings back every window, also the ones closed with their x."""
        if self.slim.get():
            for wanted in (self.plates_on, self.deck_on, self.track_on, *(p.on for p in self.panels.values())):
                wanted.set(True)
        self.set_slim()

    def closed_one(self):
        """A window was closed with its x: with none of the game windows left, the switch goes off."""
        if not self.track_on.get() and not any(p.on.get() for p in self.panels.values()):
            self.slim.set(False)
            self.set_slim()
        else:
            self.draw_slim()

    def slim_moved(self, _=None):
        """Where I left the list."""
        self.root.after_idle(lambda: setattr(self, "moving", None) if self.moving is self.slim_window else None)
        if self.moving is not self.slim_window:
            return
        spot = self.snap(self.slim_window, self.slim_window.winfo_x(), self.slim_window.winfo_y())[2]
        if self.list_mode == "deck":
            self.deck_place = spot
        elif self.list_mode == "track":
            self.track_place = spot
        else:
            self.slim_place = spot

    def list_place(self):
        return {"deck": self.deck_place or ("arena", 0.20, 0.36), "track": self.track_place or ("arena", 0.005, 0.24)}.get(self.list_mode) or self.slim_place or ("arena", 0.005, 0.17)

    def set_fix(self, fix):
        self.fixes["bottom" if self.bottom else "right"] = list(fix)
        self.draw_slim()

    def align(self, on=True):
        if on and not self.plates.shown:
            messagebox.showinfo(APP_NAME, "Open this during a draft, with Slim view on and Arena showing a pack of at least 9 cards.", parent=self.root)
            return
        self.plates.align(on)
        self.draw_slim()

    def draw_slim(self, *news):
        """Called with fresh rows by show(), without anything when only the options or the windows changed."""
        if news:
            self.slim_news = news
        if self.arena is False or onscreen.arena_minimised():  # nothing to lie over: only the line that opens the whole window stays
            self.why_hidden = "Arena is closed or minimised"
            self.plates.show(False)
            self.draw_foe(False)
            self.slim_window.withdraw()
            self.slim_drawn = None
            return
        deck = self.building()
        mode = "deck" if deck else "track" if self.slim.get() and self.track_on.get() and not self.away() and not self.no_match() else "pack"
        if mode != self.list_mode:  # another list, another place
            self.list_mode, self.slim_drawn = mode, None
            self.slim_window.withdraw()
        self.draw_foe(self.slim.get() and not self.away() and not self.no_match())
        if mode == "track" and self.log.match.between:  # sideboarding: the numbers are those of the game that is over
            self.plates.show(False)
            self.why_hidden = "between two games"
            self.slim_window.withdraw()
            self.slim_drawn = None
            return
        if mode == "track":
            self.plates.show(False)
            self.why_hidden = "game being played"
            self.draw_track()
            return
        if deck:
            self.plates.show(False)
            self.why_hidden = "deck builder on screen"
            self.draw_deck()
            return
        if not hasattr(self, "slim_news"):
            return
        rows, gone, first, lead, pack_no, pick_no, pool, off = self.slim_news
        event = self.log.history.get(self.chosen or self.log.draft_id, {}).get("event") or self.log.event
        rows = sorted(rows, key=lambda r: self.cards.order(r["grp"]))
        ranked = [] if off else advisor.rank([self.cards.info(r["grp"]) for r in rows], [self.cards.info(g) for g in pool], pick_no, len(pool), pack_no)
        score = {i: value for value, i, _ in ranked}
        self.slim_why = ", ".join(w for w in ranked[0][2] if not w.startswith(("GIH", "no GIH", "usually pick"))) if ranked and self.why_on.get() else ""
        best = sorted(score, key=score.get, reverse=True)
        top = best[:2 if event.startswith("PickTwo") else 1]
        self.labels, lines = [], []
        for i, r in enumerate(rows):
            value = r["gih"] if off else score.get(i)
            close = value is not None and not off and score[best[0]] - value < 1.5
            back, fore = ("#ffd54a", "#111111") if i in top else ("#2f7d4a", "#ffffff") if close else ("#2b2d31", "#e6e6e6")
            text = f"{r['gih']:.1f}" if r["gih"] is not None else "-" if value is not None else ""  # the number is always the plain GIH win rate; colours show the advice
            self.labels.append((text, back, fore, i in top) if text else None)
            lines.append((value if value is not None else 0, text, r["card"], r["col"], back, fore))
        place = onscreen.arena_window()
        live = not self.chosen and bool(self.log.pack) and self.log.drafting()
        over = bool(self.slim.get() and self.plates_on.get() and live and place and not self.away())
        if over:
            self.recognise(place, (pack_no, pick_no), len(rows))
            self.plates.draw(place, self.labels, self.bottom, self.fixes.get("bottom" if self.bottom else "right"), self.tag_on.get())
            self.plates.clear_zoom(self.keep_all.get())
        elif self.plates.aligning:
            self.plates.align(False)
        self.plates.show(over and place[4])
        self.why_hidden = ("shown" if over and place[4] else "Slim view is off" if not self.slim.get() else "switched off in the menu" if not self.plates_on.get() else "no pack in a live draft"
                           if not live else "Arena's window not found" if not place else "another window covers Arena" if over else "overlay reduced to an icon")
        on = self.slim.get() and not self.away() and bool(self.chosen and rows and not place or not self.chosen and self.log.draft_id and self.log.drafting() and (rows or self.log.scene))
        if not on:
            self.slim_window.withdraw()
            self.slim_drawn = None
            return
        waiting = self.waiting()
        lines.sort(key=lambda x: -x[0])  # best first
        state = (self.slim_why, waiting, pack_no, pick_no, lead, over, place and place[2], self.bottom, tuple(lines), tuple((r["card"], r["own"]) for r in gone), tuple(r["card"] for r in rows), first, self.slim_small, self.scale, off, self.plates.aligning)
        if state != self.slim_drawn:
            self.slim_drawn = state
            self.fill_slim(rows, lines, gone, first, lead, pack_no, pick_no, off)
        self.put_slim(place)

    def put_slim(self, place):
        """Shows the list where it was left; it follows Arena and stays on its border when it grows."""
        if self.moving is self.slim_window:
            return
        self.show_at(self.slim_window, self.list_place())

    def show_at(self, window, spot):
        hidden = window.state() == "withdrawn"
        if hidden:
            window.update_idletasks()
        self.put(window, spot, window.winfo_reqwidth(), window.winfo_reqheight())
        if hidden:
            window.deiconify()
            window.attributes("-topmost", True)

    def building(self):
        """Arena shows the deck builder for the draft just made (not for a constructed deck)."""
        log = self.log
        return bool(self.slim.get() and self.deck_on.get() and self.chosen in (None, log.draft_id) and log.scene == "DeckBuilder" and log.before in ("Draft", "EventLanding")
                    and len(log.pool) >= 23 and not self.blocked() and not self.away())

    def draw_track(self):
        """The library during a game: a thin list, or one line with cards and lands left."""
        hand, out, theirs, library = self.log.match.snapshot()
        rows, size, lands = self.left_cards(hand, out, library)
        state = ("track", self.track_small, self.scale, size, lands, tuple(rows), self.cols_on.get(), self.side_on.get(), self.side_open, tuple(self.log.match.side))
        if state != self.slim_drawn:
            self.slim_drawn = state
            self.fill_track(rows, size, lands)
        self.put_slim(onscreen.arena_window())

    def fill_track(self, rows, size, lands):
        view = self.list_view("track")
        def small():
            self.track_small = not self.track_small
            self.draw_slim()
        size = max(size, 1)
        view.button("close", "\u00d7", lambda: (self.track_on.set(False), self.closed_one()))
        view.button("small", "+" if self.track_small else "\u2013", small, padx=(6, 1))
        deck = sum(r[4] for r in rows)  # cards left in the library / cards of the deck
        view.begin([(f"{size}/{deck} cards" if deck else f"{size} cards", "ui bold", "#ffd54a", 0, "left"), (f"  lands {lands} ({lands / size:.0%})", "ui", "#e6e6e6", 0, "left")], self.track_small)
        if not self.track_small:
            cut = lambda name: name if len(name) < 23 else name[:21] + "\u2026"
            if self.cols_on.get():
                view.line([("Qty", "ui", "#6c6f76", 4, "left"), ("Name", "ui", "#6c6f76", 0, "left"), ("Draw%", "ui", "#6c6f76", 6, "right"), ("MV", "ui", "#6c6f76", 3, "right")])
            for land, value, card, left, copies, held, _ in rows:
                mine = min(left, copies)  # still in the library: a card in the hand or already played is no longer in the deck
                gone = "#5c5f66" if not mine else ""  # nothing left: the row stays, in grey
                row = view.line([(f"{mine}/{copies}", "ui bold", gone or ("#ffd54a" if mine < copies else "#e6e6e6"), 4, "left"), (cut(card), "ui", gone or ("#9a9da3" if land else "#e6e6e6"), 0, "left"),
                      (f"{left / size:.0%}" if left else "-", "ui", gone or "#9a9da3", 6, "right"), ("" if land else str(int(value)), "ui", "#6c6f76", 3, "right")])
                row.card = card
            side = collections.Counter(self.cards.name(g) for g in self.log.match.side) if self.side_on.get() else {}
            if side:  # like the deck above: one line, opened and closed with a click
                def flip():
                    self.side_open = not self.side_open
                    self.draw_slim()
                view.line([("\u25be" if self.side_open else "\u25b8", "ui bold", "#ffd54a", 4, "left"), ("Sideboard", "ui bold", "#ffd54a", 0, "left"), (str(sum(side.values())), "ui bold", "#ffd54a", 6, "right"), ("", "ui", "#6c6f76", 3, "right")],
                          click=lambda: self.root.after_idle(flip))
                grp = {self.cards.name(g): g for g in self.log.match.side}
                for card in sorted(side, key=lambda n: (self.cards.kind(grp[n]) == "Land", self.cards.info(grp[n])["value"], n)) if self.side_open else ():
                    land = self.cards.kind(grp[card]) == "Land"
                    row = view.line([(str(side[card]), "ui bold", "#e6e6e6", 4, "left"), (cut(card), "ui", "#9a9da3" if land else "#e6e6e6", 0, "left"), ("", "ui", "#9a9da3", 6, "right"),
                                     ("" if land else str(int(self.cards.info(grp[card])["value"])), "ui", "#6c6f76", 3, "right")])
                    row.card = card
        view.end()

    def draw_foe(self, playing):
        """Two panels during a game: the cards the opponent has shown, and the instants payable with the lands left untapped."""
        opponent, tricks = self.panels["opponent"], self.panels["tricks"]
        if not playing:
            opponent.update(False, None, (), None)
            tricks.update(False, None, (), None)
            return
        match, cards = self.log.match, self.cards
        theirs = match.snapshot()[2]
        hand, known, ready = match.opponent()
        seen = collections.Counter(map(cards.name, theirs))
        kinds = {cards.name(g): (cards.kind(g) == "Land", cards.info(g)["value"]) for g in theirs}
        colors = {c for g in theirs for c in (cards.info(g)["makes"] if cards.info(g)["basic"] else {c for p in cards.info(g)["pips"] if len(p) == 1 for c in p})}
        colors = "".join(c for c in "WUBRG" if c in colors)
        cut = lambda name: name if len(name) < 23 else name[:21] + "\u2026"
        between = match.between
        past = match.past if self.past_on.get() else {}
        old = {cards.name(g): (n, cards.kind(g) == "Land", cards.info(g)["value"]) for g, n in past.items()}
        if between and not old:  # nothing to show while sideboarding
            opponent.update(False, None, (), None)
            tricks.update(False, None, (), None)
            return
        def earlier(color):
            for name in sorted(old, key=lambda n: (*old[n][1:], n)):
                copies, land, value = old[name]
                row = opponent.line([(str(copies), "ui bold", color, 2, "left"), (cut(name), "ui", "#9a9da3" if land else "#e6e6e6", 0, "left"), ("" if land else str(int(value)), "ui", "#6c6f76", 2, "right")])
                row.card = name
        def shown():
            if between:
                earlier("#ffb27a")
                return
            if known:
                opponent.line([(f"IN HAND, known ({len(known)} of {hand})", "ui bold", "#6fa8ff", 0, "left")])
                for grp in sorted(known, key=lambda g: (cards.info(g)["value"], cards.name(g))):
                    row = opponent.line([("", "ui", "#6fa8ff", 2, "left"), (cut(cards.name(grp)), "ui bold", "#ffffff", 0, "left"), ("" if cards.kind(grp) == "Land" else str(int(cards.info(grp)["value"])), "ui", "#6c6f76", 2, "right")])
                    row.card = cards.name(grp)
                opponent.line([("IN SIGHT", "ui bold", "#ff9f5a", 0, "left")])
            for name in sorted(seen, key=lambda n: (*kinds[n], n)):
                land, value = kinds[name]
                row = opponent.line([(str(seen[name]), "ui bold", "#ffb27a", 2, "left"), (cut(name), "ui", "#9a9da3" if land else "#e6e6e6", 0, "left"), ("" if land else str(int(value)), "ui", "#6c6f76", 2, "right")])
                row.card = name
            if match.back:
                opponent.line([("BACK IN THE LIBRARY", "ui bold", "#9a9da3", 0, "left")])
                for name, copies in sorted(collections.Counter(map(cards.name, match.back)).items()):
                    row = opponent.line([(str(copies), "ui bold", "#9a9da3", 2, "left"), (cut(name), "ui", "#9a9da3", 0, "left")])
                    row.card = name
            if old:
                opponent.line([("EARLIER GAMES", "ui bold", "#9a9da3", 0, "left")])
                earlier("#9a9da3")
        opponent.update(True, (tuple(sorted(seen.items())), hand, tuple(known), tuple(match.back), colors, between, tuple(sorted(old.items()))),
                        [("Opponent", "ui bold", "#ff9f5a", 0, "left"), ("  seen in this match" if between else f"  {colors or '-'}  hand {hand}" + (f" ({len(known)} known)" if known else ""), "ui", "#e6e6e6", 0, "left")], shown)
        if between or self.strict.get() or not ALLOWED.match(match.event):  # tournament mode: no guesses
            tricks.update(False, None, (), None)
            return
        mana = [set("WUBRG") if cards.info(g)["fix"] == "any" or cards.name(g) == "Treasure" else set(cards.info(g)["makes"]) for g in ready if cards.kind(g) == "Land" or cards.name(g) == "Treasure"]
        code = match.event.split("_")[1].lower()
        found = self.could_have(code, mana, colors)
        fast = {n for n, _, _ in self.instants[code]}
        has = sorted((cards.info(g)["value"], cards.name(g)) for g in known if (cards.kind(g) == "Instant" or cards.name(g) in fast) and cards.info(g)["value"] <= len(mana) and mulligan.payable(cards.info(g)["pips"], mana))
        if len(known) >= hand:  # the whole hand is known (or empty): no guesses
            found = []
        def guesses():
            whole = bool(hand) and len(known) >= hand  # every card of the opponent's hand has been shown to me: no guessing
            if whole:
                tricks.line([("All cards revealed", "ui bold", "#8fd19e", 0, "left")])
            for value, name in has:
                row = tricks.line([("HAS", "ui bold", "#ff6b6b", 4, "left"), (cut(name), "ui bold", "#ffffff", 0, "left"), (str(int(value)), "ui", "#6c6f76", 2, "right")])
                row.card = name
            if not found and not has:
                tricks.line([("Hand empty" if not hand else "Nothing castable with this mana" if whole else "0: nothing payable from this set", "ui" if whole else "ui bold", "#8fd19e", 0, "left")])
            for name, value, share in found[:9]:
                row = tricks.line([("?" if share is None else f"{share:.0%}" if share >= 0.01 else "<1%", "ui bold", "#ffd54a" if (share or 0) >= 0.15 else "#e6e6e6", 4, "left"), (cut(name), "ui", "#e6e6e6", 0, "left"),
                             (str(int(value)), "ui", "#6c6f76", 2, "right")])
                row.card = name
            if len(found) > 9:
                tricks.line([(f"and {len(found) - 9} less common", "ui", "#9a9da3", 0, "left")])
            if found:
                tricks.line([("% = " + (f"strong {'/'.join(self.foe_pairs(code, colors)) if colors else ''} decks that play it".replace("  ", " ") if any(f[2] is not None for f in found) else "missing: Update data from 17Lands"), "ui", "#6c6f76", 0, "left")])
        open_mana = " ".join("any" if len(m) == 5 else "/".join(c for c in "WUBRG" if c in m) or "C" for m in mana)
        tricks.update(True, (tuple(found), tuple(has), len(known), hand, open_mana, colors), [("Could have" if found or has else "Could have 0", "ui bold", "#ffd54a", 0, "left"), (f"  {len(mana)} open: {open_mana or '-'}", "ui", "#e6e6e6", 0, "left")], guesses)

    def foe_pairs(self, code, colors):
        """Colour pairs that fit the colours the opponent has shown."""
        pairs = self.cards.measured.get(code, {}).get("pairs", {})
        fit = [p for p in pairs if set(colors) <= set(p)] or [p for p in pairs if set(p) <= set(colors)]
        return sorted(fit, key=lambda p: -pairs[p])

    def could_have(self, code, mana, colors):
        """[(card, mana value, share of the decks that play it)] of the set's instants and flash cards payable with that mana, most played first."""
        if code not in self.instants:
            self.instants[code] = self.cards.instants(code)
        data, pairs = self.cards.measured.get(code, {}), self.foe_pairs(code, colors)
        shares, weight, found = {front(n): s for n, s in data.get("share", {}).items()}, sum(data.get("pairs", {}).get(p, 0) for p in pairs), []
        for name, value, pips in self.instants[code]:
            if value <= len(mana) and mulligan.payable(pips, mana):
                share = sum(shares.get(front(name), {}).get(p, 0.0) * data["pairs"][p] for p in pairs) / weight if shares and weight else None
                found.append((name, value, share))
        return sorted(found, key=lambda f: (-(f[2] or 0), f[1], f[0]))

    def relist(self):
        """Another longest list: every Slim list is drawn again."""
        self.slim_drawn = None
        for panel in self.panels.values():
            panel.drawn = None
        self.draw_slim()

    def set_copies(self):
        advisor.COPIES, advisor.NEEDS, advisor.SPLASH, advisor.PIECES = self.copies.get(), self.needs.get(), self.weigh.get(), self.pieces.get()
        self.advised = ()
        self.redraw()
        self.draw_slim()
        if self.showing("Deck"):
            self.deck()

    def draw_deck(self):
        """The suggested deck on Arena's deck builder; + and - against the deck saved with Done, the only one Arena writes in its log."""
        pool, key = self.log.pool, (tuple(self.log.pool), self.build_no, self.push.get(), self.copies.get(), self.pieces.get(), id(self.cards.measured.get("")), len(self.cards.measured))
        if self.deck_cache[0] != key:
            chosen = {}
            self.ticked.clear()  # another draft or another build
            advisor.build([self.cards.info(g) for g in pool], chosen, self.build_no, 1.0 if self.push.get() else 0.0, self.cards.measured)
            self.deck_cache = key, chosen
        chosen = self.deck_cache[1]
        if not chosen:
            self.slim_window.withdraw()
            return
        cost = {self.cards.name(g): 99 if self.cards.kind(g) == "Land" else self.cards.info(g)["value"] for g in pool}
        want = collections.Counter(c["name"] for c in chosen["deck"] + chosen["lands"]) + collections.Counter({advisor.NAMES[c]: n for c, n in chosen["basics"].items()})
        owned = collections.Counter(self.cards.name(g) for g in pool)
        mine = collections.Counter(self.cards.name(g) for g in self.log.saved_deck)
        basics = set(advisor.NAMES.values())
        if any(mine[n] > owned[n] for n in mine if n not in basics):  # the deck of another draft
            mine = collections.Counter()
        order = lambda n: (100 if n in basics else cost.get(n, 99), n)
        rows = {"want": [(n, want[n]) for n in sorted(want, key=order)], "add": [(n, k) for n, k in sorted((want - mine).items(), key=lambda x: order(x[0]))] if mine else [],
                "cut": [(n, k) for n, k in sorted((mine - want).items(), key=lambda x: order(x[0]))], "out": [(n, k) for n, k in sorted((owned - want).items(), key=lambda x: order(x[0])) if n not in basics]}
        state = ("deck", self.deck_small, self.scale, tuple(chosen["names"]), chosen["index"], bool(mine), tuple(sorted(self.ticked)), *(tuple(rows[k]) for k in rows))
        if state != self.slim_drawn:
            self.slim_drawn = state
            self.fill_deck(chosen, rows, bool(mine), cost)
        self.put_slim(onscreen.arena_window())

    def fill_deck(self, chosen, rows, known, cost):
        view, dark, basics = self.list_view("deck"), DARK, set(advisor.NAMES.values())
        def small():
            self.deck_small = not self.deck_small
            self.draw_slim()
        view.button("close", "\u00d7", lambda: (self.deck_on.set(False), self.draw_slim()))
        view.button("small", "+" if self.deck_small else "\u2013", small)
        names = [] if self.deck_small else [name + (f"  {chosen['gaps'][n]:.1f}" if n else "") for n, name in enumerate(chosen["names"])]
        for n, name in enumerate(names):
            view.button(n, name, lambda n=n: (self.pick_build(n), self.draw_slim()), "left", "On.TButton" if n == chosen["index"] else "TButton", 0)
        for n in [k for k in view.buttons if isinstance(k, int)]:
            if n >= len(names):
                view.buttons.pop(n).destroy()
        view.begin([("Deck", "ui bold", "#ffd54a", 0, "left")], self.deck_small, known)
        if not self.deck_columns:
            holder = tk.Frame(view.inner, bg=dark)  # inside the part that scrolls, above the list
            holder.pack(fill="both", padx=4, pady=(0, 3), before=view.body)
            for _ in range(3):
                box = tk.Frame(holder, bg=dark)
                box.pack(side="left", anchor="n", padx=(0, 8))
                self.deck_columns.append(Rows(self, box, 0))
        if not self.deck_small:
            for rows_of in self.deck_columns:
                rows_of.begin()
        if not self.deck_small:
            boxes = iter(self.deck_columns)
            def column(blocks):
                box = next(boxes)
                for title, color, cards, sign, kind in blocks:
                    if not cards:
                        continue
                    box.line([(title, "ui bold", color, 0, "left")])
                    for name, copies in cards:
                        done = (kind, name) in self.ticked
                        value = cost.get(name, 99)
                        text = f"{sign}{copies}" if sign or name in basics else ""  # otherwise the mana value, and the copies after the name
                        shown = (name if len(name) < 25 else name[:23] + "\u2026") + (f"  x{copies}" if copies > 1 and not text else "")
                        paint = "#5c5f66" if done else color if sign else "#e6e6e6" if kind == "want" else "#9a9da3"
                        row = box.line([("\u2713" if done else text or ("" if value == 99 else str(int(value))), "ui bold", paint, 3, "left"), (shown, "ui", paint, 0, "left")], click=lambda k=(kind, name): self.tick_card(k))
                        row.card = name
            if known:
                if rows["add"] or rows["cut"]:
                    column([(f"ADD ({sum(k for _, k in rows['add'])})", "#6fcf97", rows["add"], "+", "add")])
                    column([(f"TAKE OUT ({sum(k for _, k in rows['cut'])})", "#ff9f5a", rows["cut"], "\u2212", "cut")])
                else:
                    view.line([("Your saved deck is this one.", "ui", "#6fcf97", 0, "left")])
            else:
                half = (len(rows["want"]) + 1) // 2
                total = sum(k for _, k in rows["want"])
                column([(f"PLAY ({total})", "#6fcf97", rows["want"][:half], "", "want")])
                column([(" ", dark, rows["want"][half:], "", "want")])
                column([(f"LEAVE OUT ({sum(k for _, k in rows['out'])})", "#ff9f5a", rows["out"], "", "out")])
            view.line([("Compared with the deck saved with Done." if known else "Press Done once and open the deck again: this list becomes + and \u2212.", "ui", "#9a9da3", 0, "left")])
            for rows_of in self.deck_columns:
                rows_of.end()
        view.end()

    def tick_card(self, card):
        """A click marks a card as done; a drag moves the window."""
        if self.moving is not self.slim_window:
            self.ticked ^= {card}
            self.root.after_idle(self.draw_slim)

    def recognise(self, place, key, count):
        """Which of Arena's two draft layouts is on: chosen in the menu, or seen on the screen one second after each new pack."""
        if self.plates.aligning:
            return
        if self.deck_view.get() != "auto":
            self.bottom = self.deck_view.get() == "bottom"
            return
        if not self.checked or self.checked[0] != key:
            self.checked = [key, time.time(), 0]
        if count >= 5 and place[4] and self.checked[2] < 3 and time.time() - self.checked[1] > 1 + self.checked[2] and not self.plates.hovered():
            self.checked[2] += 1
            seen = onscreen.look(place, count)
            if seen is not None:
                self.bottom, self.checked[2] = bool(seen), 3

    def list_view(self, mode):
        """The list of that kind in the shared window; the others are only put away."""
        if mode not in self.views:
            self.views[mode] = View(self, self.slim_window)
        if not self.views[mode].box.winfo_manager():
            for other in self.views.values():
                other.box.pack_forget()
            self.views[mode].box.pack(fill="both", expand=True)
        return self.views[mode]

    def fill_slim(self, rows, lines, gone, first, lead, pack_no, pick_no, off):
        view, dark = self.list_view("pack"), DARK
        def line(cells, back=dark):
            return view.line([(text, font, fore, width, side, paint) for text, font, fore, paint, width, side in cells], back, 1)
        title = "Picks" if self.slim_small else ("Waiting for the pack" if self.waiting() or not rows else f"P{pack_no}p{pick_no}  {lead}")
        def small():
            self.slim_small = not self.slim_small
            self.draw_slim()
        view.button("close", "\u00d7", lambda: (self.slim.set(False), self.set_slim()))
        view.button("small", "+" if self.slim_small else "\u2013", small)
        place = onscreen.arena_window()  # beside the cards: names no longer than the free margin of Arena's window
        size = max(9, min(26, int(((0.160 if self.bottom else 0.132) * place[2] / self.scale - 88) / 6.3))) if place else 26
        view.begin([(title, "ui bold", "#e6e6e6", 0, "left")], self.slim_small and not self.plates.aligning, (size, self.plates.aligning))
        if self.plates.aligning:
            line([("Drag 1 onto the first card, 2 onto the last one", "ui", "#ff9be8", dark, 0, "left")])
            view.line([("  Done  ", "ui bold", "#111111", 0, "left", "#ffd54a")], click=lambda: self.root.after_idle(lambda: self.align(False)))
        if not self.slim_small:
            cut = lambda name: name if len(name) <= size else name[:size - 1] + "\u2026"
            if lines:
                line([(f"{'LAST' if self.waiting() else 'THIS'} PACK ({len(lines)})", "ui bold", "#9a9da3", dark, 0, "left")])
            for _, text, name, colors, back, fore in lines:
                best = back == "#ffd54a"  # the suggested card: the whole row
                row = line([(text or "-", "ui bold", fore, back, 4, "left"), (cut(name), "ui bold" if best else "ui", "#111111" if best else "#e6e6e6", back if best else dark, 0, "left"),
                      (colors, "ui", "#111111" if best else "#9a9da3", back if best else dark, 0, "right")], back if best else dark)
                row.card = name
            if lines and self.slim_why and not self.waiting():  # why the marked card: what the advice added to the plain win rate
                for part in textwrap.wrap("Why: " + self.slim_why, size + 8):
                    line([(part, "ui", "#ffd54a", dark, 0, "left")])
            if gone:  # the rest of the pack as I saw it the first time: mine and what the others took
                def group(title, color, cards, paint=dark, text="#e6e6e6"):
                    if cards:
                        line([(title, "ui bold", color, dark, 0, "left")])
                    for r in cards:
                        gih = f"{r['gih']:.1f}" if r["gih"] is not None else "-"
                        row = line([(gih, "ui", text, paint, 4, "left"), (cut(r["card"]), "ui bold" if paint != dark else "ui", text, paint, 0, "left"), (r["col"], "ui", text if paint != dark else "#9a9da3", paint, 0, "right")], paint)
                        row.card = r["card"]
                taken = [r for r in gone if not r["own"]]
                group(f"GONE ({len(taken)})", "#ff9f5a", taken, text="#ffb27a")
                group(f"YOU TOOK AT PICK {first}", "#6fa8ff", [r for r in gone if r["own"]], "#2f5d9e", "#ffffff")
            if off:
                line([("Tournament mode: 17Lands win rate only", "ui", "#9a9da3", dark, 0, "left")])
        view.end()

    def failed(self):
        """An error is never hidden: it goes to error.log and is written on the window."""
        with open(os.path.join(DATA, "error.log"), "w", encoding="utf-8") as f:
            f.write(traceback.format_exc())
        self.error.config(text=f"Error at {time.strftime('%H:%M')}: {traceback.format_exc().strip().splitlines()[-1][:120]} (details: gear menu > Open data folder > error.log)")
        if self.collapsed:
            self.mini.config(text=TABS[self.tab] + "  (error)")
            self.one_line(self.root, self.head)
        else:
            self.error.pack(fill="x", padx=6, pady=2, before=self.body)

    def show_preview(self):
        """The picture of the card whose name is under the pointer, beside its list and never over it."""
        x, y = self.root.winfo_pointerxy()
        widget = self.root.winfo_containing(x, y) if self.hover_on.get() and self.slim.get() and not self.moving else None
        while widget is not None and not hasattr(widget, "card") and widget is not widget.winfo_toplevel():
            widget = widget.master
        card = getattr(widget, "card", None)
        before, since, shown = self.hover
        if card != before:
            since = time.time()
        if not card or images.Image is None or time.time() - since < 0.2 and not shown:
            if not card and shown:
                self.preview.withdraw()
                shown = None
            self.hover = card, since, shown
            return
        path, width = self.store.want(card, self.code(card)), int(230 * self.scale)
        photo = path and self.gallery.photo(path, width)
        if (card, bool(photo), width) != shown:
            self.preview_label.config(image=photo or "", text="" if photo else f"{card}\nloading the picture...", padx=0 if photo else 10, pady=0 if photo else 8)
            self.preview.update_idletasks()
            w, h, box = self.preview.winfo_reqwidth(), self.preview.winfo_reqheight(), widget.winfo_toplevel()
            left, top, right, bottom = onscreen.free_area(x, y) or (0, 0, self.root.winfo_screenwidth(), self.root.winfo_screenheight())
            beside = box.winfo_x() + box.winfo_width() + 6
            beside = beside if beside + w <= right else box.winfo_x() - w - 6
            self.preview.geometry(f"+{max(left, beside)}+{max(top, min(y - h // 3, bottom - h))}")
            self.preview.deiconify()
            self.preview.attributes("-topmost", True)
            onscreen.keep_on_top(self.preview)
        self.hover = card, since, (card, bool(photo), width)

    def follow_cards(self):
        """Keeps the numbers on Arena's window and away from an enlarged card."""
        try:
            self.follow_anchor()
            if self.slim.get():
                self.draw_slim()
            self.show_preview()
        except Exception:
            self.failed()
        self.card_job = self.root.after(150, self.follow_cards)

    def gone_here(self, pack_no, pick_no, pool):
        """(pick when this pack was first seen, rows of the cards that left it since; my own card is last)."""
        record = self.log.history.get(self.chosen or self.log.draft_id)
        for pack, first, later, gone, mine in missing(record, record.get("event") or self.log.event) if record else []:
            if (pack, later) == (pack_no, pick_no):
                rows = []
                for cards, own in ((sorted(gone, key=self.cards.order), False), (mine, True)):
                    for r in evaluate(self.cards, cards, 0, pool)[0]:
                        rows.append({**r, "own": own, "mine": False, "note": "you" if own else "", "my": self.ratings.get(r["card"])})
                return first, rows
        return 0, []

    def advise(self):
        if self.blocked():
            return
        pack, pack_no, pick_no, pool, _ = self.view()
        record = self.log.history.get(self.chosen or self.log.draft_id, {})
        left, known, lines = list(pack), [self.cards.info(g) for g in pool], []
        for _ in range(2 if (record.get("event") or self.log.event).startswith("PickTwo") else 1):
            index, why = advisor.suggest([self.cards.info(g) for g in left], known, pick_no, len(known), pack_no)
            if index is None:
                break
            grp = left.pop(index)
            known.append(self.cards.info(grp))  # the second card is chosen with the first one in the pool
            lines.append((grp, why))
        if lines:
            self.advised = tuple(grp for grp, _ in lines)
            self.show()
            self.hint.config(text="\n".join(f"Take {self.cards.name(grp)}: " + ", ".join(why) for grp, why in lines))

    def deck(self):
        self.deck_text.delete("1.0", "end")
        pool, chosen = self.full_pool(), {}
        if pool and self.blocked():
            self.deck_text.insert("1.0", why_blocked(self.log.history.get(self.chosen or self.log.draft_id, {}).get("event") or self.log.event))
            self.deck_gallery.show([])
            self.draw_pie([], 0)
            return
        infos = [self.cards.info(g) for g in pool]
        self.deck_text.insert("1.0", advisor.build(infos, chosen, self.build_no, 1.0 if self.push.get() else 0.0, self.cards.measured))
        for n, button in enumerate(self.build_buttons):
            names = chosen.get("names", [])
            button.config(text=f"{n + 1}. {names[n]}" if n < len(names) else "-", state="normal" if n < len(names) else "disabled",
                          style="On.TButton" if n == chosen.get("index") else "TButton")
        ids = {id(info): grp for grp, info in zip(pool, infos)}
        deck = chosen.get("deck", [])
        groups = [(f"MV {label}", [self.picture(ids[id(c)], f"GIH {c['gih']}" if c["gih"] is not None else "")
                                   for c in deck if test(c["value"])])
                  for label, test in (("1", lambda v: v <= 1), ("2", lambda v: v == 2), ("3", lambda v: v == 3),
                                      ("4", lambda v: v == 4), ("5+", lambda v: v >= 5))]
        groups.append(("LANDS", [self.picture(ids[id(c)]) for c in chosen.get("lands", [])]))
        self.draw_pie(deck, len(chosen.get("lands", [])) + sum(chosen.get("basics", {}).values()))
        if self.pics():  # no downloads while images are off
            self.deck_gallery.show([g for g in groups if g[1]])

    def draw_pie(self, spells, lands):
        """Pie of the suggested deck: lands, and the other cards by type (an artifact creature counts as a creature)."""
        counts = collections.Counter(next((name for code, name, _ in CARD_TYPES if code in c["types"]), "Other") for c in spells)
        counts["Lands"] += lands
        total = sum(counts.values())
        self.pie.delete("all")
        if not total or not self.pie_on.get():
            self.pie.config(height=1)
            return
        rows = [(name, counts[name], color) for _, name, color in CARD_TYPES + (("", "Other", "#8d9096"),) if counts[name]]
        pad, line = int(8 * self.scale), self.fonts["text"].metrics("linespace") + int(3 * self.scale)
        head = self.fonts["text bold"].metrics("linespace") + pad
        size = max(int(110 * self.scale), line * len(rows))
        self.pie.config(height=head + size + pad)
        self.pie.create_text(pad, pad // 2, anchor="nw", fill="#e6e6e6", font=self.fonts["text bold"],
                             text=f"Lands {counts['Lands']} ({counts['Lands'] / total:.0%})  \u00b7  Non-lands {total - counts['Lands']} ({100 - round(100 * counts['Lands'] / total)}%)")
        box, start = (pad, head, pad + size, head + size), 90.0
        for i, (name, count, color) in enumerate(rows):
            sweep = 360 * count / total
            if count == total:
                self.pie.create_oval(*box, fill=color, outline="")
            else:  # clockwise from the top
                self.pie.create_arc(*box, start=start - sweep, extent=sweep, fill=color, outline="#2b2d31", width=2)
            start -= sweep
            x, y = size + 3 * pad, head + i * line
            self.pie.create_rectangle(x, y + line // 4, x + line // 2, y + 3 * line // 4, fill=color, outline="")
            self.pie.create_text(x + line, y, anchor="nw", fill="#e6e6e6", font=self.fonts["text"], text=f"{name}  {count}  ({count / total:.0%})")

    def pick_build(self, n):
        self.build_no = n
        self.deck()

    def gone(self):
        """Missing tab, newest first: what left each pack between the two times it was in my hands."""
        draft_id = self.chosen or self.log.draft_id
        record = self.log.history.get(draft_id)
        rows = missing(record, record.get("event") or self.log.event) if record else []
        self.miss_text.delete("1.0", "end")
        if not rows:
            self.miss_text.insert("end", "Nothing to compare yet: cards show up here when a pack comes back to you.")
        order = "WUBRG"
        for pack, first, later, gone, mine in reversed(rows):
            cards = sorted((self.cards.stats(self.cards.name(g)).get("colors") or "", self.cards.name(g)) for g in gone)
            count = collections.Counter(c for colors, _ in cards for c in colors)
            colors = "  ".join(f"{c} {count[c]}" for c in order if count[c])
            self.miss_text.insert("end", f"Pack {pack}: pick {first} -> {later}   {len(gone)} gone   {colors}\n", "title")
            if mine:
                self.miss_text.insert("end", "You took " + ", ".join(self.cards.name(g) for g in mine) + "\n", "mine")
            self.miss_text.insert("end", "".join(f"  {c or '-':3} {name}\n" for c, name in cards) + "\n")

    def choose_folder(self):
        folder = filedialog.askdirectory(parent=self.root, title="Folder where MTG Arena is installed")
        if folder:
            self.use_folder(folder)

    def use_folder(self, folder):
        raw = raw_dir(folder)
        if not raw:
            messagebox.showwarning(APP_NAME, "No Arena card database in that folder. Pick the MTGA folder.", parent=self.root)
            return
        self.folder = folder
        cards = self.cards
        cards.files = sorted(glob.glob(os.path.join(glob.escape(raw), "Raw_CardDatabase_*.mtga")), key=os.path.getmtime, reverse=True)
        cards.cache, cards.kinds, cards.details = {}, {}, {}
        self.art.db_path, self.art.index, self.art.files = cards.files[0], None, {}
        self.tracked = None
        self.open(self.tab)
        for name in TABS:
            if self.apart[name].get():
                self.fill(name)
        self.remember()

    def rate(self, event):
        grp = self.row_grp.get(self.tree.identify_row(event.y))
        if grp is None:
            return
        name = self.cards.name(grp)
        value = simpledialog.askfloat("My rating", f"{name}\n0 to 10 (0 removes it)", parent=self.root, minvalue=0, maxvalue=10,
                                      initialvalue=self.ratings.get(name))
        if value is not None:
            self.set_rating(name, value)

    def set_rating(self, name, value):
        self.ratings.pop(name, None)
        if value:
            self.ratings[name] = value
        with open(RATINGS, "w", encoding="utf-8") as f:
            json.dump(self.ratings, f, indent=1)
        self.show()

    def draft_text(self):
        """Every pick of the draft on screen with the pack it came from; --> marks the card taken."""
        record = self.log.history.get(self.chosen or self.log.draft_id)
        if not record or not record["packs"]:
            return ""
        lines = [f"Event: {record['event'] or 'unknown'}", time.strftime("Time: %d %b %Y %H:%M", time.localtime(record["when"])), ""]
        for key in sorted(record["packs"]):
            taken = collections.Counter(record["picks"].get(key, []))
            lines.append(f"Pack {key[0]} pick {key[1]}:")
            for grp in record["packs"][key]:
                lines.append(("--> " if taken[grp] > 0 else "    ") + self.cards.name(grp))
                taken[grp] -= 1
            lines.append("")
        return "\n".join(lines)

    def export(self):
        text = self.draft_text()
        if not text:
            messagebox.showinfo(APP_NAME, "No draft to export yet.", parent=self.root)
            return
        path = os.path.join(DATA, time.strftime("draft %Y-%m-%d %H%M%S.txt"))
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        messagebox.showinfo(APP_NAME, f"Draft copied to the clipboard and saved as\n{path}", parent=self.root)

    def problems(self):
        found = []
        if not self.cards.files:
            found.append("MTG Arena not found: gear menu > Choose MTGA folder.")
        try:
            with open(self.log.path, encoding="utf-8", errors="replace") as f:
                if "DETAILED LOGS: DISABLED" in f.read(200000):
                    found.append("Detailed Logs are off: Arena > Options > Account, enable them and restart Arena.")
        except OSError:
            found.append("Player.log not found: start Arena once.")
        return found

    def open_data(self):
        if sys.platform == "win32":
            os.startfile(DATA)

    def move_data(self):
        picked = filedialog.askdirectory(parent=self.root, title=f"New folder for the {APP_NAME} data")
        if not picked or not pointer():
            return
        folder = os.path.normpath(picked)
        folder = folder if os.path.basename(folder) in (f"{APP_NAME} data", f"{OLD_NAME} data") else os.path.join(folder, f"{APP_NAME} data")
        self.remember()
        try:
            use_data(folder, DATA)
        except OSError as error:
            messagebox.showwarning(APP_NAME, f"That folder cannot be used: {error}", parent=self.root)
            return
        messagebox.showinfo(APP_NAME, f"Data copied to\n{folder}\n\nThe overlay closes now: start it again. The old folder is still there, delete it when you like:\n{DATA}", parent=self.root)
        self.close()

    def check_setup(self):
        dates = [f"{code.upper()}: data of {time.strftime('%d %b %Y', time.localtime(os.path.getmtime(newest(code + '_cards.csv'))))}"
                 + (" + decks of strong players" if self.cards.measured.get(code) else " (deck data missing: Update data from 17Lands)") for code in self.cards.sets]
        messagebox.showinfo(APP_NAME, "\n".join(([f"Personal copy for {COPY}", ""] if COPY else []) + (self.problems() or ["Arena and its log: OK."]) + [f"Program build: {selfupdate.BUILD}", f"Data folder: {DATA}", f"Numbers on the cards: {getattr(self, 'why_hidden', 'Slim view is off')}", ""] + dates
                                                     + ([self.news] if self.news else [])), parent=self.root)

    def notice(self):
        messagebox.showinfo(APP_NAME, DISCLAIMER, parent=self.root)

    def terms(self):
        """The terms must be accepted once; a no, or closing them, closes the program and they come back at the next start."""
        self.agreed = agree_dialog(self.root)
        if not self.agreed:
            return self.close()
        self.remember()
        if not self.welcomed and not self.away():
            self.welcome()

    def welcome(self):
        """Once, the first time the program is opened: the choice about program updates, then the guide."""
        self.welcomed = True
        self.autocheck.set(messagebox.askyesno(APP_NAME, "Look for a newer version of the program by itself, at the start and every 3 hours?\n\n"
                                               "It only asks GitHub which build is the latest. Nothing is ever installed without asking you first, "
                                               "and you can change this choice in the gear menu (Look for program updates automatically).", parent=self.root))
        if messagebox.askyesno(APP_NAME, "Welcome to Vexisto Companion!\n\nOpen the guide now? It explains everything, in Italian and in English."
                               "\n\nYou find it again whenever you want: gear menu > How to use.", parent=self.root):
            self.how_to()

    def about_numbers(self):
        messagebox.showinfo(APP_NAME, "GIH% is the share of games won when the card was in the opening hand or drawn. 17L is the average pick. "
                            "Both come from the 17Lands public datasets (17lands.com/public_datasets, CC BY 4.0), worked out on this PC.\n\n"
                            "The suggested pick and deck start from GIH% and adjust it: your colours, how often strong players put the card in the deck, "
                            "copies you already have. So the suggestion is not always the highest GIH%.\n\n"
                            "GIH% has limits: it likes cards that shine in long games and is a little hard on cheap cards of fast decks.\n\n"
                            "New sets: 17Lands publishes the public data about 3 weeks after release. Until then the cards have no numbers.\n\n"
                            + (self.cards.source() or "Open a draft to see the data of its set."), parent=self.root)

    def how_to(self):
        try:
            userguide.show(DATA, COPY)
        except OSError as error:
            messagebox.showwarning(APP_NAME, f"The guide could not be opened: {error}", parent=self.root)

    def program_update(self):
        """Asks the public repository for a newer program and installs it after a yes."""
        say = lambda kind, text: getattr(messagebox, kind)(APP_NAME, text, parent=self.root)
        try:
            found = selfupdate.check()
        except Exception as error:
            return say("showwarning", f"Update not done, nothing was changed.\n{error}")
        if not found:
            return say("showinfo", f"You have the latest version (build {selfupdate.BUILD}).")
        self.offer(found)

    def watch_program(self):
        """Offers a newer program once per build, never during a game or a draft; a no lasts until the next start."""
        if not self.autocheck.get():
            return
        if time.time() >= self.next_check:
            self.next_check = time.time() + 3 * 3600
            threading.Thread(target=selfupdate.look, args=(self.releases,), daemon=True).start()
        while not self.releases.empty():
            self.release = self.releases.get()
        busy = self.log.match.running or time.time() - self.picked < 600
        if self.release and self.release[0] > self.offered and not busy and self.root.state() == "normal":
            self.offered = self.release[0]
            self.root.after_idle(self.offer, self.release)

    def offer(self, found):
        say = lambda kind, text: getattr(messagebox, kind)(APP_NAME, text, parent=self.root)
        build, notes, files = found
        self.offered = build
        try:
            if not say("askyesno", f"Build {build} is available (you have {selfupdate.BUILD}).\n\n{notes}\n\nInstall it now? Settings, drafts and card data stay as they are."):
                return
            if selfupdate.FROZEN:
                selfupdate.run_setup(files)
                return self.close()
            selfupdate.install(files, HERE, os.path.join(DATA, "previous version"))
        except Exception as error:  # no network, nothing published yet, read-only folder: nothing was changed
            return say("showwarning", f"Update not done, nothing was changed.\n{error}")
        say("showinfo", "Updated. The overlay closes now: start it again.")
        self.close()

    def update_data(self, asked=False):
        """Downloads newer 17Lands data in the background, for the known sets and the one being drafted."""
        if self.updating:
            return
        self.updating, self.asked = True, asked
        codes = sorted({"fra", "trk"} | set(self.cards.sets) | {set_of(self.log.event)} - {""})

        self.tried |= set(codes)
        self.answers = multiprocessing.Queue()
        for code in codes:  # the update writes in the data folder, starting from the newest file
            source, target = newest(f"{code}_cards.csv"), os.path.join(DATA, f"{code}_cards.csv")
            if os.path.exists(source) and source != target:
                shutil.copy2(source, target)
        jobs = [(code, os.path.join(DATA, f"{code}_cards.csv")) for code in codes]
        self.worker = multiprocessing.Process(target=updater.run, args=(jobs, self.cards.files, updater.BASE, self.answers), daemon=True)
        self.worker.start()

    def after_update(self):
        """Follows the download: shows progress if wanted, then reloads the sets."""
        if not self.updating:
            return
        alive, done = self.worker.is_alive(), False
        try:
            while True:
                kind, text = self.answers.get_nowait()
                self.news, done = text, kind == "done"
        except queue.Empty:
            pass
        if not done and not alive:
            self.news, done = "Update stopped unexpectedly.", True
        wanted = self.asked or not self.cards.sets  # with no data at all the player must know what is going on
        if wanted and self.news:
            self.hint.config(text=self.news)
        if not done:
            return
        self.updating = False
        if ": updated" in self.news or "failed" in self.news:  # part of the files may be new even then
            self.cards.load_sets()
            self.columns()
            self.redraw()
        if self.asked:
            self.hint.config(text="")
            messagebox.showinfo(APP_NAME, self.news, parent=self.root)

    def full_pool(self):
        if not self.chosen:
            return self.log.pool
        picks = self.log.history[self.chosen]["picks"]
        return [i for k in sorted(picks) for i in picks[k]]

    def mulligan(self):
        match = self.log.match
        self.report(match.hand, match.taken, match.on_play, "Last hand seen in Arena")

    def sample(self):
        hand = random.sample(self.log.match.deck, 7) if len(self.log.match.deck) >= 7 else []
        self.report(hand, 0, random.random() < 0.5, "Random hand from your last match deck")

    def report(self, hand, taken, on_play, title):
        if self.strict.get() or not ALLOWED.match(self.log.match.event):
            hand, deck = [], []
        else:
            deck = [self.cards.info(g) for g in self.log.match.deck]
        if self.pics():
            self.hand_gallery.show([(title, [self.picture(g) for g in hand])] if hand else [])
        if hand and deck:
            text = title + "\n\n" + mulligan.advise([self.cards.info(g) for g in hand], deck, taken, on_play, not self.pics())
        else:
            text = "No match seen yet: start a game (Detailed Logs on) and the opening hand appears here."
            if self.strict.get() or self.log.match.event and not ALLOWED.match(self.log.match.event):
                text = why_blocked(self.log.match.event)
        self.mull_text.delete("1.0", "end")
        self.mull_text.insert("1.0", text)

    def tick(self):
        try:
            self.follow_arena()
            self.closed_cover()
            self.leave_trace()
            for window in (self.root, self.slim_window, self.plates.window, *(p.window for p in self.panels.values()), *(self.pages[n] for n in TABS if self.apart[n].get())):
                onscreen.keep_on_top(window)
            self.plates.styles()
            changed = self.log.poll()
            match = self.log.match
            if match.running != self.was_running:
                self.was_running = match.running
                if match.running and self.chosen and self.no_match():  # another draft was on screen: follow the game
                    self.choose(0)
                if match.playing:  # started in the middle of a game
                    self.open("Tracker", self.collapsed)
            if match.serial != self.mull_serial:  # new opening hand: show it
                self.mull_serial = match.serial
                if not self.strict.get() and ALLOWED.match(match.event):
                    self.open("Mulligan", self.by_hand or self.slim.get())
            if match.playing != self.playing:
                self.playing = match.playing
                if self.auto.get() and not self.by_hand and not self.slim.get():
                    self.collapse(match.playing)
                elif match.playing:  # game under way: follow the library; a window reduced to one line stays so
                    self.open("Tracker", self.collapsed)
            if set_of(self.log.event) not in self.tried | {""} and self.autoupdate.get():  # drafting a set never seen before
                self.update_data()
            if changed:
                save_history(self.log.history)
                if self.log.pack:
                    self.picked = time.time()
                if self.log.pack:  # a live pick: show the draft tab
                    if self.chosen:
                        self.list_drafts()
                        self.choose(0)
                    else:
                        self.redraw()
                    if self.tab != "Missing":
                        self.open("Draft", self.by_hand)
                elif not self.chosen:
                    self.redraw()
                for name in ("Deck", "Missing"):
                    if self.showing(name):
                        self.fill(name)
            if self.showing("Tracker"):
                self.tracker()
            self.after_update()
            self.watch_program()
            self.remember()
            for gallery in (self.gallery, self.deck_gallery, self.hand_gallery):
                gallery.refresh()
        except OSError:
            pass
        except Exception:  # keep running and leave a trace
            self.failed()
        self.job = self.root.after(400, self.tick)

    def remember(self):
        """Save position and options whenever they change, not only on a clean exit."""
        if self.root.state() != "normal":
            return
        height = self.full_height if self.collapsed else self.root.winfo_height() / self.scale
        x, y = map(int, re.search(r"\+(-?\d+)\+(-?\d+)$", self.root.geometry()).groups())  # with the title bar, or the window creeps down
        if self.collapsed and self.full_spot:
            x, y = self.full_spot
        for name in TABS:
            if self.apart[name].get():
                self.note_place(name)
        data = {"welcomed": self.welcomed, "agreed": TERMS if self.agreed else 0, "pictures": self.pictures.get(), "widths": {k: round(v) for k, v in self.widths.items()}, "size": self.size.get(),
                "apart": [n for n in TABS if self.apart[n].get()], "places": {k: list(v) for k, v in self.places.items()}, "x": x, "y": y, "height": height, "alpha": round(self.alpha.get(), 2),
                "order": self.sort.get(), "compact": self.compact.get(), "shrink": self.auto.get(), "mtga": self.folder, "autoupdate": self.autoupdate.get(), "autocheck": self.autocheck.get(), "real_cards": self.real.get(), "follow_arena": self.follow.get(), "prefer_splash": self.push.get(), "copies_cost": self.copies.get(), "pick_needs": self.needs.get(), "weigh_splash": self.weigh.get(), "pieces": self.pieces.get(), "slim_why": self.why_on.get(), "track_heads": self.cols_on.get(), "foe_past": self.past_on.get(), "track_side": self.side_on.get(), "list_rows": self.list_rows.get(), "strict": self.strict.get(),
                "slim": self.slim.get(), "plates": self.plates_on.get(), "tag": self.tag_on.get(), "keep_all": self.keep_all.get(), "deck_view": self.deck_view.get(), "bottom": self.bottom, "slim_place": self.slim_place, "deck_place": self.deck_place, "deck_list": self.deck_on.get(), "track_place": self.track_place, "track_list": self.track_on.get(), "track_small": self.track_small, "hover": self.hover_on.get(), "pie": self.pie_on.get(), "panels": {n: p.data() for n, p in self.panels.items()}, "fixes": self.fixes, "anchors": self.anchors, "small": sorted(self.small)}
        if data != getattr(self, "saved", None) and self.root.winfo_height() > 1:
            self.saved = data
            with open(SETTINGS, "w") as f:
                json.dump(data, f)

    def startup(self, on):
        try:
            winstart.set_startup(on)
        except OSError as error:
            messagebox.showwarning(APP_NAME, f"Windows did not allow the change to the startup programs: {error}", parent=self.root)

    def set_follow(self):
        self.startup(self.follow.get())
        if self.follow.get():
            icon, shut = ("next to the clock", "Quit") if self.tray else ("in the taskbar", "Close window")
            messagebox.showinfo(APP_NAME, f"From now on the overlay starts with Windows, reduced to an icon {icon}, opens with Arena and goes back to the icon when Arena closes."
                                f"\nThe X reduces it to the icon. To close it for good: gear menu > Quit overlay, or right click the icon > {shut}.", parent=self.root)

    def leave(self):
        """The X: wait in the taskbar when following Arena; closed from the taskbar, or without that option, quit."""
        if (self.tray and self.tray.shown or self.follow.get()) and not self.away():
            self.remember()
            self.hide()
        else:
            self.close()

    def hide(self):
        self.show_windows(False)
        self.frame(self.root, True)  # a window without a title bar cannot become an icon
        if self.tray and self.tray.shown:
            self.root.withdraw()  # only the icon next to the clock
        else:
            self.root.iconify()  # always leaves an icon: an invisible program could not be closed

    def away(self):
        """In the taskbar or next to the clock."""
        return self.root.state() in ("iconic", "withdrawn")

    def tray_events(self):
        self.tray_job = self.root.after(200, self.tray_events)
        while not self.tray.events.empty():
            choice = self.tray.events.get()
            if choice == "quit":
                return self.close()
            self.appear()
            self.collapse(False)
            if choice == "switch":
                self.slim.set(not self.slim.get())
                self.all_windows()
            elif choice == "update":
                self.program_update()

    def appear(self):
        self.root.deiconify()
        self.root.attributes("-topmost", True)
        self.root.lift()
        self.show_windows(True)

    def follow_arena(self):
        """Every few seconds: appear when Arena opens, hide when it closes."""
        if winstart.asked_to_show():  # started a second time: the player cannot find it, so the whole window, on a screen
            self.appear()
            self.collapse(False)
            self.root.update_idletasks()
            if not self.on_screen(self.root.winfo_x(), self.root.winfo_y()):
                self.root.geometry("+40+80")
            self.alpha.set(max(self.alpha.get(), 0.6))
            self.apply_alpha()
        if time.time() - self.looked < 3:
            return
        self.looked, before, now = time.time(), self.arena, winstart.arena_running()
        if now is None or now == before:
            return
        self.arena = now
        if self.follow.get():
            if now:
                self.appear()
            elif not self.away():
                self.remember()
                self.hide()

    def close(self):
        self.remember()
        if self.tray:
            self.root.after_cancel(self.tray_job)
            self.tray.close()
        self.root.after_cancel(self.job)
        self.root.after_cancel(self.card_job)
        if self.line_job:
            self.root.after_cancel(self.line_job)
        if self.updating:
            self.worker.terminate()
        self.root.destroy()

def selftest(options, report):
    """Build check: opens the program with empty data, tries the icon next to the clock, writes what happened."""
    global DATA, SETTINGS, IMAGES, DRAFTS, RATINGS
    DATA = os.path.abspath(report) + " data"
    os.makedirs(DATA, exist_ok=True)
    SETTINGS, IMAGES, DRAFTS, RATINGS = (os.path.join(DATA, n) for n in ("settings.json", "images", "drafts.json", "my_ratings.json"))
    result = {"build": selfupdate.BUILD, "frozen": winstart.FROZEN}
    try:
        import PIL._tkinter_finder, PIL.ImageTk, UnityPy
        messagebox.showinfo = messagebox.showwarning = lambda *a, **k: None  # nobody is there to press OK
        messagebox.askyesno = lambda *a, **k: False
        app = App(options)
        def step(todo, wait):
            app.root.update()
            todo()
            end = time.time() + wait
            while time.time() < end:
                app.root.update()
                time.sleep(0.05)
        step(lambda: None, 3)
        result["tray"] = bool(app.tray and app.tray.shown)
        if app.tray:
            app.tray.shown = True  # a machine without a notification area still checks the hiding
        step(app.leave, 1)
        result["after_x"] = app.root.state()
        step(lambda: app.tray.events.put("open"), 1)
        result["after_open"] = app.root.state()
        was = app.slim.get()
        step(lambda: app.tray.events.put("switch"), 1)
        result["switched"] = app.slim.get() != was
        step(lambda: app.tray.events.put("quit"), 0)
        result["errors"] = open(os.path.join(DATA, "error.log"), encoding="utf-8").read() if os.path.exists(os.path.join(DATA, "error.log")) else ""
    except Exception:
        result["errors"] = traceback.format_exc()
    with open(report, "w", encoding="utf-8") as f:
        json.dump(result, f)

if __name__ == "__main__":
    multiprocessing.freeze_support()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--log", default=LOG)
    parser.add_argument("--db-dir")
    parser.add_argument("--wait", action="store_true", help="stay hidden until Arena opens")
    parser.add_argument("--selftest", metavar="REPORT", help=argparse.SUPPRESS)
    parser.add_argument("--trace", metavar="FILE", help=argparse.SUPPRESS)  # for tests: a line whenever Arena or what is shown changes
    options = parser.parse_args()
    if options.selftest:
        selftest(options, options.selftest)
    elif winstart.first_instance():
        winstart.asked_to_show()  # drop an old request
        if pointer():
            if not winstart.FROZEN:  # the installed program never touches what a script copy left
                move_old_data(os.environ["LOCALAPPDATA"])
            if not chosen_data():
                use_data(os.path.dirname(pointer())) if options.wait else ask_data()
            DATA = chosen_data() or HERE
            SETTINGS, IMAGES, DRAFTS, RATINGS = (os.path.join(DATA, n) for n in ("settings.json", "images", "drafts.json", "my_ratings.json"))
        App(options).root.mainloop()
    elif not options.wait:
        winstart.ask_to_show()
