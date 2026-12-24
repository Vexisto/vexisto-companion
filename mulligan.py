"""Match reader (deck, hand, zones) and keep/mulligan estimate by simulating the first five turns."""
import json, random, re

class MatchReader:
    """Follows the game messages in Player.log: deck, hand, mulligans taken, play/draw."""
    def __init__(self):
        self.seat, self.deck, self.serial, self.playing = None, [], 0, False
        self.hand, self.taken, self.on_play = [], 0, True
        self.running = False  # a match is on: from the connection to its end
        self.zones, self.objects, self.cards = {}, {}, {}
        self.table = {}  # permanents: (controller, tapped, card types)
        self.back = []  # opponent's cards I knew that went back into the library
        self.revealed = {}  # cards shown to me and still where they were: id -> (grpId, owner, zone)
        self.submitted = None
        self.side = []  # the sideboard of the deck in play: in a draft, the rest of the pool
        self.between, self.past, self.match_id = False, {}, ""  # between two games of a match; opponent's cards of its earlier games (grpId -> most copies seen in one game)
        self.event = ""  # Arena id of the match's event, e.g. PremierDraft_TRK_20261110

    def feed(self, line):
        try:
            messages = json.loads(line[line.index("{"):])["greToClientEvent"]["greToClientMessages"]
        except (ValueError, KeyError):
            return
        for m in messages:
            seats = m.get("systemSeatIds") or []
            if m.get("type") == "GREMessageType_ConnectResp" and seats:
                self.playing, self.running = False, True
                self.seat, self.zones, self.objects, self.hand, self.taken = seats[0], {}, {}, [], 0
                self.cards, self.table = {}, {}
                self.deck = m.get("connectResp", {}).get("deckMessage", {}).get("deckCards", self.deck)
                self.side = m.get("connectResp", {}).get("deckMessage", {}).get("sideboardCards", self.side)
            game = m.get("gameStateMessage") or {}
            about = game.get("gameInfo") or {}
            if about.get("matchID") and about["matchID"] != self.match_id:  # another match: nothing is known of this opponent
                self.match_id, self.past, self.between = about["matchID"], {}, False
            if game.get("type") == "GameStateType_Full":  # a new game of the match, or a new connection: nothing old is valid
                self.table, self.revealed, self.back = {}, {}, []
                if about.get("stage") == "GameStage_Start":
                    self.between = False
            for i in game.get("diffDeletedInstanceIds", []):
                self.revealed.pop(i, None)
            for zone in game.get("zones", []):
                self.zones[zone["zoneId"]] = zone
            for obj in game.get("gameObjects", []):
                self.objects[obj["instanceId"]] = obj.get("grpId")
                if obj.get("type") == "GameObjectType_RevealedCard":
                    self.revealed[obj["instanceId"]] = (obj.get("grpId"), obj.get("ownerSeatId"), obj.get("zoneId"))
                self.cards[obj["instanceId"]] = (obj.get("type"), obj.get("ownerSeatId"))
                self.table[obj["instanceId"]] = (obj.get("controllerSeatId"), bool(obj.get("isTapped")), obj.get("cardTypes") or [])
            self.returned(game)
            for player in game.get("players", []):
                if player.get("systemSeatNumber") == self.seat:
                    self.taken = player.get("mulliganCount", self.taken)
            active = game.get("turnInfo", {}).get("activePlayer")
            if active and game.get("turnInfo", {}).get("turnNumber", 0) <= 1:
                self.on_play = active == self.seat
            if game.get("turnInfo", {}).get("turnNumber", 0) >= 1 and not self.between:
                self.playing = True
            if about.get("matchState") == "MatchState_GameComplete" and not self.between:  # a game of the match is over: its cards are kept for the next ones
                seen = {}
                for grp in self.snapshot()[2] + list(self.back):
                    seen[grp] = seen.get(grp, 0) + 1
                for grp, copies in seen.items():
                    self.past[grp] = max(self.past.get(grp, 0), copies)
                self.between, self.playing = True, False
            if game.get("gameInfo", {}).get("matchState") == "MatchState_MatchComplete":
                self.playing = self.running = False
            if m.get("type") == "GREMessageType_MulliganReq" and self.seat in seats:
                hand = next((z for z in self.zones.values() if z.get("type") == "ZoneType_Hand"
                             and z.get("ownerSeatId") == self.seat), {})
                self.hand = [self.objects[i] for i in hand.get("objectInstanceIds", []) if self.objects.get(i)]
                self.serial += 1
                self.playing = False

    def sideboard(self, line):
        """Between games of a match Arena logs the new deck as multi-line JSON: collect its card list."""
        if '"submitDeckResp"' in line:
            self.submitted = ""
        if self.submitted is not None:
            self.submitted += line
            found, side = (re.search(r'"%s":\s*\[([\d,\s]*)\]' % key, self.submitted) for key in ("deckCards", "sideboardCards"))
            if found:
                self.deck = [int(x) for x in re.findall(r"\d+", found.group(1))]
            if side:
                self.side = [int(x) for x in re.findall(r"\d+", side.group(1))]
            if found and side or len(self.submitted) > 20000 or found and re.search(r"\}\s*\}", self.submitted[found.end():]):  # both lists read, or the message is over
                self.submitted = None

    def returned(self, game):
        """A card that changes zone gets a new id: follow the known ones of the opponent into the library."""
        old, value = {}, lambda note: {d.get("key"): (d.get("valueInt32") or [None])[0] for d in note.get("details", [])}
        for note in game.get("annotations", []):
            if "AnnotationType_ObjectIdChanged" in note.get("type", []):
                old[value(note).get("new_id")] = value(note).get("orig_id")
        for note in game.get("annotations", []):
            if "AnnotationType_ZoneTransfer" not in note.get("type", []) or not note.get("affectedIds"):
                continue
            to, start, card = self.zones.get(value(note).get("zone_dest"), {}), self.zones.get(value(note).get("zone_src"), {}), note["affectedIds"][0]
            if to.get("type") == "ZoneType_Library" and to.get("ownerSeatId") != self.seat and start.get("type") != "ZoneType_Library":
                grp, kind = self.objects.get(old.get(card, card)), self.cards.get(old.get(card, card), ("",))[0]
                if grp and kind in ("GameObjectType_Card", ""):
                    self.back.append(grp)

    def opponent(self):
        """(cards in the opponent's hand, those I know, grpIds of the opponent's untapped lands and tokens on the battlefield)."""
        hand, ready = 0, []
        known = [grp for grp, owner, zone in self.revealed.values() if owner != self.seat and self.zones.get(zone, {}).get("type") == "ZoneType_Hand"]
        for zone in self.zones.values():
            ids = zone.get("objectInstanceIds", [])
            if zone.get("type") == "ZoneType_Hand" and zone.get("ownerSeatId") != self.seat:
                hand += len(ids)
            elif zone.get("type") == "ZoneType_Battlefield":
                for i in ids:
                    seat, tapped, types = self.table.get(i, (self.seat, True, []))
                    if seat != self.seat and not tapped and ("CardType_Land" in types or self.cards.get(i, ("",))[0] == "GameObjectType_Token"):
                        ready.append(self.objects.get(i))
        return hand, known[:hand], [g for g in ready if g]

    def snapshot(self):
        """(my hand, my other cards outside the library, opponent cards in sight, cards in my library) as grpIds."""
        hand, out, theirs, library = [], [], [], 0
        for zone in self.zones.values():
            kind, ids = zone.get("type", ""), zone.get("objectInstanceIds", [])
            if kind == "ZoneType_Library":
                library += len(ids) if zone.get("ownerSeatId") == self.seat else 0
                continue
            if kind in ("ZoneType_Limbo", "ZoneType_Sideboard", "ZoneType_Revealed"):  # old ids and copies
                continue
            for i in ids:
                what, owner = self.cards.get(i, (None, None))
                if what != "GameObjectType_Card" or not self.objects.get(i):  # no tokens or abilities
                    continue
                if owner != self.seat:
                    if kind != "ZoneType_Hand":
                        theirs.append(self.objects[i])
                else:
                    (hand if kind == "ZoneType_Hand" else out).append(self.objects[i])
        return hand, out, theirs, library

def payable(pips, lands):
    """Can each coloured symbol be paid by a different land?"""
    if not pips:
        return True
    need = min(pips, key=len)
    rest = list(pips)
    rest.remove(need)
    tried = []
    for i, land in enumerate(lands):
        if land & need and land not in tried:
            tried.append(land)
            if payable(rest, lands[:i] + lands[i + 1:]):
                return True
    return False

def quality(card):
    return 0 if card["kind"] == "Land" or card["gih"] is None else max(-1.0, min(1.0, (card["gih"] - 53) * 0.12))

def play_out(hand, library, on_play, rng):
    """One simulated game: returns (weighted mana spent, third land by turn 3, spell cast by turn 2)."""
    deck = rng.sample(library, min(6, len(library)))
    held, lands, score, third, early = list(hand), [], 0.0, False, False
    for turn, weight in enumerate((1.3, 1.3, 1.2, 1.0, 0.8), 1):
        if (turn > 1 or not on_play) and deck:
            held.append(deck.pop())
        choices = [c for c in held if c["kind"] == "Land"]
        if choices:
            have = set().union(*lands) if lands else set()
            wanted = set().union(*(p for c in held for p in c["pips"]), set())
            land = max(choices, key=lambda c: (len(c["makes"] & (wanted - have)), len(c["makes"] & wanted)))
            held.remove(land)
            lands.append(land["makes"])
        mana = len(lands)
        for card in sorted((c for c in held if c["kind"] != "Land"), key=lambda c: (c["value"], quality(c)), reverse=True):
            if card["value"] <= mana and payable(card["pips"], lands):
                mana -= card["value"]
                held.remove(card)
                score += weight * card["value"]
                early = early or turn <= 2
        third = third or (turn <= 3 and len(lands) >= 3)
    return score, third, early

def evaluate(hand, library, on_play, runs, rng):
    total, third, early = 0.0, 0, 0
    for _ in range(runs):
        s, t, e = play_out(hand, library, on_play, rng)
        total, third, early = total + s, third + t, early + e
    return total / runs + sum(map(quality, hand)), third / runs, early / runs

def bottom(hand, size):
    """London mulligan: which cards to put back (surplus lands first, then the most expensive spells)."""
    lands = [c for c in hand if c["kind"] == "Land"]
    spells = sorted((c for c in hand if c["kind"] != "Land"), key=lambda c: (c["value"] > 3, -quality(c), c["value"]))
    keep_lands = min(len(lands), max(round(size * 0.43), size - len(spells)))
    keep = lands[:keep_lands] + spells[:size - keep_lands]
    back = list(hand)
    for card in keep:
        back.remove(card)
    return keep, back

def remaining(deck, hand):
    rest = list(deck)
    for card in hand:
        if card in rest:
            rest.remove(card)
    return rest

def advise(hand, deck, taken, on_play, names=True):
    """Text report: keep or mulligan, compared with an average new hand of one card less."""
    rng = random.Random(1)
    size = 7 - taken
    keep, back = bottom(hand, size)
    score, third, early = evaluate(keep, remaining(deck, hand), on_play, 2000, rng)
    new = []
    for _ in range(250):
        seven = rng.sample(deck, 7)
        next_keep, _ = bottom(seven, max(size - 1, 1))
        new.append(evaluate(next_keep, remaining(deck, seven), on_play, 8, rng))
    base, base_third, base_early = (sum(r[i] for r in new) / len(new) for i in range(3))
    lands = sum(c["kind"] == "Land" for c in keep)
    margin = 0.05 * max(base, 1)
    if size > 4 and (lands <= 1 or lands >= size - 1):
        verdict = f"MULLIGAN ({lands} lands)"
    elif score >= base + margin:
        verdict = "KEEP"
    elif score <= base - margin:
        verdict = "MULLIGAN"
    else:
        verdict = "CLOSE CALL (lean keep)"
    have = set().union(*(c["makes"] for c in keep), set())
    missing = sorted({x for c in keep for p in c["pips"] for x in p if not p & have})
    out = [verdict, f"{'On the play' if on_play else 'On the draw'}, {size} cards, {lands} lands", ""]
    if names:  # not needed when the hand is shown as images
        out += [f"  {c['name']}" + ("" if c["kind"] == "Land" else f"  ({c['value']})") for c in sorted(hand, key=lambda c: (c["kind"] != "Land", c["value"]))]
    if back:
        out += ["", "Put on the bottom: " + ", ".join(c["name"] for c in back)]
    out += ["", f"{'':20}{'hand':>7}{f'new {max(size - 1, 1)}':>8}",
            f"{'Score':20}{score:>7.1f}{base:>8.1f}",
            f"{'3rd land by turn 3':20}{third:>7.0%}{base_third:>8.0%}",
            f"{'Spell by turn 2':20}{early:>7.0%}{base_early:>8.0%}"]
    if missing:
        out.append(f"\nNo source in hand yet for: {', '.join(missing)}")
    return "\n".join(out)
