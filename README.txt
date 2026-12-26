Vexisto Companion (draft overlay for MTG Arena) - by Vexisto
Card data: 17Lands public datasets (https://www.17lands.com/public_datasets, CC BY 4.0), processed by this tool.
Unofficial fan tool, not endorsed by Wizards of the Coast or 17Lands. Windows only.

DISCLAIMER
Free and unofficial, provided "as is", without warranty of any kind (MIT License: LICENSE.txt). Running it is your own choice and at your own risk:
like any program, it could cause problems on your computer. Download it only from github.com/Vexisto/vexisto-companion.
You are responsible for how you use it, including for following the rules of Magic: The Gathering Arena and of any event you play in.
Its numbers and suggestions are statistics and opinions, not guarantees. The author is not liable for any damage, loss, account action or result
that comes from using it. The program shows these terms at the first start and works only after you press "I agree".
What it does on your PC is listed at the end of this file. Credits and licences of others: THIRD-PARTY-NOTICES.txt.

START
1. Install Python 3.14 from python.org (keep "tcl/tk" and "py launcher" checked). Not 3.15 yet: the card image library is not ready for it.
2. In Arena: Options > Account > enable "Detailed Logs (Plugin Support)", then restart Arena.
3. Run Arena windowed or borderless.
4. Unzip into a normal folder (Documents, not Program Files) and double-click "Start overlay.bat". The first time it installs Pillow and UnityPy (card images).
Gear menu > How to use opens the full guide. Gear menu > Check setup tells you what is missing. Arena's folder is found automatically; if not, gear menu > Choose MTGA folder.

UPDATING: gear menu > Check for program update installs a newer program from github.com/Vexisto/vexisto-companion, only after your yes. When there is one, a window asks you by itself (not during a game or a draft).
By hand: Quit overlay, delete this folder and unzip the new one. Settings, drafts and pictures stay in the data folder: the first start asks where to put it,
and gear menu > Move data folder changes it.

TABS
Draft: the current pack in Arena's order. Advice = suggested pick. Right click a card = your own 0-10 rating (Mine). Images = card pictures.
  From pick 9 (5 in Pick-Two), when a pack comes back, GONE lists the cards taken from it since you first saw it (blue = yours).
  The list at the top opens any saved draft; the arrows step through its picks, blue = what you took.
Deck suggestion: up to three decks to compare (buttons at the top), with and without a splash.
Mulligan: keep or mulligan estimate for the opening hand (mana, curve, card quality; it does not know the matchup).
Missing: the same list for all the packs of the draft together.
Tracker: during a game, cards left in your library, in hand and played, with the chance to draw each. Empty when you are not playing, or when
the match is not with the draft chosen in the Draft tab (Live = whatever you are playing).

SLIM VIEW (Draft tab > Slim, or gear menu > Slim view for picks)
Deck suggestion > Chart shows or hides a pie of the deck: lands and the other cards by type (off at the start).
With the whole window closed only the name is left, with a switch under it: ON shows every window (each can then be reduced or closed), OFF hides them all.
While Slim is on, nothing opens the whole window by itself. Opening it yourself ([+] or double click on the line) switches Slim off: press Slim to go back.
The whole window always opens inside one screen and sticks to a border when you let it go near it.
A small number on each card of Arena's pack and a short list of the cards gone from it; the main window becomes one line.
The number is the 17Lands GIH win rate, the same as in the table. A yellow border with the small word SUGGESTED on its bottom edge marks the suggested card, a green number the cards nearly as good (within
1.5 points). The suggestion also counts how early the card is usually taken and removal and, from pack 2, your colours and the creatures you need, so it is
not always the highest number. In tournament mode there are only the numbers. The list shows the pack you are drafting, best first, the suggested card in yellow.
When a pack comes back it also shows the cards gone from it (orange) and the one you took (blue). While you wait for the next pack, the last one stays in the list. Gear menu > Check setup says why the numbers are hidden, if they are.
Numbers stay on the cards and let every click through. While you point at a card, only the ones under
Arena's enlarged card step aside; gear menu > Slim view > Keep the numbers over the enlarged card too leaves those as well. If Arena's window is not found, the list shows the pack instead.
Arena has two layouts: deck under the pack (horizontal) or on the right (vertical). Once per pack the overlay looks at the gaps between the cards in Arena's
window to tell which one is on; the picture stays in memory and is not saved. You can also choose the layout yourself: then it never looks.
Numbers and list are fixed to Arena's window and move with it. If the numbers do not match the cards: gear menu > Slim view > Align the numbers, drag 1 onto the
first card and 2 onto the last one, then Done. Card positions come from the open source projects 17-buddy and 24spells Draft Overlay (MIT License).

Deck builder: with Slim on, after a draft the list shows the suggested deck over Arena's deck builder, with up to three builds to choose from. Click a card to
tick it, drag the panel anywhere. Arena writes your deck in its log only when you press Done: before that the list says what to play and what to leave out,
after that (press Done, open the deck again) it says exactly what to add (+) and take out (-). Slim menu > Deck list in Arena's deck builder turns it off.

Games: with Slim on, a thin tracker lies over Arena: copies left in the library / copies in the deck (a card in your hand is no longer counted), mana value and chance to draw each card.
The count goes back by itself when a card returns to the hand or the library.
Every list sticks to the borders of Arena's window, or of the screen it is on, when you drag it near them, and stays there when it grows or shrinks. [-] leaves only one line with cards and lands left, and it is
remembered; [x] turns it off (Slim menu > Tracker during the games turns it on again). Point at a name in any of these lists to see the card (Slim menu > Card preview when pointing at a name).
When Arena is closed or minimised the lists disappear and only the line that opens the whole window stays.
Two more panels, each with its own [-] and [x]:
Opponent: the cards the opponent has shown, colours and cards in hand.
Could have: the instants and flash cards of the set that the opponent can pay with the untapped lands and Treasures, most played first. The percentage is how many
decks of strong players in those colours play the card (17Lands), NOT the chance that it is in the hand now. It does not count mana creatures, cost reductions or cards of
other sets. Cards that were revealed to you or went back to the
hand, and are still there, are listed in Opponent, like known cards that went back into the library; if one can be cast now it is marked HAS. With the whole hand known, or empty, the forecast is 0. It is off outside Quick, Premier, Traditional and Pick-Two Draft.

SIZE AND WINDOWS
Gear menu > Size: 60% to 150%, text and pictures included. Below 80% the card images switch off (too small to read) and come back when you enlarge. Dragging the border also works and is remembered. [-] shrinks a window to one line with its name, in the main window and in each separate one; drag that line anywhere: it stays there and comes
back there next time. It sticks to nearby borders; dropped on Arena (green edge) it moves with Arena, elsewhere (yellow edge) it stays on the screen.
[+] or a double click opens the window where it was.
Cannot find the overlay? Double-click "Start overlay.bat" again: it brings back the open one, full size and on a screen.
Right click a tab (or gear menu > Separate windows) to give it its own window and drag it to any screen; its place is remembered.
Close that window to put the tab back.

COLUMNS
GIH% = win rate when in hand; 17L = average pick.
OPEN = 3+ picks later than usual; wheels = usually still there 8 picks later. Yellow row = suggested card. Green text only means that the card is in your two main colours.

HOW THE ADVICE WORKS
1. Value: GIH win rate, corrected by how early drafters usually take the card.
2. Colours: almost no weight in the first picks, full weight from about pick 28. A colour nearly as strong as your second one costs less.
3. Small adjustments: removal, early creatures, lands, gold cards, cards that may wheel, cards that come later than usual in pack 1.
"close to X" means the two cards are practically equal: choose yourself. Not tested on match results.
Deck builds: each card counts for its value times the chance to have its colours (Karsten's calculation, on curve and two turns later); a card you
cannot cast counts like the worst 3% of the set. Splash: 1-3 cards with one off-colour symbol, 3+ sources (4 for three cards), 7+ for each main colour,
no 1-2 drops unless they are removal. Half of the real gap between splash and two-colour decks in the 17Lands public datasets (FRA and TRK, 24 Dec 2026) is added.
Which cards: win rate plus what strong players (usual win rate 58% or more) really put in their decks of the same colours when they own the card.
The overlay measures it on the 17Lands public games (files *_synergy.json), with the usual number of creatures, cheap spells and lands of those decks.
How much it counts is decided by a test: it rebuilds strong decks it has never seen and keeps the weight that comes closest.
"Often together" lists cards that strong decks combine more than chance; it is only a hint and does not change the estimate.
"Prefer splash" (gear menu) adds one point to splash decks: a taste, not data.
Build 11: a suggested deck is always 40 cards (basic lands fill the places when the colours have too few playables). With cards that count differently named
lands, lands of other names that make a main colour stay in. One answer or bomb of a fourth colour can come in when lands already in the deck give that colour.
Pick (gear menu, three switches): creatures and answers you already have, a splash weighed by its sources, Planet makers as half a source. The thresholds
(5 answers, 15 creatures) are judgement, not data. Slim menu: the reason for the suggestion under the pack, the sideboard and column titles in the tracker,
the longest list in rows (then the mouse wheel scrolls it). Gear menu > Tournament mode always on: no pick, deck or mulligan advice whatever the event is called.
LIMIT: for lands the builder counts coloured mana only. A special land that does something else (draws, makes a Planet, gives mana for a sacrifice) is left
out even when it may be worth the slot: that is your call. The program helps the player, it does not replace them.
Build 12: colours count in full from pick 20 of the draft (it was 28). Best of three: the tracker hides while you sideboard and the opponent's cards of the
earlier games stay listed (Slim menu > Best of three: keep the opponent's cards of earlier games). When the opponent's whole hand has been shown, the
"Could have" panel says All cards revealed and guesses nothing.
Under "Pool" a grey line says where the numbers of the set come from and how fresh they are; gear menu > "Where the numbers come from" explains them.
Build 13: in pack 1 the suggestion goes by the card alone (no weight for your colours or for what the pool lacks). From pack 2 missing creatures, mostly
cheap ones, weigh more the further you are behind, and combat tricks lose points while you have fewer than 14 creatures. Removal that first asks you to
sacrifice, pay or discard counts as half an answer. Deck suggestion always shows the best other colour pair. These weights are judgement, not data.
"More copies of a card count less" (gear menu, on at the start): the 2nd, 3rd and 4th copy of a card you already have lose some points, measured on 17Lands games (two copies in hand win less than twice one). Update data from 17Lands once to get the numbers per card.
"points" = estimated win-rate points against the best build. Under one point, choose the deck you prefer.

DATA
The first start downloads the data (large files, several minutes): stats appear when it finishes. Later it checks for newer data at each start.
A new set gets its data when 17Lands publishes the public dataset, usually about 3 weeks after release.

TOURNAMENT MODE
Advice works only in Quick, Premier, Traditional and Pick-Two Draft. In any other event, or if the event is not certain, only card stats,
Missing and Tracker stay on. Whether that is allowed is up to the organizer: ask before the event.

SAFETY AND PRIVACY
The overlay only reads Arena's log and card files; it never changes them, never clicks and never touches your account.
Slim view also reads where Arena's window and the mouse pointer are and, if the layout is on "recognise it", looks at Arena's window as described above.
It writes only in its data folder (gear menu > Open data folder: settings, drafts, pictures, statistics) and sends nothing about you or your drafts. It connects to 17Lands (statistics) and
Scryfall (card pictures; the gear menu can switch to pictures built from Arena's own files). 
If you said yes at the first start, it asks GitHub for a newer program at the start and every 3 hours (gear menu > Look for program updates automatically changes this). It never installs an update without asking you.
Only if you turn on "Open and close with Arena" (gear menu) it adds itself to your Windows startup programs.
To remove it, turn that option off if you used it, choose Quit overlay, then delete the data folder and this one.
Errors are written in red on the window and in the file error.log.
If something looks stuck, send the file error.log from the data folder to whoever gave you the overlay.
