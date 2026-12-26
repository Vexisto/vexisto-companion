"""Pick suggestion and deck builder: heuristics on top of 17lands win rates; a second opinion, not a verified model."""
import functools, itertools, math, re
COLORS = "WUBRG"
NAMES = {"W": "Plains", "U": "Island", "B": "Swamp", "R": "Mountain", "G": "Forest"}
REMOVAL = re.compile(r"destroy target (\w+ )?(creature|nonland)|damage to (any target|target creature)|exile (up to one )?target "
                     r"(nonland|creature|permanent an opponent)|target creature gets -|enchanted creature gets -|fights? target", re.I)

INTERACT = re.compile(r"return (up to one )?target (creature|nonland permanent)[^.]*to (its|their) owner's hand|counter target|stun counters? on|doesn't untap during"
                      r"|exile target [^.]*until|damage equal to (its|their) power to target", re.I)  # answers that are not removal: bounce, counterspells, stun, lock, exile until
# A removal effect that happens only if you first give something up is an answer only some of the time: it counts as half, like INTERACT.
CONDITIONAL = re.compile(r"may (sacrifice|pay|discard)[^.]*\.\s*(when|if) you do[^.]*\.", re.I)
TRICK = re.compile(r"target (artifact or )?creature you control (gets \+|gains (hexproof|indestructible))|\+1/\+1 counter on target creature you control|target creature gets \+", re.I)
NEEDS = True  # gear menu: the pick looks at how many creatures and how much interaction your colours already hold
SPLASH = True  # gear menu: a splash card is weighed by how often its colour would be there
PIECES = True  # gear menu: a card that makes a Planet or another piece giving any colour counts as half a source

def removes(text):
    """Unconditional removal."""
    return bool(REMOVAL.search(CONDITIONAL.sub("", text)))

def trick(types, text):
    """A combat trick: an instant that only helps if you already have a creature."""
    return "4" in types and not removes(text) and bool(TRICK.search(text))  # "4" = instant in Arena's card types

def symbols(cost):
    """'o2oBo(U/R)' -> (mana value, [set of colours per coloured symbol])."""
    value, pips = 0, []
    for s in re.findall(r"o(\([^)]*\)|\d+|[A-Z])", cost or ""):
        if s.isdigit():
            value += int(s)
        elif s != "X":
            value += 1
            found = {c for c in s if c in COLORS}
            if found:
                pips.append(found)
    return value, pips

def fixing(text):
    """'any' = makes every colour by itself, 'search' = fetches a basic land for you, '' = neither (tokens that do it do not count)."""
    own = re.sub(r'"[^"]*"', "", text)
    if re.search(r"Add one mana of any color(?!\. Spend this mana only)", own):
        return "any"
    return "search" if re.search(r"asic landcycling|(?<!may )[Ss]earch your library for a basic land|you may search your library for a basic land", own) else ""

def piece(text):
    """True if the card makes something that gives any colour (the Planet tokens of TRK): the ability stands in quotes."""
    return bool(re.search(r'[Cc]reate[^.]*"[^"]*Add one mana of any color', text))

COPIES = True  # gear menu: more copies of the same card count less
# What a second copy in hand loses, in win-rate points, when the data file has no number for the card (17Lands FRA and TRK together, Dec 2026):
# c = creature, s = other spell, then the cost (2 = two or less, 5 = five or more). Nearly the same everywhere, a little more for cheap creatures.
DROP = {"c2": 2.6, "c3": 2.2, "c4": 1.8, "c5": 2.2, "s2": 2.1, "s3": 1.7, "s4": 1.9, "s5": 2.0, "any": 2.1}
OTHERS = (0.0, 0.385, 0.627, 0.779)  # chance that one of 1, 2, 3 other copies is among the other 15 cards seen in a game

def group_of(kind, value):
    return ("c" if kind == "Creature" else "s") + str(min(max(value, 2), 5))

def again_cost(card, earlier):
    """Points lost by one more copy of a card you already have `earlier` times: both in hand are worth less than twice one."""
    if not COPIES or not earlier or card["kind"] == "Land":
        return 0.0
    drop = card.get("again")
    drop = DROP[group_of(card["kind"], card["value"])] if drop is None else drop
    return max(0.0, min(drop, 6.0)) * OTHERS[min(earlier, 3)]

def repeats(cards):
    """For each card of the list, the cost of being the 2nd, 3rd... copy in it."""
    seen, out = {}, []
    for c in cards:
        out.append(again_cost(c, seen.get(c["name"], 0)))
        seen[c["name"]] = seen.get(c["name"], 0) + 1
    return out

def value_in(card, pair):
    """Value of a card in these two colours: its win rate there, where the dataset has enough games."""
    return card["worth"] + card["arch"].get(pair, 0.0)

def played(card, pair):
    """How often strong players of these colours put the card in the deck when they have it (0.7 = unknown, the usual share)."""
    return card["play"].get(pair, 0.7)

def castable(card, pair):
    return all(p & set(pair) for p in card["pips"])

def power(card):
    return card["worth"] - 45

def trend(points):
    """Straight line through (average pick, GIH): what win rate usually goes with a pick position."""
    if len(points) < 20:
        return None
    mx, my = (sum(p[i] for p in points) / len(points) for i in (0, 1))
    spread = sum((x - mx) ** 2 for x, _ in points)
    slope = sum((x - mx) * (y - my) for x, y in points) / spread if spread else 0
    return my - slope * mx, slope

def worth(gih, pick, trust, line):
    """Card value on the GIH scale: win rate corrected by how early the drafters take it (trust = weight of the pick, 0-1)."""
    usual = line[0] + line[1] * pick if line and pick is not None else None
    if gih is None:
        return usual if usual is not None else 50.0
    return gih if usual is None else (1 - trust) * gih + trust * usual

def color_weights(pool):
    """How much good stuff the pool holds in each colour; weak filler barely counts."""
    weight = {c: 0.0 for c in COLORS}
    for card in pool:
        for color in {c for p in card["pips"] if len(p) == 1 for c in p}:
            weight[color] += max(card["worth"] - 52, 0.5)
    return weight

def lead_pair(pool):
    weight = color_weights(pool)
    top = [c for c in sorted(COLORS, key=weight.get, reverse=True)[:2] if weight[c] > 0]
    return "".join(c for c in COLORS if c in top)

def misfit(card, weight, lead):
    """0 = playable in your colours, 1 = a colour you have nothing in; in between if that colour is nearly as strong as your second."""
    missing = {max(p, key=weight.get) for p in card["pips"] if not p & set(lead)}
    if not lead or not missing or len(lead) == 1 and len(missing) == 1:
        return 0.0
    second = min(weight[c] for c in lead)
    return max(min(1.0, max(0.2, 1 - weight[c] / second)) for c in missing)

def splash_sources(pool, colors):
    """What the pool already holds for a colour outside the main two: 1 for a land, half for a mana creature, a fetcher or a piece maker."""
    total = 0.0
    for c in pool:
        if c["kind"] == "Land":
            total += 0 if c["basic"] else 1 if c["makes"] & colors or c["fix"] else 0.5 if PIECES and c.get("piece") else 0
        else:
            total += 0.5 if c["fix"] or PIECES and c.get("piece") else 0
    return total

def can_splash(card, pool, lead):
    """One symbol outside your colours, and two cards already picked that make or fetch that colour (with the switch: sources worth 1.5)."""
    outside = [p for p in card["pips"] if not p & set(lead)]
    if len(lead) < 2 or len(outside) != 1:
        return False
    if SPLASH:
        return splash_sources(pool, outside[0]) >= 1.5
    return sum(bool(c["makes"] & outside[0]) and not c["basic"] or c["fix"] != "" for c in pool) >= 2

def splash_loss(card, pool, lead):
    """Points a splash card loses: the games in which its colour is missing (sources in the pool plus one basic), the usual cost of a splash deck, the cards already waiting for that colour."""
    outside = [p for p in card["pips"] if not p & set(lead)][0]
    sources = min(splash_sources(pool, outside) + 1, 6.0)
    color = max(outside)
    alone = {"pips": [{color}], "value": card["value"]}
    share = (castable_share(alone, {color: sources}, 17) + castable_share(alone, {color: sources}, 17, True)) / 2
    waiting = sum(c["name"] != card["name"] and c["kind"] != "Land" and not castable(c, lead) and castable(c, lead + color) for c in pool)
    return (1 - share) * max(card["worth"] - STUCK, 0.0) + 0.75 + max(0, waiting - 1), sources

def rank(pack, pool, pick_no, taken, pack_no=0):
    """[(points, index in pack, reasons)], best first. Pack 1 goes by the card alone; from pack 2 colours and what the pool lacks count."""
    weight, lead = color_weights(pool), lead_pair(pool)
    opening = pack_no == 1 or not pack_no and taken < 14  # first pack: no weight for your colours or for what the pool lacks
    commit = 0.0 if opening else max(0.0, min(1.0, (taken - 3) / 17))  # was 25: a card of a colour you hardly have was still suggested halfway through pack 2
    creatures = sum(c["kind"] == "Creature" for c in pool)
    cheap = sum(c["kind"] == "Creature" and c["value"] <= 2 for c in pool)
    mine = [c for c in pool if c["kind"] != "Land" and castable(c, lead)] if len(lead) == 2 else []
    answer = lambda c: 1.0 if c["removal"] else 0.5 if c.get("interact") else 0.0  # removal counts whole; bounce, stun, counterspells and the like count half
    bodies = sum(c["kind"] == "Creature" for c in mine)
    answers = sum(map(answer, mine)) + sum(answer(c) for c in pool if len(lead) == 2 and c["kind"] != "Land" and not castable(c, lead) and can_splash(c, pool, lead))
    ranked = []
    for i, card in enumerate(pack):
        if card["basic"]:
            continue
        score, why = card["worth"], [f"GIH {card['gih']}" if card["gih"] is not None else "no GIH"]
        if card["pod"] is not None:
            why.append(f"usually pick {card['pod']:.1f}")
        off = misfit(card, weight, lead)
        strong = bool(card.get("interact", card["removal"])) or card["worth"] >= 59
        splash = off > 0 and card["worth"] >= (56 if strong and SPLASH else 57) and can_splash(card, pool, lead)
        if splash and SPLASH:
            loss, sources = splash_loss(card, pool, lead)
            off = min(off, max(loss / 10, 0.0 if strong else 0.5 * off))  # the full weighing for bombs and answers; another card keeps half the penalty
        elif splash:
            off *= 0.5
        score -= 10 * commit * off
        if card["pips"] and lead and taken >= 4:
            why.append("second colour still open" if not off and len(lead) == 1 and not any(lead in p for p in card["pips"]) else f"fits {lead}" if not off else (f"splash, {number(sources)} sources with a basic" if SPLASH else "can be a splash") if splash else "off colour")
        gold = {c for p in card["pips"] if len(p) == 1 for c in p}
        if len(gold) > 1 and (off or taken < 4) and not gold <= {c for c in COLORS if weight[c] > 0}:
            score -= 1.5 * (1 - commit)  # a gold card leaves fewer ways out, unless both its colours are already yours
        if card["kind"] == "Land":  # its value is where drafters really take it; colours as for any card
            useful = card["makes"] & set(lead)
            if card["makes"] and lead:
                score -= 10 * max(commit, min(1.0, taken / 8)) * (0 if len(useful) > 1 else 0.3 if useful else 1)  # rare lands go early for the collection too: useless outside your colours
            why.append("land for both your colours" if len(useful) > 1 else "land, helps a splash" if useful and len(card["makes"]) > 1 else "land")
        if len(lead) == 2 and not off:
            score += card["arch"].get(lead, 0.0) * commit
        same = sum(c["name"] == card["name"] for c in pool)
        if again_cost(card, same):
            score -= again_cost(card, same)
            why.append(f"copy no. {same + 1}: -{again_cost(card, same):.1f}")
        if card["removal"]:
            score += 0.7  # small: the win rate already contains most of it
            why.append("removal")
        if NEEDS and not opening and mine and (not off or splash):
            if answer(card) and answers < 5:
                score += commit * answer(card) * min(2.0, 0.5 * (5 - answers))
                why.append(f"only {number(answers)} answers in {lead}")
            if card["kind"] == "Creature" and bodies >= 15:
                score -= commit * min(3.0, 0.6 * (bodies - 14))
                why.append(f"{bodies} creatures already")
        if NEEDS and not opening:  # the further behind the pace of a usual deck (about 15 creatures, 6 of them cheap), the more it counts
            short, early = taken * 0.45 - creatures, taken / 7 - cheap
            if card["kind"] == "Creature" and card["value"] <= 2 and early > 0:
                score += commit * min(1.5, 0.5 * early + 0.5)
                why.append("you need early creatures")
            elif card["kind"] == "Creature" and short > 0:
                score += commit * min(2.0, 0.5 * short + 0.5)
                why.append("you need creatures")
            if card.get("trick") and creatures < 14:
                score -= commit * min(4.0, 0.8 * (14 - creatures))
                why.append(f"trick, only {creatures} creatures")
        if card["pod"] is not None and pick_no:
            if card["pod"] >= pick_no + 8:
                score -= 0.8
                why.append("likely to wheel")
            elif taken < 14 and pick_no - card["pod"] >= 3:  # first pack: a sign that the colour is open
                score += min(1.2, 0.2 * (pick_no - card["pod"]))
                why.append("later than usual")
        ranked.append((score, i, why))
    return sorted(ranked, key=lambda r: r[0], reverse=True)

def suggest(pack, pool, pick_no, taken, pack_no=0):
    """Return (index in pack, list of reasons)."""
    ranked = rank(pack, pool, pick_no, taken, pack_no)
    if not ranked:
        return None, []
    score, best, why = ranked[0]
    if len(ranked) > 1 and score - ranked[1][0] < 0.8:
        why.append(f"close to {pack[ranked[1][1]]['name']}")
    return best, why

def choose_spells(cards, size, pair="", guide=None):
    """Best cards by win rate and by what strong players really play, with at least the creatures and cheap spells their decks have."""
    guide = guide or {}
    mix, shape = guide.get("mix", 0), guide.get("shape", {}).get(pair, {})
    key = lambda c: round(value_in(c, pair) + mix * 10 * (played(c, pair) - 0.7), 6)
    ranked = sorted(cards, key=key, reverse=True)
    ranked = [c for _, c in sorted(zip(repeats(ranked), ranked), key=lambda x: round(key(x[1]) - x[0], 6), reverse=True)]  # every further copy a little lower
    deck, rest = ranked[:size], ranked[size:]
    for wanted, minimum in ((lambda c: c["kind"] == "Creature", shape.get("creatures", 14)), (lambda c: c["value"] <= 2, shape.get("cheap", 6))):
        while sum(map(wanted, deck)) < minimum:
            add = next((i for i, c in enumerate(rest) if wanted(c)), None)
            out = next((i for i in range(len(deck) - 1, -1, -1) if not wanted(deck[i])), None)
            if add is None or out is None:
                break
            deck[out], rest[add] = rest[add], deck[out]
    return deck, rest

# Win rates of each colour pair in the 17Lands public datasets (17lands.com/public_datasets, CC BY 4.0), worked out by updater.py on 24 Dec 2026:
# two colours, the same two colours with a splash, games of each. Used only until "Update data" has measured them on this PC.
PAIRS = {
    "trk": {"WU": (54.9, 51.6, 5204, 2576), "UB": (49.8, 50.8, 6753, 3347), "BR": (58.9, 53.9, 22968, 3051), "RG": (58.2, 56.0, 17299, 11883),
            "WG": (54.0, 54.7, 5673, 3785), "WB": (55.1, 52.6, 13879, 3121), "BG": (57.7, 57.8, 9161, 9806), "UG": (55.4, 56.3, 3162, 15093),
            "UR": (56.6, 54.3, 8780, 3544), "WR": (57.4, 54.4, 12532, 1768)},
    "fra": {"WU": (57.9, 56.0, 27747, 25602), "UB": (56.2, 56.1, 30003, 31332), "BR": (55.3, 52.5, 19551, 7596), "RG": (56.4, 54.9, 22836, 16441),
            "WG": (54.8, 53.6, 20066, 15953), "WB": (53.9, 53.6, 8852, 6815), "BG": (54.3, 55.9, 10173, 17491), "UG": (51.5, 53.5, 5230, 11988),
            "UR": (56.6, 54.4, 18781, 15571), "WR": (54.5, 52.9, 10584, 4921)}}
USUAL_COST = -1.5  # both sets together in the same public data: decks with a splash against decks without, players of the same level, in points
SEEN = 0.38  # share of games in which one given card is drawn (about 15 cards out of 40)
STUCK = 47.5  # a card you cannot cast counts like the worst cards of these sets (lowest 3% by GIH win rate: 47.9 TRK, 47.2 FRA)
CURVE = (("1", 0, 1), ("2", 2, 2), ("3", 3, 3), ("4", 4, 4), ("5+", 5, 99))

@functools.lru_cache(None)
def drawn(good, total, cards, wanted):
    """Chance of at least `wanted` out of `good` among `cards` drawn from `total`."""
    return sum(math.comb(good, k) * math.comb(total - good, cards - k) for k in range(wanted, min(good, cards) + 1) if cards - k <= total - good) / math.comb(total, cards)

@functools.lru_cache(None)
def on_time(sources, lands, pips, turn, need):
    """Karsten's question: with `need` lands in play by `turn`, how often do they give `pips` of the colour? Play and draw averaged."""
    if pips > sources:
        return 0.0
    result = 0.0
    for cards in (6 + turn, 7 + turn):
        hit = every = 0.0
        for n in range(need, min(lands, cards) + 1):
            if cards - n > 40 - lands:
                continue
            chance = math.comb(lands, n) * math.comb(40 - lands, cards - n) / math.comb(40, cards)
            every += chance
            hit += chance * drawn(sources, lands, n, pips)
        result += hit / every / 2
    return result

def castable_share(card, sources, lands, late=False):
    """Chance that the coloured mana is there: on curve, or two turns later. Half sources (mana creatures) are interpolated."""
    result, colors = 1.0, tuple(sources)
    need = {}
    for p in card["pips"]:
        best = max((c for c in COLORS if c in p and c in colors), key=lambda c: sources[c], default=None)
        if best is None:
            return 0.0
        need[best] = need.get(best, 0) + 1
    turn = max(card["value"], 1)
    for c, n in need.items():
        low, part = int(sources[c]), sources[c] - int(sources[c])
        low, high = min(low, lands), min(low + 1, lands)
        t, lands_out = max(turn, n) + (2 if late else 0), min(max(turn, n), 7)
        value = on_time(low, lands, n, t, lands_out)
        result *= value + (part * (on_time(high, lands, n, t, lands_out) - value) if part else 0)
    return result

def mana(pool_lands, deck, basics, splash):
    """Sources per colour: lands, plus half for a creature or artifact with any colour, for a card that fetches a basic and (switch) for one that makes a piece giving any colour."""
    out = {}
    for c in basics:
        out[c] = basics[c] + sum(c in land["makes"] or land["fix"] == "search" and basics[c] > 0 for land in pool_lands)
        out[c] += 0.5 * sum(card["fix"] == "any" or card["fix"] == "search" and basics[c] > 0 and c == splash or PIECES and not card["fix"] and bool(card.get("piece")) for card in deck)
    return out

def try_mana(deck, special, colors, splash, lands, second=""):
    """Best split of the basic lands for these spells: highest value counting only the games in which each card can be cast."""
    values = [value_in(c, colors) - cost for c, cost in zip(deck, repeats(deck))]
    free, a, b, best = lands - len(special), colors[0], colors[1], None
    needed = {c for card in deck for p in card["pips"] for c in p}  # a colour no card asks for needs no lands
    for third in range(0, 5) if splash else (0,):
        for first in range(free - third + 1):
            basics = {a: first, b: free - third - first}
            if splash:
                basics[splash] = third
            if second:
                basics[second] = 0  # a second splash only on what is already there: lands of other names and mana creatures, never a basic
            sources = mana(special, deck, basics, splash)
            if any(sources[c] < 7 for c in (a, b) if c in needed) or splash and sources[splash] < 3 or second and sources[second] < 2.5:  # floors used by winning decks
                continue
            total = 0.0
            for card, value in zip(deck, values):
                share = (castable_share(card, sources, lands) + castable_share(card, sources, lands, True)) / 2
                total += share * value + (1 - share) * STUCK
            if best is None or total > best[0] + 1e-9:
                best = (total, basics, sources)
    return best

def special_lands(pool, colors, splash, lands, second="", worlds=False):
    """Lands worth a slot: both main colours, then a main colour with the splash, then those that fetch a basic (only for a splash).
    With cards that count differently named lands (worlds), also any land that makes one of the main colours: it stands in for a basic and adds a name."""
    wanted = set(colors) | set(splash) | set(second)
    out = [c for c in pool if c["kind"] == "Land" and not c["basic"] and (len(c["makes"] & wanted) > 1 or c["fix"] == "any" or splash and c["fix"] == "search"
                                                                         or worlds and c["makes"] & set(colors))]
    out = list({c["name"]: c for c in out}.values()) if worlds else out  # a second copy adds no name
    out.sort(key=lambda c: (-len(c["makes"] & set(colors)), -len(c["makes"] & wanted), c["name"]))
    return out[:lands - 8]

def make_build(pool, pair, splash, extra, table, push=0.0, guide=None, second=""):
    spells = [c for c in pool if c["kind"] != "Land"]
    usable = [c for c in spells if castable(c, pair)]
    keep = 23 - len(extra)
    deck, rest = choose_spells(usable, keep, pair, guide)
    lands, shape = 17, (guide or {}).get("shape", {}).get(pair, {})
    light = shape.get("light_cost", 0) if shape else 2.5  # average cost of the strong decks that play 16 lands or fewer
    if len(usable) >= 24 and not extra and sum(c["value"] for c in deck) / len(deck) <= light and sum(c["value"] >= 5 for c in deck) <= 2:
        lands = 16
        deck, rest = choose_spells(usable, 24, pair, guide)
    deck = deck + extra
    lands = max(lands, 40 - len(deck))  # too few playables: the deck is 40 cards all the same, basic lands take the empty places
    special = special_lands(pool, pair, splash, lands, second, any(c.get("worlds") for c in deck))
    found = try_mana(deck, special, pair, splash, lands, second)
    if found is None:
        return None
    total, basics, sources = found
    total += max(0, lands - 17) * 45  # a land beyond the 17th stands in for a missing card and counts like a very weak one
    known = table.get(pair)
    cost = (known[4] if known and len(known) > 4 else known[1] - known[0] if known else USUAL_COST) if splash else 0.0
    total -= 0.25 / SEEN if second else 0  # a second splash colour: a quarter of a point more, a guess and not data
    left = sorted({c["name"] for c in pool if c["kind"] == "Land" and not c["basic"]} - {c["name"] for c in special})
    return {"pair": pair, "splash": splash, "second": second, "left": left, "extra": extra, "deck": deck, "rest": rest, "lands": lands, "special": special, "basics": basics,
            "sources": sources, "known": known, "guide": guide or {}, "score": SEEN * total + 0.5 * cost + (push if splash else 0.0)}  # win-rate points; half of what 17Lands sees splash decks lose

def builds(pool, push=0.0, measured=None):
    """Up to three decks worth comparing: the best, the best of the other kind (with or without a splash), the best in another colour pair."""
    codes = [c.get("set") for c in pool if c.get("set")]
    code = max(sorted(set(codes)), key=codes.count) if codes else ""
    guide = (measured or {}).get(code, {})
    table = {**PAIRS.get(code, {}), **guide.get("splash", {})}  # the dataset compares players of the same level: better if there is one
    spells = [c for c in pool if c["kind"] != "Land"]
    pure = []
    for pair in ("".join(p) for p in itertools.combinations(COLORS, 2)):
        usable = [c for c in spells if castable(c, pair)]
        rough = sum(sorted((c["worth"] - 45 for c in usable), reverse=True)[:23])
        thin = min(sum(any(color in p for p in c["pips"]) for c in usable) for color in pair)  # cards of the colour with fewer
        pure.append((rough, len(usable), pair, thin))
    pure.sort(key=lambda r: -r[0])
    if not pure or pure[0][1] < 15:
        return []
    # a pair needs cards of both colours; one colour alone is its own deck (written twice, "RR"), valued without any pair's numbers
    alone = sorted(((sum(sorted((c["worth"] - 45 for c in spells if castable(c, color)), reverse=True)[:23]), sum(castable(c, color) for c in spells), color * 2)
                    for color in COLORS), reverse=True)
    real = [r[:3] for r in pure if r[3] >= 3] + [r for r in alone if r[1] >= 15][:2]
    pure = sorted(real, reverse=True) if real else [r[:3] for r in pure]
    made = []
    for _, count, pair in pure[:6]:
        if count < 15:
            continue
        plain = make_build(pool, pair, "", [], table, 0.0, guide)
        if plain:
            made.append(plain)
        for splash in COLORS:
            if splash in pair:
                continue
            # one symbol of the third colour, and nothing that is only good early: cheap cards qualify only as removal
            off = [c for c in spells if not castable(c, pair) and castable(c, pair + splash) and sum(not p & set(pair) for p in c["pips"]) == 1
                   and (c["removal"] or c["value"] >= 3)]
            off.sort(key=lambda c: -round(c["worth"], 6))
            for n in range(1, min(3, len(off)) + 1):
                build = make_build(pool, pair, splash, off[:n], table, push, guide)
                if build and build["sources"][splash] >= (4 if n == 3 else 3):
                    made.append(build)
                    for second in COLORS:  # one answer or bomb of a fourth colour, when lands of other names and mana creatures already give it
                        if second in pair + splash:
                            continue
                        more = [c for c in spells if not castable(c, pair + splash) and castable(c, pair + splash + second) and sum(not p & set(pair + splash) for p in c["pips"]) == 1
                                and (c.get("interact", c["removal"]) or c["worth"] >= 59)]
                        more.sort(key=lambda c: -round(c["worth"], 6))
                        both = make_build(pool, pair, splash, off[:n] + more[:1], table, push, guide, second) if more else None
                        if both:
                            made.append(both)
    made.sort(key=lambda b: -b["score"])
    for b in made:  # a pair with no card of one colour is that one colour, whatever second colour was tried
        held = {c for card in b["deck"] if card not in b["extra"] for p in card["pips"] for c in p}
        b["name"] = "".join(dict.fromkeys(c for c in b["pair"] if c in held)) or b["pair"][0]
    seen = set()
    made = [b for b in made if (b["name"], b["splash"], b["second"]) not in seen and not seen.add((b["name"], b["splash"], b["second"]))]
    if not made:
        return []
    first = made[0]
    out = [first] + [b for b in made if b["name"] == first["name"] and bool(b["splash"]) != bool(first["splash"])][:1]
    other = next((b for b in made if len(b["name"]) == 2 and b["name"] != first["name"]), None)  # one colour of the best deck plus a splash is not another pair
    if other:
        out.append(other)
    kinds = {(b["name"], bool(b["splash"]), bool(b["second"])) for b in out}
    for b in made:  # then the best of every other kind (two splash colours are a kind too), so that three decks can be compared
        if len(out) < 3 and (b["name"], bool(b["splash"]), bool(b["second"])) not in kinds:
            kinds.add((b["name"], bool(b["splash"]), bool(b["second"])))
            out.append(b)
    return out

def title(b):
    name = b.get("name", b["pair"])
    return ("Mono " + name if len(name) == 1 else name) + (f" + {b['splash']}{b.get('second', '')}" if b["splash"] else "")

def number(x):
    return f"{x:.1f}".removesuffix(".0")

def report(found, index, push=0.0):
    """Text for one build, with the comparison on top."""
    b, best = found[index], found[0]["score"]
    out = []
    for n, x in enumerate(found):
        gap = "best estimate" if n == 0 else f"{x['score'] - best:+.1f} points"
        real = ""
        if x["known"]:
            real = f" | 17Lands: {x['known'][1 if x['splash'] else 0]:.1f}%" + (f" (without splash {x['known'][0]:.1f}%)" if x["splash"] else "")
        out.append(f"{'>' if n == index else ' '} {n + 1}. {title(x)}: {gap}{real}")
    if push:
        out.append(f"  (Prefer splash is on: {push:+.0f} point for splash decks, your choice and not data)")
    deck = b["deck"]
    if sum(c["gih"] is None for c in deck) > len(deck) / 2:
        out += ["", "NO STATISTICS for most of these cards: this looks only at mana and curve. Wait for the data, or gear menu > Update data."]
    out += ["", f"{title(b)}: {len(deck)} spells + {b['lands']} lands", f"Average cost {sum(c['value'] for c in deck) / len(deck):.2f}, "
            f"creatures {sum(c['kind'] == 'Creature' for c in deck)}, removal {sum(c['removal'] for c in deck)}"]
    for c in b["extra"]:
        early, late = (castable_share(c, b["sources"], b["lands"], x) for x in (False, True))
        out.append(f"SPLASH {c['name']}: colour there {early:.0%} on curve, {late:.0%} two turns later")
    if b["splash"]:
        out.append("Splash cards are for later turns: do not keep a hand that needs them early.")
    here = {c["name"] for c in deck}
    friends = [f"{one} + {two} (x{lift:.1f})" for one, two, lift in b["guide"].get("often", []) if one.split(" // ")[0] in here and two.split(" // ")[0] in here][:4]
    if friends:
        out.append("Often together in strong decks (a hint, not in the estimate): " + "; ".join(friends))
    costs, more = repeats(deck), {}
    for c, cost in zip(deck, costs):
        if cost:
            more.setdefault(c["name"], []).append(f"-{cost:.1f}")
    if more:
        out.append("More copies count less (17Lands games): " + "; ".join(f"{name} x{len(v) + 1} ({', '.join(v)})" for name, v in more.items()))
    out.append("")
    for label, low, high in CURVE:
        group = [c["name"] for c in deck if low <= c["value"] <= high]
        out.append(f"MV {label} ({len(group)}): " + ", ".join(group))
    out += ["", "LANDS: " + ", ".join([f"{n} {NAMES[c]}" for c, n in b["basics"].items() if n] + [c["name"] for c in b["special"]])]
    if b.get("left"):
        out.append("Lands left out: " + ", ".join(b["left"]) + ". Only coloured mana is counted, not what else a land does: keeping one is your call.")
    if any(c.get("worlds") for c in deck):
        out.append(f"Differently named lands: {len({NAMES[c] for c, n in b['basics'].items() if n} | {c['name'] for c in b['special']})} (for: " + ", ".join(c["name"] for c in deck if c.get("worlds")) + ")")
    for c in b["basics"]:
        mine = [x for x in deck if any(c in p for p in x["pips"])]
        hard = min(mine, key=lambda x: castable_share(x, b["sources"], b["lands"]), default=None)
        if hard:
            out.append(f"{NAMES[c]} sources: {number(b['sources'][c])} | hardest: {hard['name']}, {castable_share(hard, b['sources'], b['lands']):.0%} on curve")
    if b["lands"] > 17:
        out.append(f"Only {len(deck)} playables in these colours: {b['lands'] - 17} more basic lands fill the deck to 40. Swap them for playables as you get them.")
    shape = b["guide"].get("shape", {}).get(b["pair"])
    if shape:
        out.append(f"Strong {b['pair']} decks: {shape['usual']:.0f} creatures and {shape['lands']:.1f} lands on average ({shape['decks']:,} decks)")
    out += ["", "First cuts: " + (", ".join(c["name"] + (f" (played {played(c, b['pair']):.0%})" if b["pair"] in c["play"] else "") for c in b["rest"][:6]) or "-")]
    if not any(x["splash"] for x in found):
        out.append("No splash is possible: no single-symbol card outside your colours, or not enough sources.")
    return "\n".join(out)

def build(pool, chosen=None, index=0, push=0.0, measured=None):
    """Text of one of the suggested builds; `chosen` receives its cards and how many builds there are."""
    found = builds(pool, push, measured)
    if not found:
        return "Not enough cards yet for a deck."
    index = min(index, len(found) - 1)
    if chosen is not None:
        chosen.update(deck=found[index]["deck"], lands=found[index]["special"], names=[title(b) for b in found], index=index, basics=found[index]["basics"],
                      gaps=[b["score"] - found[0]["score"] for b in found])
    return report(found, index, push)
