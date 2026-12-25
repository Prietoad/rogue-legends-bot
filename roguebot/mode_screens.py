"""Recognition for the full routine screens: Modes list, Arena, Tower, Crystal Mines / Pet Kingdom
and the guild raid. Pure: OCR output -> typed states. No input is sent from here."""

import re
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from roguebot import config, labels as L
from roguebot.vision import Ocr, Text, color_spots, find, match_template, matches

_BACK_ARROW = cv2.imread(str(Path(__file__).parent / "templates" / "back_arrow.png"))
_POWER_RE = re.compile(r"^(\d+(?:[.,]\d+)?)\s*([kmb]?)$")
_RATIO_RE = re.compile(r"^(\d+)\s*/\s*(\d+)$")
_LEARN_RE = re.compile(r"\((\d+)\s*/\s*(\d+)\)")
_TRAILING_NUMBER_RE = re.compile(r"(\d+)\s*$")
_SCALE = {"": 1, "k": 1_000, "m": 1_000_000, "b": 1_000_000_000}


def back_arrow(img: np.ndarray) -> tuple[int, int] | None:
    """The square ← button of menus (modes list, arena, tower, guild...). Found by image."""
    return match_template(img, _BACK_ARROW, config.BACK_ARROW_MIN_SCORE)


def parse_power(s: str) -> int | None:
    """Power values as shown in the game: "534,8k" -> 534800, "3,4m", "339k", "1045"."""
    m = _POWER_RE.match(s.strip().lower())
    if not m:
        return None
    return round(float(m.group(1).replace(",", ".")) * _SCALE[m.group(2)])


def patrol_button(texts: list[Text]) -> Text | None:
    """The lobby's "Patrulla" button. Since the World Map compass moved the lobby buttons, OCR can join it
    with its neighbour ("Patrulla de Estrellas"): the button is then the left half of that text (its
    middle is between both buttons, and once opened the star list)."""
    button = find(texts, L.PATROL)
    if button and matches(button, L.STARS_BUTTON):
        button = Text(button.text, button.x1, button.y1, (button.x1 + button.x2) // 2, button.y2)
    return button


def in_guild(texts: list[Text]) -> bool:
    """The lobby shows the "Gremio"/"Guild" book button only to guild members."""
    return find(texts, L.GUILD_BUTTON, exact=True) is not None


def vip_cards_icon(texts: list[Text]) -> Text | None:
    """The lobby's "Tarjetas VIP"/"VIP Cards" icon label (left column)."""
    return next((t for t in texts if matches(t, L.VIP_CARDS, exact=True)
                 and t.center[0] < config.LOBBY_LEFT_ICONS_MAX_X), None)


def vip_claim_all(texts: list[Text]) -> Text | None:
    """The VIP cards screen's "Reclamar todo"/"Claim All" button. The screen also has purchase
    buttons ($ prices): only this exact text is ever tapped."""
    return next((t for t in texts if matches(t, L.CLAIM_ALL, exact=True) and t.center[1] > 2300), None)


def guild_hall(texts: list[Text]) -> Text | None:
    """The guild map's castle label ("Sala de / Gremio", "GuildHall"). The castle's flag over "Sala de"
    can garble it ("Sa Slde"), so its second line "Gremio" counts too, only in the castle's band
    (the lobby's own "Gremio" button is far lower)."""
    return find(texts, L.GUILD_HALL) or next(
        (t for t in texts if matches(t, L.GUILD_HALL_LOWER, exact=True)
         and config.GUILD_HALL_LABEL_Y[0] < t.center[1] < config.GUILD_HALL_LABEL_Y[1]), None)


def guild_hall_donate(texts: list[Text]) -> Text | None:
    """The guild hall's bottom "Donar"/"Donate" button (with Registro and Gestionar)."""
    return next((t for t in texts if matches(t, L.DONATE, exact=True) and t.center[1] > 2100), None)


def free_donation(texts: list[Text]) -> Text | None:
    """The donation popup's button, only while it says "Gratis"/"Free". After the free one it
    shows a gem price ("25"), which is never returned."""
    title = find(texts, L.DONATION_TITLE)
    if not title:
        return None
    return next((t for t in texts if matches(t, L.FREE, exact=True) and t.center[1] > title.center[1]), None)


@dataclass(frozen=True)
class PatrolPopup:
    claim: Text            # "Reclamar": the reward collected so far
    quick: Text            # "Patrulla Rápida": opens the quick patrol popup
    elapsed: int | None    # seconds on the "Tiempo de patrulla" counter (it stops at 8 h), None if unreadable


_PATROL_TIME_RE = re.compile(r"(\d+):(\d{2})(?::(\d{2}))?\s*$")


def patrol_seconds(text: str) -> int | None:
    """ "Tiempo de patrulla: 28:13" (mm:ss) or "7:50:00" (h:mm:ss) -> seconds."""
    m = _PATROL_TIME_RE.search(text)
    if not m:
        return None
    a, b, c = (int(g) if g else None for g in m.groups())
    return a * 3600 + b * 60 + c if c is not None else a * 60 + b


def parse_patrol(texts: list[Text]) -> PatrolPopup | None:
    """The Patrulla popup (lobby). Below it there is a "Tarjeta Mensual VIP" offer: never tapped."""
    if not find(texts, L.PATROL_TIME) or find(texts, L.QUICK_PATROL_TEXT):
        return None
    row = [t for t in texts if config.PATROL_BUTTONS_Y[0] <= t.center[1] <= config.PATROL_BUTTONS_Y[1]]
    claim = next((t for t in row if matches(t, L.PATROL_CLAIM, exact=True)), None)
    quick = next((t for t in row if matches(t, L.QUICK_PATROL)), None)
    timer = find(texts, L.PATROL_TIME)
    return PatrolPopup(claim, quick, patrol_seconds(timer.norm)) if claim and quick else None


@dataclass(frozen=True)
class QuickPatrol:
    video: Text | None        # "Gratis"/"Free" (watch a video), only while it has uses left
    energy: Text | None       # "x10" with the lightning icon, only while it has uses left
    energy_cost: int = 0


_ENERGY_COST_RE = re.compile(r"^x\s*(\d+)$")


def _uses_left(button: Text, texts: list[Text]) -> int:
    lo, hi = config.REMAINING_BELOW_BUTTON
    for t in texts:
        if matches(t, L.REMAINING) and lo < t.center[1] - button.center[1] < hi and abs(t.center[0] - button.center[0]) < 150:
            m = _TRAILING_NUMBER_RE.search(t.norm)
            return int(m.group(1)) if m else 0
    return 0


def _lightning_icon(img: np.ndarray, label: Text) -> bool:
    """The energy option shows a cyan lightning left of its "x10"; a gem price would be purple."""
    x, y = label.center
    hsv = cv2.cvtColor(img[y - 45:y + 45, max(0, x - 150):x - 35], cv2.COLOR_BGR2HSV)
    cyan = (hsv[..., 0] >= 80) & (hsv[..., 0] <= 105) & (hsv[..., 1] > 90) & (hsv[..., 2] > 150)
    return cyan.mean() > config.QUICK_PATROL_CYAN_MIN


def parse_quick_patrol(img: np.ndarray, texts: list[Text]) -> QuickPatrol | None:
    """Quick patrol popup: a free video and an energy option, each with "Remaining: N"."""
    if not find(texts, L.QUICK_PATROL_TEXT):
        return None
    video = next((t for t in texts if matches(t, L.FREE, exact=True) and _uses_left(t, texts) > 0), None)
    energy, cost = None, 0
    for t in texts:
        m = _ENERGY_COST_RE.match(t.norm)
        if m and _uses_left(t, texts) > 0 and _lightning_icon(img, t):
            energy, cost = t, int(m.group(1))
            break
    return QuickPatrol(video, energy, cost)


def is_modes_list(texts: list[Text]) -> bool:
    """The modes list, at any scroll position: at least two mode card titles, no mines/pets popup."""
    titles = [find(texts, label, exact=label is L.ARENA) for label in (L.ARENA, L.TOWER, L.MINES, L.PETS)]
    return sum(t is not None for t in titles) >= 2 and not find(texts, L.DIFFICULTY)


def mode_entry(texts: list[Text], label: L.Label) -> Text | None:
    """A mode's card title in the modes list."""
    return find(texts, label, exact=label is L.ARENA)


def mode_closed(texts: list[Text], entry: Text) -> bool:
    """The mode's card says it opens later ("Abre en 4m" under Arena around the daily reset)."""
    return any(matches(t, L.ARENA_CLOSED) and 0 < t.center[1] - entry.center[1] < config.MODE_SUBTITLE_BELOW
               for t in texts)


def _bottom_challenge(texts: list[Text]) -> Text | None:
    """The big "Challenge" button at the bottom of arena / tower / raid screens."""
    return next((t for t in texts if matches(t, L.CHALLENGE, exact=True) and t.center[1] > 2300), None)


@dataclass(frozen=True)
class ArenaScreen:
    challenge: Text
    tickets: int


def parse_arena(img: np.ndarray, texts: list[Text], ocr: Ocr) -> ArenaScreen | None:
    """Arena main screen. The ticket count is re-read from a crop (full-frame OCR misses it)."""
    title = find(texts, L.ARENA, exact=True)
    button = _bottom_challenge(texts)
    if not (title and button and title.center[1] < config.TOP_BAR_MAX_Y) or find(texts, L.ARENA_PANEL):
        return None
    digits = [t for t in ocr.read(img, config.ARENA_TICKETS_REGION) if t.norm.isdigit()]
    if not digits:
        return None
    return ArenaScreen(button, int(digits[0].norm))


@dataclass(frozen=True)
class Opponent:
    power: int
    challenge: Text


@dataclass(frozen=True)
class ArenaOpponents:
    own_power: int
    opponents: list[Opponent]
    free_refresh: Text | None


@dataclass(frozen=True)
class _PanelLayout:
    """Where an opponent list shows our power, its rows and their powers."""
    title: L.Label
    own_y: tuple[int, int]
    own_region: tuple[int, int, int, int]
    rows_y: tuple[int, int]
    power_x: tuple[int, int]
    power_below: tuple[int, int]


_ARENA_PANEL = _PanelLayout(L.ARENA_PANEL, config.ARENA_POWER_Y, config.ARENA_POWER_REGION, config.ARENA_ROWS_Y,
                            config.ARENA_ROW_POWER_X, config.ARENA_ROW_POWER_BELOW)
_PET_PANEL = _PanelLayout(L.PET_PANEL, config.PET_POWER_Y, config.PET_POWER_REGION, config.PET_ROWS_Y,
                          config.PET_ROW_POWER_X, config.PET_ROW_POWER_BELOW)


def parse_arena_opponents(texts: list[Text], img: np.ndarray | None = None, ocr: Ocr | None = None) -> ArenaOpponents | None:
    return _parse_opponents(_ARENA_PANEL, texts, img, ocr)


def parse_pet_opponents(texts: list[Text], img: np.ndarray | None = None, ocr: Ocr | None = None) -> ArenaOpponents | None:
    """Pet Battles "Elige oponente": 5 rows, 4 whole on screen."""
    return _parse_opponents(_PET_PANEL, texts, img, ocr)


def _parse_opponents(at: _PanelLayout, texts: list[Text], img: np.ndarray | None, ocr: Ocr | None) -> ArenaOpponents | None:
    """An opponent panel. With `img` and `ocr`, a power that full-frame OCR garbles ("3,3m" read as
    "'mε", seen live) is re-read from a crop, so no opponent is left out of the choice."""
    def crop_power(region: tuple[int, int, int, int]) -> int | None:
        if ocr is None:
            return None
        return next((p for t in ocr.read(img, region) if (p := parse_power(t.norm)) is not None), None)

    if not find(texts, at.title):
        return None
    own = next((p for t in texts if at.own_y[0] < t.center[1] < at.own_y[1]
                and (p := parse_power(t.norm)) is not None and t.center[0] < at.own_region[2]), None)
    if own is None:
        own = crop_power(at.own_region)
    if own is None:
        return None
    opponents = []
    for b in texts:
        if not (matches(b, L.CHALLENGE, exact=True) and at.rows_y[0] < b.center[1] < at.rows_y[1]):
            continue
        dy = at.power_below
        power = next((p for t in texts if at.power_x[0] < t.center[0] < at.power_x[1]
                      and dy[0] < t.center[1] - b.center[1] < dy[1] and (p := parse_power(t.norm)) is not None), None)
        if power is None:
            power = crop_power((at.power_x[0], b.center[1] + dy[0], at.power_x[1], b.center[1] + dy[1]))
        if power is not None:
            opponents.append(Opponent(power, b))
    opponents.sort(key=lambda o: o.challenge.center[1])  # list order, top first
    return ArenaOpponents(own, opponents, find(texts, L.FREE_REFRESH))


def pick_opponent(own_power: int, opponents: list[Opponent]) -> Opponent | None:
    """The highest opponent in the list (it gives the most arena points) that is not stronger than us,
    or None if all are stronger. `opponents` is in list order, top first."""
    return next((o for o in opponents if o.power <= own_power), None)


def pet_battles_icon(texts: list[Text]) -> Text | None:
    """The lobby's "Batallas de Mascotas" icon, right column ("Fondo de Mascota Mítica" is on the left)."""
    return next((t for t in texts if matches(t, L.PET_BATTLES_ICON)
                 and t.center[0] > config.LOBBY_RIGHT_ICONS_MIN_X), None)


@dataclass(frozen=True)
class PetBattlesScreen:
    challenge: Text
    team: Text                   # "Mi equipo": the team screen with "Optimización Auto"
    tickets: int


def parse_pet_battles(img: np.ndarray, texts: list[Text], ocr: Ocr) -> PetBattlesScreen | None:
    """Pet Battles main screen (not under its opponent list, where its texts show dimmed)."""
    title = next((t for t in texts if matches(t, L.PET_BATTLES) and t.center[1] < config.TOP_BAR_MAX_Y), None)
    button, team = _bottom_challenge(texts), find(texts, L.PET_TEAM)
    if not (title and button and team) or find(texts, L.PET_PANEL):
        return None
    digits = [t for t in ocr.read(img, config.PET_TICKETS_REGION) if t.norm.isdigit()]
    return PetBattlesScreen(button, team, int(digits[0].norm)) if digits else None


@dataclass(frozen=True)
class TowerScreen:
    challenge: Text
    tickets: int


def tower_cleared(texts: list[Text]) -> bool:
    """A whole tower beaten: "Felicidades por completar Torre de los Héroes N" and a reward chest to tap
    (config.TOWER_CHEST). The screen has no back arrow and no button: nothing else leaves it."""
    return bool(find(texts, L.TOWER_TITLE) and find(texts, L.TOWER_CLEARED))


def parse_tower(texts: list[Text]) -> TowerScreen | None:
    """Tower main screen: tickets are the top-bar counter "13/10" (it can exceed the max)."""
    button = _bottom_challenge(texts)
    if not (find(texts, L.TOWER_TITLE) and button):
        return None
    for t in texts:
        m = _RATIO_RE.match(t.norm)
        if m and t.center[1] < config.TOP_BAR_MAX_Y:
            return TowerScreen(button, int(m.group(1)))
    return None


@dataclass(frozen=True)
class DojoScreen:
    challenge: Text | None       # gone at 0 tickets: the button shows "Se actualiza en" instead
    tickets: int
    chest: Text | None           # progress chest "RECLAMAR" (free reward), when ready


def parse_dojo(img: np.ndarray, texts: list[Text], ocr: Ocr) -> DojoScreen | None:
    """Dojo Battle main screen. Tickets are re-read from a crop (full-frame OCR misses them)."""
    title = find(texts, L.DOJO)
    if not (title and title.center[1] < config.DOJO_TITLE_MAX_Y):
        return None
    digits = [t for t in ocr.read(img, config.DOJO_TICKETS_REGION) if t.norm.isdigit()]
    if not digits:
        return None
    chest = next((t for t in texts if matches(t, L.DOJO_CHEST, exact=True)
                  and config.DOJO_CHEST_Y[0] < t.center[1] < config.DOJO_CHEST_Y[1]), None)
    return DojoScreen(_bottom_challenge(texts), int(digits[0].norm), chest)


@dataclass(frozen=True)
class DiveScreen:
    challenge: Text
    tickets: int                 # top bar "1/2"; at 0 the Challenge button stays but does nothing


def parse_dive(texts: list[Text]) -> DiveScreen | None:
    """Dungeon Dive main screen ("Ruinas Olvidadas 12": the title changes with the stage)."""
    button = _bottom_challenge(texts)
    if not (button and find(texts, L.DIVE_REWARDS, exact=True)) or find(texts, L.TOWER_TITLE):
        return None
    for t in texts:
        m = _RATIO_RE.match(t.norm)
        if m and t.center[1] < config.TOP_BAR_MAX_Y:
            return DiveScreen(button, int(m.group(1)))
    return None


def menu_entry(texts: list[Text], label: L.Label) -> Text | None:
    """An entry of the lobby's top-left ≡ menu (Correo, Recompensas Diarias...)."""
    return next((t for t in texts if matches(t, label, exact=True) and t.center[0] < config.MENU_MAX_X), None)


def daily_claim(texts: list[Text]) -> Text | None:
    """The "Recompensas Diarias" popup's "Reclamar" (it opens the game's web store in a browser)."""
    title = find(texts, L.DAILY_TITLE)
    if not title:
        return None
    return next((t for t in texts if matches(t, L.DAILY_CLAIM, exact=True) and t.center[1] > title.center[1]), None)


def mail_claim_all(texts: list[Text]) -> Text | None:
    """The mail popup's "Reclamar todo" (never "Eliminar todo" next to it)."""
    if not find(texts, L.MAIL_TITLE, exact=True):
        return None
    return find(texts, L.CLAIM_ALL, exact=True)


@dataclass(frozen=True)
class DungeonPopup:
    """Crystal Mines / Pet Kingdom popup."""
    difficulty: int | None
    tickets: int
    challenge: Text | None
    sweep: Text | None
    ad: Text | None              # "Dungeon Tickets x1" watch-ad button (only shown at 0 tickets)


def parse_dungeon_popup(texts: list[Text]) -> DungeonPopup | None:
    diff = find(texts, L.DIFFICULTY)
    if not (diff and (find(texts, L.MINES) or find(texts, L.PETS))):
        return None
    tickets = next((int(m.group(1)) for t in texts if (m := _RATIO_RE.match(t.norm))
                    and config.DUNGEON_TICKETS_Y[0] < t.center[1] < config.DUNGEON_TICKETS_Y[1]), None)
    if tickets is None:
        return None
    level = next((int(t.norm) for t in texts if t.norm.isdigit()
                  and 0 < diff.center[1] - t.center[1] < 150 and abs(t.center[0] - diff.center[0]) < 100), None)
    return DungeonPopup(level, tickets, find(texts, L.CHALLENGE, exact=True), find(texts, L.SWEEP),
                        find(texts, L.AD_TICKETS))


@dataclass(frozen=True)
class RaidScreen:
    challenge: Text
    attempts: int                # 0 once the button shows "Refreshes In"


def parse_raid(texts: list[Text]) -> RaidScreen | None:
    button = _bottom_challenge(texts)
    if not (find(texts, L.RAID_TITLE) and button):
        return None
    attempts = find(texts, L.RAID_ATTEMPTS)
    m = _TRAILING_NUMBER_RE.search(attempts.norm) if attempts else None
    return RaidScreen(button, int(m.group(1)) if m else 0)


@dataclass(frozen=True)
class SkillChoice:
    """Raid skill step: pick `needed` cards, then press Learn Skills."""
    cards: list[tuple[int, int]]  # tap points, best rarity first (ties keep top-to-bottom order)
    chosen: int
    needed: int
    learn: Text


def _rarity_rank(t: Text) -> int | None:
    return next((i for i, r in enumerate(L.RARITIES) if matches(t, r, exact=True)), None)


def parse_skill_choice(texts: list[Text]) -> SkillChoice | None:
    prompt, learn = find(texts, L.SKILL_PROMPT), find(texts, L.LEARN_SKILLS)
    m = _LEARN_RE.search(learn.norm) if learn else None
    if not (prompt and m):
        return None
    tags = sorted((t for t in texts if t.center[1] > prompt.center[1] and _rarity_rank(t) is not None
                   and config.SKILL_RARITY_X[0] <= t.center[0] <= config.SKILL_RARITY_X[1]),
                  key=lambda t: (_rarity_rank(t), t.center[1]))
    cards = [(config.SKILL_CARD_TAP_X, t.center[1] + config.SKILL_CARD_TAP_BELOW_RARITY) for t in tags]
    return SkillChoice(cards, int(m.group(1)), int(m.group(2)), learn)


@dataclass(frozen=True)
class FightResult:
    victory: bool
    button: Text                 # OK / Tap to Continue
    next_floor: Text | None = None  # tower victory: "Próximo piso" (the next fight right away, one more ticket)


def parse_fight_result(texts: list[Text]) -> FightResult | None:
    """End of an arena / tower / mines / pets / raid fight."""
    button = find(texts, L.OK, exact=True) or find(texts, L.TAP_TO_CONTINUE)
    if not button:
        return None
    if find(texts, L.VICTORY):
        return FightResult(True, button, find(texts, L.TOWER_NEXT_FLOOR))
    if find(texts, L.DEFEAT):
        return FightResult(False, button)
    return None


# --- Guild voyages ---------------------------------------------------------------------

_COUNT_RE = re.compile(r"(\d+)\s*/\s*(\d+)\s*$")
_SHIP_ARRIVAL_RE = re.compile(r"[il1]lega|arriv")  # "Barco de biff · llega en 5m" (OCR: "Ilega")


def _count(text: Text | None) -> tuple[int, int] | None:
    """ "Viajes restantes hoy: 0/3" -> (0, 3)."""
    m = _COUNT_RE.search(text.norm) if text else None
    return (int(m.group(1)), int(m.group(2))) if m else None


def voyages_label(texts: list[Text]) -> Text | None:
    """The guild map's "Viajes"/"Voyages" harbour label (bottom left, under the guild buildings)."""
    return next((t for t in texts if matches(t, L.VOYAGES, exact=True) and t.center[1] > 1800), None)


@dataclass(frozen=True)
class VoyageScreen:
    voyages_left: int | None  # "Viajes restantes hoy: N/3" (sending ships)
    collect: Text | None      # "Recolectar": a ship is back with its rewards
    plunder_tab: Text | None  # bottom tab "Saqueo"


def parse_voyages(texts: list[Text]) -> VoyageScreen | None:
    """The harbour's "Viaje" tab: our docks, a ship back to collect, the voyages left today. None under a
    dialog or popup (its texts can show through)."""
    left = find(texts, L.VOYAGES_LEFT)
    if not left or find(texts, L.VOYAGE_DURATION) or find(texts, L.VOYAGE_GUARDS) or find(texts, L.GUARD_PAY):
        return None
    count = _count(left)
    return VoyageScreen(count[0] if count else None, find(texts, L.VOYAGE_COLLECT, exact=True), plunder_tab(texts))


def guard_pay(texts: list[Text]) -> Text | None:
    """"Paga del Guardia Aliado" (we guarded a guildmate's ship): its "Recolectar". It opens over the harbour
    and hides both tabs' texts (seen 2026-12-15: the plunder failed on it)."""
    return find(texts, L.VOYAGE_COLLECT, exact=True) if find(texts, L.GUARD_PAY) else None


def free_docks(img: np.ndarray) -> list[tuple[int, int]]:
    """Our docks without a ship ("+"), left to right; never the paid third one, nor under a popup."""
    return sorted(color_spots(img, config.VOYAGE_DOCKS_Y, config.VOYAGE_PLUS_HSV, config.VOYAGE_PLUS_CELLS,
                              config.VOYAGE_PLUS_MIN, config.VOYAGE_PLUS_GAP))


@dataclass(frozen=True)
class SendDialog:
    sail: Text               # "Zarpar"
    choose: Text | None      # "Elegir" the allied guard; None once there is one ("Cambiar")


def parse_send(texts: list[Text]) -> SendDialog | None:
    """A free dock's dialog ("Barco Común"), not under the guard list."""
    sail = find(texts, L.VOYAGE_SAIL, exact=True)
    if not (sail and find(texts, L.VOYAGE_DURATION)) or find(texts, L.VOYAGE_GUARDS):
        return None
    return SendDialog(sail, find(texts, L.VOYAGE_CHOOSE, exact=True))


def parse_guards(texts: list[Text]) -> list[Opponent] | None:
    """The allied guard list's rows (power, "Elegir"), strongest first; None on another screen."""
    if not find(texts, L.VOYAGE_GUARDS):
        return None
    dy, dx = config.VOYAGE_GUARD_POWER_BELOW, config.VOYAGE_GUARD_POWER_X
    rows = []
    for b in texts:
        if matches(b, L.VOYAGE_CHOOSE, exact=True) and config.VOYAGE_GUARD_ROWS_Y[0] < b.center[1] < config.VOYAGE_GUARD_ROWS_Y[1]:
            power = next((p for t in texts if dx[0] < t.center[0] < dx[1] and dy[0] < t.center[1] - b.center[1] < dy[1]
                          and (p := parse_power(t.norm)) is not None), 0)
            rows.append(Opponent(power, b))
    return sorted(rows, key=lambda r: -r.power)


def plunder_tab(texts: list[Text]) -> Text | None:
    return next((t for t in texts if matches(t, L.PLUNDER, exact=True) and t.center[1] > config.PLUNDER_PANEL_Y[1]), None)


@dataclass(frozen=True)
class Ship:
    name: str                # its panel header without the arrival time ("barco de biff"), for the log
    tier: int | None         # index in L.SHIP_TIERS (0 = best); None if not read
    power: int | None        # the defender's power
    plundered: bool          # "Saqueado 2/2" (or two dark swords): no plunder left on it
    button: Text | None      # the panel's "Saqueo" (it says "No quedan intentos" under it at 0 attempts)

    @property
    def id(self) -> tuple:
        """Tells the ships apart while stepping through them: OCR reads tier and power more steadily than names."""
        return self.tier, self.power


@dataclass(frozen=True)
class PlunderScreen:
    attempts: int | None     # "Intentos restantes hoy: N/2"
    ship: Ship | None        # the selected ship's panel; None until a ship is tapped
    free_refresh: Text | None  # "Recarga Gratis": new rival ships, free


def _ship_tier(t: Text) -> int | None:
    return next((i for i, tier in enumerate(L.SHIP_TIERS) if matches(t, tier, exact=True)), None)


def parse_plunder(texts: list[Text], img: np.ndarray | None = None, ocr: Ocr | None = None) -> PlunderScreen | None:
    """The harbour's "Saqueo" tab ("Barcos Rivales"). With `img` and `ocr`, a defender power that
    full-frame OCR misses is read again from a crop."""
    if not find(texts, L.PLUNDER_TITLE):
        return None
    count = _count(find(texts, L.PLUNDER_ATTEMPTS))
    panel = [t for t in texts if config.PLUNDER_PANEL_Y[0] < t.center[1] < config.PLUNDER_PANEL_Y[1]]
    header = find(panel, L.PLUNDER_SHIP)
    ship = None
    if header:
        below = next((t.norm for t in panel if config.PLUNDER_NAME_Y[0] < t.center[1] < config.PLUNDER_NAME_Y[1]
                      and t.center[0] < config.SCREEN_SIZE[0] // 2), "") if not matches(header, L.SHIP_NAMED) else header.norm
        name = re.sub(r"[^a-z0-9#]+$", "", _SHIP_ARRIVAL_RE.split(below)[0])
        tier = next((r for t in panel if (r := _ship_tier(t)) is not None), None)
        x0, y0, x1, y1 = config.PLUNDER_POWER_REGION
        power = next((p for t in panel if x0 < t.center[0] < x1 and y0 < t.center[1] < y1
                      and (p := parse_power(t.norm)) is not None), None)
        if power is None and ocr is not None:
            power = next((p for t in ocr.read(img, config.PLUNDER_POWER_REGION) if (p := parse_power(t.norm)) is not None), None)
        done = _count(find(panel, L.PLUNDERED))
        plundered = done[0] >= done[1] if done else img is not None and _no_plunder_left(img)
        ship = Ship(name, tier, power, plundered, find(panel, L.PLUNDER, exact=True))
    return PlunderScreen(count[0] if count else None, ship, find(texts, L.FREE_REFRESH))


def _no_plunder_left(img: np.ndarray) -> bool:
    """Both sword icons of the panel dark: the ship was plundered twice (a red one = a plunder left)."""
    def red(x0: int, y0: int, x1: int, y1: int) -> float:
        roi = img[y0:y1, x0:x1].astype(int)
        return float(((roi[..., 2] > 180) & (roi[..., 1] < 110) & (roi[..., 0] < 140)).mean())
    return all(red(*box) < config.PLUNDER_SWORD_RED_MIN for box in config.PLUNDER_SWORDS)


def ship_spots(img: np.ndarray) -> list[tuple[int, int]]:
    """Rival ships on the plunder tab's sea (unlabeled: found by their wooden hulls), best match first."""
    return color_spots(img, config.PLUNDER_SEA_Y, config.PLUNDER_HULL_HSV, config.PLUNDER_HULL_CELLS,
                       config.PLUNDER_HULL_MIN, config.PLUNDER_HULL_GAP)


def pick_ship(own_power: int, ships: list[Ship]) -> int | None:
    """The ship to plunder: the best tier whose defender is weaker than us and that can still be
    plundered; the weakest defender among the same tier. None if no ship qualifies."""
    ok = [i for i, s in enumerate(ships) if s.power is not None and s.power < own_power and not s.plundered
          and s.tier is not None]
    return min(ok, key=lambda i: (ships[i].tier, ships[i].power), default=None)


def parse_own_power(texts: list[Text]) -> int | None:
    """Our power in the lobby, top-left under the name ("262,9m")."""
    x0, y0, x1, y1 = config.LOBBY_POWER_REGION
    return next((p for t in texts if x0 < t.center[0] < x1 and y0 < t.center[1] < y1
                 and (p := parse_power(t.norm)) is not None), None)
