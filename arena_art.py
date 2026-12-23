"""Card pictures built from the files Arena already has: illustration from its asset bundles, text from its card database.
The layout is the overlay's own, not the printed card. Needs Pillow and UnityPy."""
from updater import read_only
import glob, io, os, re, sqlite3, warnings
try:
    from PIL import Image, ImageDraw, ImageFont, ImageOps
    import UnityPy
    UnityPy.config.FALLBACK_UNITY_VERSION = "2022.3.0f1"  # Arena strips the version from its bundles
except ImportError:
    UnityPy = None
COLORS = {"W": "#f6efcf", "U": "#a9d3ee", "B": "#b9aeb0", "R": "#eda58c", "G": "#a3cfa4"}  # mana symbols
FRAMES = {"W": "#e9e2c4", "U": "#2f7fb8", "B": "#4a4547", "R": "#c4553a", "G": "#3f7f4d", "gold": "#c9a94e", "": "#8d979f"}
PAPER = {"W": "#fbf8ec", "U": "#e3eff7", "B": "#dfdad9", "R": "#f8e3da", "G": "#e1eee1", "gold": "#f6edcf", "": "#e6e9ec"}
key = lambda name: re.sub(r"[^\w]", "", re.sub(r"<[^>]+>", "", name).split(" // ")[0].lower())
symbols = lambda cost: [s.strip("()") for s in re.findall(r"o(\([^)]*\)|\d+|[^o])", cost or "")]
plain = lambda s: re.sub(r"<[^>]+>", "", s)
marked = lambda s: re.sub(r"<[^>]+>", "", re.sub(r"\{(o[^}]*)\}", lambda m: "".join(f"\x01{x}\x02" for x in symbols(m[1])), s))  # \x01T\x02 = a symbol

def font(size, bold=False):
    for name in ("georgiab.ttf", "timesbd.ttf", "DejaVuSerif-Bold.ttf") if bold else ("georgia.ttf", "times.ttf", "DejaVuSerif.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default(size)

def mana(draw, x, y, size, symbol):
    """One round mana or tap symbol with its top left corner at x, y."""
    parts = [c for c in symbol if c in COLORS]
    draw.ellipse((x, y, x + size, y + size), fill=COLORS[parts[0]] if parts else "#cfccc6", outline="#2a2a2a", width=max(1, size // 18))
    if len(parts) > 1:  # hybrid: second half in the other colour
        draw.pieslice((x + 1, y + 1, x + size - 1, y + size - 1), -45, 135, fill=COLORS[parts[1]])
    if symbol == "T":  # tap: a turning arrow
        a, w = size * 0.27, max(2, size // 9)
        draw.arc((x + a, y + a, x + size - a, y + size - a), 150, 20, fill="black", width=w)
        tip = (x + size - a - w / 2, y + size * 0.62)
        draw.polygon((tip, (tip[0] - size * 0.17, tip[1] - size * 0.16), (tip[0] + size * 0.15, tip[1] - size * 0.18)), fill="black")
    else:
        draw.text((x + size / 2, y + size / 2), symbol, font=font(round(size * (0.62 if len(symbol) == 1 else 0.4)), True), fill="black", anchor="mm")

def pieces(word):
    return [(part, bool(i % 2)) for i, part in enumerate(re.split(r"\x01([^\x02]*)\x02", word)) if part]

def length(draw, word, face, size):
    return sum(size + 2 if symbol else draw.textlength(part, font=face) for part, symbol in pieces(word))

def wrap(draw, text, face, size, width):
    """Lines as lists of words, None between paragraphs."""
    lines, space = [], draw.textlength(" ", font=face)
    for paragraph in filter(None, text.split("\n")):
        line, used = [], 0
        for word in paragraph.split():
            need = length(draw, word, face, size)
            if line and used + space + need > width:
                lines.append(line)
                line, used = [], 0
            used += need + (space if line else 0)
            line.append(word)
        lines += [line, None]
    return lines[:-1]

class ArenaArt:
    def __init__(self, db_files):
        self.db_path, self.index, self.files = db_files[0] if db_files else None, None, {}

    def load(self):
        """Name -> card (the FRA/TRK printing first) and art id -> bundle file, read once."""
        self.index = {}
        folder = os.path.join(os.path.dirname(os.path.dirname(self.db_path)), "AssetBundle")
        for path in glob.glob(os.path.join(folder, "*_CardArt_*.mtga")):
            found = re.match(r"(\d+)_CardArt_", os.path.basename(path))
            if found:
                self.files[int(found[1])] = path
        db = read_only(self.db_path)
        for name, grp in db.execute("SELECT l.Loc, c.GrpId FROM Cards c JOIN Localizations_enUS l ON l.LocId = c.TitleId "
                                    "WHERE c.IsToken = 0 ORDER BY c.ExpansionCode IN ('TRK','FRA') DESC, c.IsPrimaryCard DESC"):
            self.index.setdefault(key(name), grp)
        db.close()

    def art(self, art_id):
        best = None
        if art_id in self.files:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                for obj in UnityPy.load(self.files[art_id]).objects:
                    if obj.type.name == "Texture2D":
                        image = obj.read().image
                        if best is None or image.width > best.width:
                            best = image
        return best and best.convert("RGB")

    def render(self, name):
        """JPEG bytes of the card, or None when Arena has no data or illustration for it."""
        if UnityPy is None or not self.db_path:
            return None
        if self.index is None:
            self.load()
        grp = self.index.get(key(name))
        if grp is None:
            return None
        db = read_only(self.db_path)
        loc = lambda i: next((r[0] for r in db.execute("SELECT Loc FROM Localizations_enUS WHERE LocId = ? ORDER BY Formatted LIMIT 1", (i,))), "")
        type_id, sub_id, abilities, power, toughness, cost, art_id, artist = db.execute(
            "SELECT TypeTextId, SubtypeTextId, AbilityIds, Power, Toughness, OldSchoolManaText, ArtId, ArtistCredit FROM Cards WHERE GrpId = ?", (grp,)).fetchone()
        rules = "\n".join(marked(loc(int(p.split(":")[-1]))) for p in str(abilities or "").split(",") if p.split(":")[-1].isdigit())
        kind = " \u2014 ".join(x for x in (plain(loc(type_id)), plain(loc(sub_id))) if x)
        db.close()
        art = self.art(art_id)
        if art is None:
            return None
        price = symbols(cost)
        made = "".join(re.findall(r"\x01([WUBRG])\x02", rules)) if "Land" in kind else ""
        colors = {c for symbol in price or [made] for c in symbol if c in COLORS}
        tone = "gold" if len(colors) > 1 else next(iter(colors), "")
        high = 330  # the art box of a card, about 1.37 wide
        line_y = 84 + high  # top of the type line
        scale = 2  # drawn double and reduced, for smooth edges
        card = Image.new("RGB", (488 * scale, 680 * scale), "#0b0b0c")
        draw = ImageDraw.Draw(card)
        at = lambda *box: tuple(v * scale for v in box)
        draw.rounded_rectangle(at(16, 16, 472, 648), 16 * scale, fill=FRAMES[tone])
        for box in ((22, 24, 466, 70), (22, line_y, 466, line_y + 38)):
            draw.rounded_rectangle(at(*box), 9 * scale, fill=PAPER[tone], outline="#1c1c1c", width=scale)
        draw.rectangle(at(26, line_y + 42, 462, 634), fill=PAPER[tone], outline="#1c1c1c", width=scale)
        x = 460
        for symbol in reversed(price):
            x -= 31
            mana(draw, x * scale, 33 * scale, 28 * scale, symbol)
        fit = lambda text, size, room: next((f for f in (font(n * scale, True) for n in range(size, 11, -1))
                                             if draw.textlength(text, font=f) <= room * scale), font(11 * scale, True))
        title = name.split(" // ")[0]
        draw.text(at(32, 47), title, font=fit(title, 25, x - 40), fill="black", anchor="lm")
        if art.width == 2 * art.height:  # stored squeezed into a power-of-two texture: stretch back, nothing cut
            picture = art.resize(at(436, high), Image.LANCZOS)
        else:
            picture = ImageOps.fit(art, at(436, high), Image.LANCZOS)
        card.paste(picture, at(26, 77))
        draw.rectangle(at(26, 77, 462, 77 + high), outline="#1c1c1c", width=scale)
        draw.text(at(32, line_y + 19), kind, font=fit(kind, 20, 424), fill="black", anchor="lm")
        body = power not in (None, "")
        room = (584 if not body else 566) - line_y  # keep clear of power and toughness
        for size in range(23, 11, -1):
            face, step = font(size * scale), round(size * 1.2)
            lines = wrap(draw, rules, face, size * scale, 416 * scale)
            tall = sum(step if line is not None else step // 3 for line in lines)
            if tall <= room:
                break
        y = line_y + 48 + max(0, (room - tall) // 2 if len(lines) < 6 else 0)
        for line in lines:
            if line is None:
                y += step // 3
                continue
            x = 36 * scale
            for word in line:
                for part, symbol in pieces(word):
                    if symbol:
                        mana(draw, x, y * scale, size * scale, part)
                        x += size * scale + 2
                    else:
                        draw.text((x, (y + step / 2) * scale), part, font=face, fill="black", anchor="lm")
                        x += draw.textlength(part, font=face)
                x += draw.textlength(" ", font=face)
            y += step
        if body:
            draw.rounded_rectangle(at(384, 614, 470, 654), 9 * scale, fill=PAPER[tone], outline="#1c1c1c", width=2 * scale)
            draw.text(at(427, 634), f"{power}/{toughness}", font=font(25 * scale, True), fill="black", anchor="mm")
        draw.text(at(24, 662), f"{artist or ''}  |  Arena art", font=font(13 * scale), fill="#d8d8d8", anchor="lm")
        card = card.resize((488, 680), Image.LANCZOS)
        out = io.BytesIO()
        card.save(out, "JPEG", quality=90)
        return out.getvalue()
