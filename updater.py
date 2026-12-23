"""Builds card statistics from 17Lands public datasets (CC BY 4.0, 17lands.com/public_datasets).
Only GIH win rate and average pick come from there; the other columns of an existing CSV are kept as they are."""
import csv, gzip, io, json, os, pathlib, re, sqlite3, urllib.error, urllib.request
from email.utils import parsedate_to_datetime

BASE = "https://data.17landscapes.com/analysis_data"
AGENT = {"User-Agent": "VexistoCompanion/1.0"}
FIELDS = "card,colors,rarity,copies,pod_pick,l17_pick,earlier_by,gih_wr,late_pct,early_takers,stay_pct,new_color_takers,join_pct".split(",")
MIN_GAMES = 200

def read_only(path):
    """Arena's files are only ever read: SQLite refuses any change on this connection."""
    return sqlite3.connect(pathlib.Path(path).resolve().as_uri() + "?mode=ro", uri=True, timeout=2)

def color_of(name, files):
    for path in files:
        try:
            db = read_only(path)
            row = db.execute("SELECT c.Colors FROM Cards c JOIN Localizations_enUS l ON l.LocId = c.TitleId "
                             "WHERE l.Loc = ? AND c.IsToken = 0 LIMIT 1", (name.split(" // ")[0],)).fetchone()
            db.close()
        except sqlite3.Error:
            continue
        if row:
            return "".join("WUBRG"[int(v) - 1] for v in re.findall(r"[1-5]", str(row[0] or ""))) or "C"
    return ""

def dataset(code):
    """Name of a set in 17Lands file names: FRA, but Cube_-_Powered."""
    return "_".join(word.capitalize() for word in code.split("_")) if code.startswith("cube") else code.upper()

def url(kind, code, event):
    return f"{BASE}/{kind}_data/{kind}_data_public.{dataset(code)}.{event}.csv.gz"

def find(code):
    """(event name, publication time) of the newest Premier Draft dataset, or None if there is none yet."""
    for event in ("PremierDraftCombined", "PremierDraft"):
        try:
            with urllib.request.urlopen(urllib.request.Request(url("game", code, event), headers=AGENT, method="HEAD"), timeout=30) as r:
                return event, parsedate_to_datetime(r.headers["Last-Modified"]).timestamp()
        except urllib.error.HTTPError as error:
            if error.code not in (403, 404):
                raise

def rows_of(kind, code, event, progress, columns=()):
    """Header, then rows. With columns, only the start of each line is parsed if they all sit there (much faster)."""
    with urllib.request.urlopen(urllib.request.Request(url(kind, code, event), headers=AGENT), timeout=120) as r:
        text = io.TextIOWrapper(gzip.GzipFile(fileobj=r), encoding="utf-8", newline="")
        head = next(csv.reader([text.readline()]))
        yield head
        short = columns and max(map(head.index, columns)) < 20
        rows = (next(csv.reader([line[:1000]])) for line in text) if short else csv.reader(text)
        for count, row in enumerate(rows, 1):
            if count % 50000 == 0:
                progress(f"{code.upper()}: reading {kind} data, {count:,} rows")
            yield row

def facts_of(names, files):
    """{card: (is a land, is a creature, mana value, coloured symbols)} from Arena's card database."""
    import advisor
    found = {}
    for path in files:
        try:
            db = read_only(path)
            for name in names:
                row = db.execute("SELECT c.TypeTextId, c.OldSchoolManaText FROM Cards c JOIN Localizations_enUS l ON l.LocId = c.TitleId "
                                 "WHERE l.Loc = ? AND c.IsToken = 0 ORDER BY c.IsPrimaryCard DESC LIMIT 1", (name.split(" // ")[0],)).fetchone()
                if row:
                    kind = db.execute("SELECT Loc FROM Localizations_enUS WHERE LocId = ? ORDER BY Formatted LIMIT 1", (row[0],)).fetchone()
                    value, pips = advisor.symbols(row[1])
                    found[name] = ("Land" in (kind or [""])[0], "Creature" in (kind or [""])[0], value, pips)
            db.close()
            break
        except sqlite3.Error:
            continue
    return found

def pair_of(colors):
    return "".join(c for c in "WUBRG" if c in colors)

def shrink(value, games, trust):
    """Few games say little: pull the difference towards zero."""
    return value * games / (games + trust)

STRONG = 0.58  # players of this usual win rate or more
SPREAD, BETWEEN = 3.0, 0.35  # how much the real cost of a second copy differs from card to card and from group to group (points squared, measured on FRA and TRK)

def group_of(fact):
    """'c2' = creature of cost 2 or less, 's5' = other spell of cost 5 or more ('any' in the file = the whole set)."""
    return ("c" if fact[1] else "s") + str(min(max(fact[2], 2), 5))

def copies_cost(stats, names, known):
    """What a second copy in hand loses, in win-rate points: decks with 2+ copies, lift of the first copy seen minus lift of the second.
    One card alone is too noisy: groups are pulled towards the average of the set and cards towards their group, as far as their games ask."""
    found, groups = [], {}
    for k, (none, one, more) in enumerate(stats):
        if known[k] is None or known[k][0] or min(none[0], one[0], more[0]) < 200:  # lands and cards Arena's database does not know are left out
            continue
        r = [100 * x[1] / x[0] for x in (none, one, more)]
        found.append((k, 2 * r[1] - r[0] - r[2], 2500 * (1 / none[0] + 4 / one[0] + 1 / more[0]), more[0]))
    for k, drop, noise, _ in found:
        for g in (group_of(known[k]), "any"):
            x = groups.setdefault(g, [0.0, 0.0, 0])
            x[0], x[1], x[2] = x[0] + drop / noise, x[1] + 1 / noise, x[2] + 1
    if "any" not in groups:
        return {"groups": {}, "cards": {}, "games": 0}
    whole = groups["any"][0] / groups["any"][1]
    mean = {g: (x[0] / x[1] * BETWEEN + whole / x[1]) / (BETWEEN + 1 / x[1]) for g, x in groups.items()}
    mean["any"] = whole
    out = {"groups": {g: round(v, 2) for g, v in mean.items()}, "cards": {}, "games": sum(f[3] for f in found)}
    for k, drop, noise, _ in found:
        base = mean[group_of(known[k])]
        out["cards"][names[k]] = round((drop * SPREAD + base * noise) / (SPREAD + noise), 2)
    return out
MIXES = (0, 0.5, 1, 2, 4, 8, 16)

def learn(strong, names, known, rate, arch):
    """What strong players do: how often a card they own makes the deck, the shape of their decks, cards often together. Then a test on decks kept aside."""
    study, exam = [d for i, d in enumerate(strong) if i % 5], strong[::5]
    owned, shapes, pairs, alone, decks = {}, {}, {}, {}, {}
    for pair, splash, cards in study:
        allowed, spells = set(pair), []
        shape = [0, 0, 0, 0]  # creatures, spells of cost 2 or less, lands, total cost
        for k, main, rest in cards:
            if known[k] is None:
                continue
            land, creature, value, pips = known[k]
            if land:
                shape[2] += main
                continue
            shape[0] += main * creature
            shape[1] += main * (value <= 2)
            shape[3] += main * value
            if main:
                spells.append(k)
            if all(p & allowed for p in pips):
                x = owned.setdefault((pair, k), [0, 0])
                x[0] += main
                x[1] += main + rest
        shapes.setdefault(pair, []).append(shape)
        decks[pair] = decks.get(pair, 0) + 1
        for a, k in enumerate(spells):
            alone[(pair, k)] = alone.get((pair, k), 0) + 1
            for other in spells[a + 1:]:
                pairs[(pair, k, other)] = pairs.get((pair, k, other), 0) + 1
    out = {"play": {}, "shape": {}, "often": [], "decks": len(strong), "share": {}, "pairs": decks}
    for (pair, k), n in alone.items():  # in how many decks of these colours the card is played
        if decks[pair] >= 50 and n / decks[pair] >= 0.005:
            out["share"].setdefault(names[k], {})[pair] = round(n / decks[pair], 3)
    for (pair, k), (main, total) in owned.items():
        if total >= 15:
            out["play"].setdefault(names[k], {})[pair] = round((main + 3.5) / (total + 5), 2)  # five imaginary copies played 70% of the time
    low = lambda values: sorted(values)[len(values) // 10]
    for pair, found in shapes.items():
        if len(found) >= 50:
            count = len(found)
            sixteen = [x[3] / max(40 - x[2], 1) for x in found if x[2] <= 16]
            out["shape"][pair] = {"creatures": low([x[0] for x in found]), "cheap": low([x[1] for x in found]), "lands": round(sum(x[2] for x in found) / count, 1),
                                  "usual": round(sum(x[0] for x in found) / count, 1), "light": round(len(sixteen) / count, 2),
                                  "light_cost": round(sum(sixteen) / len(sixteen), 2) if len(sixteen) >= 20 else 0, "decks": count}
    often = {}
    for (pair, a, b), n in pairs.items():  # inside the same two colours, or every on-colour pair would look like a synergy
        usual = alone[(pair, a)] * alone[(pair, b)] / decks[pair]
        x = often.setdefault((a, b), [0, 0.0])
        x[0] += n
        x[1] += usual
    for (a, b), (n, usual) in often.items():
        if n >= 40 and n >= 1.3 * usual and n - usual >= 5 * usual ** 0.5:
            out["often"].append([names[a], names[b], round(n / usual, 1)])
    out["often"].sort(key=lambda x: -x[2])
    # the test: rebuild the decks kept aside from their own card pools and count the spells that differ
    best, errors = 0, {}
    tested = [d for d in exam if not d[1] and d[0] in out["shape"]][:1500]
    for mix in MIXES if tested else ():
        wrong = 0
        for pair, _, cards in tested:
            shape, choice, real = out["shape"][pair], [], {}
            for k, main, rest in cards:
                if known[k] is None or known[k][0] or not all(p & set(pair) for p in known[k][3]):
                    continue
                worth = (rate[names[k]] if rate[names[k]] is not None else 50.0) + arch.get(names[k], {}).get(pair, 0.0)
                score = worth + mix * 10 * (out["play"].get(names[k], {}).get(pair, 0.7) - 0.7)
                real[k] = main
                choice += [(score, k, known[k][1], known[k][2] <= 2)] * (main + rest)
            choice.sort(key=lambda x: (-x[0], x[1]))
            size = sum(real.values())
            deck, bench = choice[:size], choice[size:]
            for test, least in ((2, shape["creatures"]), (3, shape["cheap"])):
                while sum(x[test] for x in deck) < least:
                    add, drop = next((x for x in bench if x[test]), None), next((x for x in reversed(deck) if not x[test]), None)
                    if not add or not drop:
                        break
                    deck[deck.index(drop)] = add
                    bench[bench.index(add)] = drop
            mine = {}
            for x in deck:
                mine[x[1]] = mine.get(x[1], 0) + 1
            wrong += sum(max(n - mine.get(k, 0), 0) for k, n in real.items())
        errors[mix] = round(wrong / len(tested), 2)
        if errors[mix] < errors[best] - 1e-9:
            best = mix
    out["mix"], out["check"], out["tested"] = best, errors, len(tested)
    return out

def analyse(code, event, progress, files=()):
    """(GIH win rate per card, deck data): everything is measured on the decks of the public dataset."""
    rows = rows_of("game", code, event, progress)
    head = next(rows)
    at = {n: i for i, n in enumerate(head)}
    names = [n[len("drawn_"):] for n in head if n.startswith("drawn_")]
    cards = [(k, at["opening_hand_" + n], at["drawn_" + n], at.get("deck_" + n)) for k, n in enumerate(names)]
    full = {"main_colors", "splash_colors"} <= set(at) and all(c[3] is not None for c in cards)
    skill = at.get("user_game_win_rate_bucket")
    total = [[0, 0] for _ in names]  # games, wins
    facts = facts_of(names, files)
    known = [facts.get(n) for n in names]
    side = [at.get("sideboard_" + n) for n in names]
    once = [at[c] for c in ("draft_id", "build_index") if c in at]
    arch, split, seen_decks, strong = {}, {}, set(), []
    again = [[[0, 0.0], [0, 0.0], [0, 0.0]] for _ in names]  # decks with 2+ copies: games and wins above the player's level with 0, 1, 2+ copies seen
    for row in rows:
        won, seen, deck, twice = row[at["won"]] == "True", [], [], []
        for k, hand, drawn, main in cards:
            if row[hand] != "0" or row[drawn] != "0":
                n = int(row[hand]) + int(row[drawn])
                total[k][0] += n
                total[k][1] += n * won
                seen.append(k)
            else:
                n = 0
            if full and row[main] != "0":
                deck.append(k)
                if row[main] != "1":
                    twice.append((k, min(n, 2)))
        if not full or len(row[at["main_colors"]]) != 2:
            continue
        pair = pair_of(row[at["main_colors"]])
        level = float(row[skill]) if skill is not None and row[skill] else 0.55
        for k, n in twice:
            again[k][n][0] += 1
            again[k][n][1] += won - level
        group = split.setdefault(pair, [[0, 0, 0.0], [0, 0, 0.0]])[bool(row[at["splash_colors"]])]  # games, wins, wins expected from the player's level
        group[0] += 1
        group[1] += won
        group[2] += level
        for k in seen:
            x = arch.setdefault((pair, k), [0, 0])
            x[0] += 1
            x[1] += won
        mark = tuple(row[i] for i in once) if once else len(seen_decks)
        if level >= STRONG and mark not in seen_decks and None not in side and facts:  # each deck of a strong player once
            seen_decks.add(mark)
            strong.append((pair, bool(row[at["splash_colors"]]), [(k, int(row[cards[k][3]]), int(row[side[k]] or 0)) for k in range(len(names))
                                                                 if row[cards[k][3]] != "0" or row[side[k]] not in ("0", "")]))
    rate = {names[k]: round(100 * w / n, 1) if n >= MIN_GAMES else None for k, (n, w) in enumerate(total)}
    if not full or not split:
        return rate, None
    data = {"v": 3, "arch": {}, "splash": {}}
    for (pair, k), (n, w) in arch.items():
        if rate[names[k]] is not None:
            diff = shrink(100 * w / n - rate[names[k]], n, 1000)
            if abs(diff) >= 0.2:
                data["arch"].setdefault(names[k], {})[pair] = round(diff, 2)
    data.update(learn(strong, names, known, rate, data["arch"]))
    data["copies"] = copies_cost(again, names, known)
    for pair, (pure, splash) in split.items():
        if min(pure[0], splash[0]) >= 500:
            gap = 100 * ((splash[1] - splash[2]) / splash[0] - (pure[1] - pure[2]) / pure[0])
            data["splash"][pair] = [round(100 * pure[1] / pure[0], 1), round(100 * splash[1] / splash[0], 1), pure[0], splash[0], round(gap, 2)]
    data["games"] = sum(side[0] for sides in split.values() for side in sides)
    return rate, data

def average_pick(code, event, progress):
    rows = rows_of("draft", code, event, progress, ("pick", "pick_number"))
    head = next(rows)
    pick, number, total, count = head.index("pick"), head.index("pick_number"), {}, {}
    for row in rows:
        total[row[pick]] = total.get(row[pick], 0) + int(row[number]) + 1
        count[row[pick]] = count.get(row[pick], 0) + 1
    return {n: round(total[n] / count[n], 2) for n in total}

def current(path):
    """A synergy file made by this version of the program."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
            return data.get("v") == 3 and "share" in data and "copies" in data
    except (OSError, ValueError):
        return False

def update(code, path, files, progress=lambda text: None):
    """Rewrites path if 17Lands published data newer than the file. Returns a line saying what happened."""
    found = find(code)
    if not found:
        return f"{code.upper()}: no public dataset yet (17Lands publishes it about 3 weeks after release)"
    event, published = found
    extra = path.replace("_cards.csv", "_synergy.json")
    fresh = os.path.exists(path) and published <= os.path.getmtime(path)
    if fresh and current(extra) and published <= os.path.getmtime(extra):
        return f"{code.upper()}: your data is already newer than the public dataset"
    win, data = analyse(code, event, progress, files)
    if data:
        with open(extra + ".tmp", "w", encoding="utf-8") as f:
            json.dump(data, f, separators=(",", ":"))
        os.replace(extra + ".tmp", extra)
    if fresh:
        return f"{code.upper()}: updated from {data['games']:,} games, {data['decks']:,} decks of strong players; test on {data['tested']:,} of them: {data['check'].get(0, 0)} spells different with win rate only, {data['check'].get(data['mix'], 0)} now" if data else f"{code.upper()}: this dataset has no deck data"
    picks = average_pick(code, event, progress)
    old = []
    if os.path.exists(path):
        with open(path, encoding="utf-8", newline="") as f:
            old = list(csv.DictReader(f))
    by_name = {r["card"].split(" // ")[0]: r for r in old}
    for name, value in win.items():
        row = by_name.get(name.split(" // ")[0])
        if row is None:
            row = dict.fromkeys(FIELDS, "")
            row.update(card=name, colors=color_of(name, files))
            old.append(row)
        if value is not None:
            row["gih_wr"] = value
        if name in picks:
            row["l17_pick"] = picks[name]
    with open(path + ".tmp", "w", encoding="utf-8", newline="") as f:
        out = csv.DictWriter(f, FIELDS, extrasaction="ignore")
        out.writeheader()
        out.writerows(old)
    os.replace(path + ".tmp", path)
    return f"{code.upper()}: updated {len(win)} cards from 17Lands"

def run(jobs, files, base, answers):
    """Separate process: sends ("progress", text) while working and ("done", summary) at the end."""
    global BASE
    BASE, lines = base, []
    for code, path in jobs:
        try:
            lines.append(update(code, path, files, lambda text: answers.put(("progress", text))))
        except Exception as error:  # offline or a changed file format: the data already there stays
            lines.append(f"{code.upper()}: update failed ({error})")
    answers.put(("done", "\n".join(lines)))
