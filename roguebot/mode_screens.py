"""Recognition for the full routine screens: Modes list, Arena, Tower, Crystal Mines / Pet Kingdom
and the guild raid. Pure: OCR output -> typed states. No input is sent from here."""

import re
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from roguebot import config, labels as L
from roguebot.vision import Ocr, Text, find, match_template, matches

_BACK_ARROW = cv2.imread(str(Path(__file__).parent / "templates" / "back_arrow.png"))
_WEEKLY_SILVER_VAULT = cv2.imread(str(Path(__file__).parent / "templates" / "weekly_silver_vault.png"))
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


def is_guild_map(texts: list[Text]) -> bool:
    """The guild map (castle, raid boss, or vault). Not the raid fight and not the donation popup."""
    if find(texts, L.RAID_TITLE) or find(texts, L.DONATION_TITLE):
        return False
    return guild_hall(texts) is not None or find(texts, L.RAID_BOSS) is not None


def guild_screen(texts: list[Text]) -> bool:
    """Guild map or the personal-vault screen. Neither is a level.

    The map's labels (Guild Hall, Shop, Vault, Guild Camp) sit where a level event's
    title and options sit, so without this the map is played as a level and the bot
    taps the ship. "personal" alone is not enough: the vault screen also says vault.
    """
    if is_guild_map(texts):
        return True
    return find(texts, L.PERSONAL_VAULT) is not None and any(
        "vault" in t.norm or "boveda" in t.norm for t in texts)


def guild_vault(texts: list[Text]) -> Text | None:
    """The guild map's Vault / Bóveda building."""
    if not is_guild_map(texts):
        return None
    return find(texts, L.GUILD_VAULT, exact=True)


def _gem_price(button: Text, texts: list[Text]) -> bool:
    """A digit or a $ price sitting on the button. Those are gem or cash spends."""
    for t in texts:
        if abs(t.center[0] - button.center[0]) > 180 or abs(t.center[1] - button.center[1]) > 90:
            continue
        if t.norm.isdigit() or "$" in t.text or "usd" in t.norm:
            return True
    return False


def personal_vault_claim(texts: list[Text]) -> Text | None:
    """The free daily personal vault claim. A priced button is never returned."""
    if is_guild_map(texts) or not find(texts, L.PERSONAL_VAULT):
        return None
    claims = [t for t in texts if matches(t, L.VAULT_CLAIM, exact=True) and not _gem_price(t, texts)]
    if not claims:
        return None
    anchor = find(texts, L.PERSONAL_VAULT)
    return min(claims, key=lambda c: abs(c.center[1] - anchor.center[1]))


def is_tower_pouch(texts: list[Text]) -> bool:
    """Identify the Tower overlay even while the Continue footer blinks."""
    titles = [t for t in texts if t.norm in ("apprentice pouch", "adept pouch")
              and 550 <= t.center[0] <= 890 and 180 <= t.center[1] <= 340]
    animation = [t for t in texts if t.norm == "skip animation"
                 and 480 <= t.center[0] <= 960 and 1880 <= t.center[1] <= 2120]
    return len(titles) == len(animation) == 1


def tower_pouch_continue(texts: list[Text]) -> Text | None:
    """Read the dismissal of the known chest contents overlay."""
    if not is_tower_pouch(texts) or spending_prompt(texts):
        return None
    buttons = [t for t in texts if t.norm == "tap to continue"
               and 480 <= t.center[0] <= 960 and 2240 <= t.center[1] <= 2470]
    return buttons[0] if len(buttons) == 1 else None


def weekly_silver_vault(img: np.ndarray | None, texts: list[Text]) -> tuple[int, int] | None:
    """Locate the closed silver safe in its chamber, with the weekly opening prompt."""
    if getattr(img, "shape", None) != (2560, 1440, 3) or _WEEKLY_SILVER_VAULT is None:
        return None
    prompt = next((t for t in texts if t.norm.rstrip("!") == "tap to claim"
                   and 560 <= t.center[0] <= 880 and 2100 <= t.center[1] <= 2320), None)
    if prompt is None or spending_prompt(texts):
        return None
    if any(t is not prompt and not (425 <= t.x1 < t.x2 <= 1015 and 925 <= t.y1 < t.y2 <= 1390
                                   and t.x2 - t.x1 <= 100 and t.y2 - t.y1 <= 100) for t in texts):
        return None
    small = cv2.resize(img, (360, 640), interpolation=cv2.INTER_AREA)
    search_x, search_y = 57, 182
    roi = small[search_y:416, search_x:303]
    scores = cv2.matchTemplate(roi, _WEEKLY_SILVER_VAULT, cv2.TM_CCOEFF_NORMED)
    _, score, _, (x, y) = cv2.minMaxLoc(scores)
    if score >= .92:
        # The template includes the pedestal. Aim higher, inside the safe door.
        return 4 * (search_x + x + _WEEKLY_SILVER_VAULT.shape[1] // 2), 4 * (search_y + y + 90)
    return None


def vault_reward_claim(texts: list[Text]) -> Text | None:
    """Reward panel after a verified safe/claim action in the guild vault."""
    if spending_prompt(texts) or find(texts, L.PERSONAL_VAULT) or is_guild_map(texts):
        return None
    received = any(t.norm.rstrip("!") in ("you received", "recibiste") for t in texts)
    if len(texts) != 1 and not received:
        return None
    for t in texts:
        if not (500 <= t.center[0] <= 940 and t.center[1] >= 2000):
            continue
        if t.norm.rstrip("!") in ("tap anywhere to claim", "toca en cualquier lugar para reclamar"):
            return t
        if received and t.norm == "toca en cualquier lugar" and any(
                line.norm.rstrip("!") == "para reclamar" and 0 < line.center[1] - t.center[1] <= 95
                for line in texts):
            return t
    return None


def _cash(t: Text) -> bool:
    """A button whose own text is a cash price. Nearby reward counts ("x5") are not a price."""
    return "$" in t.text or "usd" in t.norm


def _on_store(texts: list[Text]) -> bool:
    """The roguelegend.io shop. The address bar leaves the screen once the page is scrolled,
    so the shop's own headings count too. Those headings are not game UI."""
    if find(texts, L.WEB_STORE) is not None:
        return True
    markers = (
        (L.WEB_FREE_SPIN, True),
        (L.DAILY_WHEEL, False),
        (L.WEB_BACK_TO_SHOP, False),
        (L.WEB_YOU_WON, False),
        (L.WEB_COLLECTED, False),
        (L.DAILY_WEB_COLLECT, True),
    )
    return any(find(texts, label, exact=exact) for label, exact in markers)


def web_page_ready(texts: list[Text]) -> list[Text] | None:
    """The browser has painted the claim page or the shop, not only a blank shell.

    The shell shows roguelegend.io before any button exists. None until Claim Now, Collect,
    the Daily Rewards section, or the wheel is on screen.
    """
    if not _on_store(texts):
        return None
    if (web_claim_now(texts) or web_daily_claim(texts) or find(texts, L.DAILY_TITLE)
            or find(texts, L.DAILY_WHEEL) or web_free_spin(texts) or web_collected(texts)
            or web_you_won(texts)):
        return texts
    return None


def web_claim_now(texts: list[Text]) -> Text | None:
    """The landing page's "Claim Now!" / "Reclamar ahora!". It opens the shop. It does not collect.

    A cash price is never this button.
    """
    if not _on_store(texts):
        return None
    button = find(texts, L.DAILY_WEB_CLAIM)
    if button and not _cash(button) and not _gem_price(button, texts):
        return button
    return None


def web_daily_claim(texts: list[Text]) -> Text | None:
    """The green "Collect" under today's card. Not "Claim Now", not the "Collected" title.

    The gem count on the card ("x200") is the reward, not a price, so a nearby number does not
    reject this button. A button whose own text is a cash price is never returned.
    """
    if not _on_store(texts):
        return None
    return next((t for t in texts if matches(t, L.DAILY_WEB_COLLECT, exact=True) and not _cash(t)), None)


def web_collected(texts: list[Text]) -> Text | None:
    """The "Collected" popup (the day reward went to the in-game mailbox)."""
    if not _on_store(texts):
        return None
    return find(texts, L.WEB_COLLECTED)


def web_you_won(texts: list[Text]) -> Text | None:
    """The "You won!" popup after the daily wheel stops."""
    if not _on_store(texts):
        return None
    return find(texts, L.WEB_YOU_WON)


def web_back_to_shop(texts: list[Text]) -> Text | None:
    """Green "Back to the shop" on the Collected or You won popup. Not a price."""
    if not _on_store(texts):
        return None
    button = find(texts, L.WEB_BACK_TO_SHOP)
    if button and not _cash(button):
        return button
    return None


def _near(a: Text, b: Text, dy: int = 140, dx: int = 240) -> bool:
    return abs(a.center[1] - b.center[1]) < dy and abs(a.center[0] - b.center[0]) < dx


def web_free_spin(texts: list[Text]) -> Text | None:
    """The Daily Wheel section's free spin. Never a cash button, never the bare popup SPIN.

    The green "FREE SPIN" / "Giro gratis" button. OCR sometimes splits it into FREE and SPIN.
    The bottom tab labelled Daily Wheel is not this button: it stays on screen the whole time,
    so tapping it would skip the scroll and can open a wheel that is no longer free.
    """
    if not _on_store(texts):
        return None
    buttons = [t for t in texts if matches(t, L.WEB_FREE_SPIN, exact=True) and not _cash(t)
               and t.center[1] < config.WEB_NAV_MIN_Y]
    if buttons:
        return min(buttons, key=lambda t: t.center[1])
    spin = find(texts, L.WEB_SPIN, exact=True)
    if (spin and spin.center[1] < config.WEB_NAV_MIN_Y and not _cash(spin) and not _gem_price(spin, texts)
            and any(matches(t, L.FREE, exact=True) and _near(t, spin) for t in texts)):
        return spin
    # An in-page "Daily Wheel" heading with a Free/Gratis mark, above the tab bar.
    tab = next((t for t in texts if matches(t, L.DAILY_WHEEL) and len(t.norm) <= 18 and not _cash(t)
                and not _gem_price(t, texts) and t.center[1] < config.WEB_NAV_MIN_Y), None)
    if tab and any(matches(t, L.FREE, exact=True) and t.center[1] < config.WEB_NAV_MIN_Y
                   and _near(t, tab, dy=160, dx=280) for t in texts):
        return tab
    return None


def web_wheel_spin(texts: list[Text]) -> Text | None:
    """The wheel popup's green SPIN. A SPIN sitting next to FREE is the page button, not this one."""
    if not _on_store(texts) or find(texts, L.DAILY_WHEEL) is None:
        return None
    for t in texts:
        if not matches(t, L.WEB_SPIN, exact=True) or _cash(t) or _gem_price(t, texts):
            continue
        if any(matches(f, L.FREE, exact=True) and _near(f, t, dy=80, dx=220) for f in texts):
            continue
        return t
    return None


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


_CLOCK_RE = re.compile(r"(\d+):(\d{2})(?::(\d{2}))?")


def clock_seconds(text: str) -> int | None:
    """A bare clock ("8:00:00" or "28:13"), including one OCR split onto the next line."""
    m = _CLOCK_RE.search(text)
    if not m:
        return None
    a, b = int(m.group(1)), int(m.group(2))
    c = m.group(3)
    return a * 3600 + b * 60 + int(c) if c is not None else a * 60 + b


def patrol_elapsed(texts: list[Text]) -> int | None:
    """Seconds on the patrol counter. The clock can sit on the line under the label."""
    timer = find(texts, L.PATROL_TIME)
    if not timer:
        return None
    seconds = patrol_seconds(timer.norm)
    if seconds is not None:
        return seconds
    for t in texts:
        if 0 <= t.center[1] - timer.center[1] <= 90 and abs(t.center[0] - timer.center[0]) < 280:
            seconds = clock_seconds(t.norm)
            if seconds is not None:
                return seconds
    return None


def parse_patrol(texts: list[Text]) -> PatrolPopup | None:
    """The Patrulla popup (lobby). Below it there is a "Tarjeta Mensual VIP" offer: never tapped."""
    if not find(texts, L.PATROL_TIME) or find(texts, L.QUICK_PATROL_TEXT):
        return None
    row = [t for t in texts if config.PATROL_BUTTONS_Y[0] <= t.center[1] <= config.PATROL_BUTTONS_Y[1]]
    claim = next((t for t in row if matches(t, L.PATROL_CLAIM, exact=True)), None)
    quick = next((t for t in row if matches(t, L.QUICK_PATROL)), None)
    return PatrolPopup(claim, quick, patrol_elapsed(texts)) if claim and quick else None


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


def quick_patrol_title(texts: list[Text]) -> Text | None:
    """The Quick Patrol sheet's own title (banner or "immediately claim" line).

    The Patrol menu underneath has a button of the same name, in PATROL_BUTTONS_Y. That button
    is not this title: while the sheet is up its close tap must not go to the menu's ✕."""
    hits = []
    if body := find(texts, L.QUICK_PATROL_TEXT):
        hits.append(body)
    hits.extend(t for t in texts if matches(t, L.QUICK_PATROL) and t.center[1] < config.PATROL_BUTTONS_Y[0])
    return max(hits, key=lambda t: t.center[1]) if hits else None


def quick_patrol_open(texts: list[Text]) -> bool:
    """The Quick Patrol sheet is in front of the Patrol menu."""
    return quick_patrol_title(texts) is not None


def _close_buttons(img: np.ndarray) -> list[tuple[int, int]]:
    """Every popup ✕ at the usual size, top to bottom. Quick Patrol leaves the Patrol menu's ✕
    visible under the sheet, so the single best match can be the one that does not close it."""
    from roguebot.screens import _CLOSE_X
    res = cv2.matchTemplate(img, _CLOSE_X, cv2.TM_CCOEFF_NORMED)
    th, tw = _CLOSE_X.shape[:2]
    found = []
    for _ in range(4):
        _, score, _, (x, y) = cv2.minMaxLoc(res)
        if score < config.CLOSE_X_MIN_SCORE:
            break
        found.append((x + tw // 2, y + th // 2))
        res[max(0, y - th // 2):y + th // 2 + 1, max(0, x - tw // 2):x + tw // 2 + 1] = -1
    found.sort(key=lambda p: p[1])
    return found


def _close_x_lit(img: np.ndarray, center: tuple[int, int]) -> bool:
    """The sheet in front draws a bright ✕. The Patrol menu's ✕ stays on screen under Quick Patrol,
    dimmed (~18 vs ~186), and a tap on it does not dismiss the sheet."""
    x, y = center
    h, w = img.shape[:2]
    roi = img[max(0, y - 40):min(h, y + 40), max(0, x - 40):min(w, x + 40)]
    return roi.size > 0 and float(roi.mean()) >= config.CLOSE_X_LIT_MIN


def quick_patrol_close(img: np.ndarray | None, texts: list[Text]) -> tuple[int, int] | None:
    """The lit ✕ of the Quick Patrol sheet. None while that sheet is not up, and never the dimmed
    Patrol-menu ✕ underneath it."""
    title = None if img is None else quick_patrol_title(texts)
    if title is None:
        return None
    lit = [b for b in _close_buttons(img) if b[1] > title.center[1] and _close_x_lit(img, b)]
    return min(lit, key=lambda p: p[1]) if lit else None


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


def _lime_skip(img: np.ndarray, center: tuple[int, int]) -> bool:
    """The paid Skip button is lime (high red and green, low blue). The locked one is grey."""
    x, y = center
    h, w = img.shape[:2]
    roi = img[max(0, y - 50):min(h, y + 50), max(0, x - 120):min(w, x + 120)]
    if roi.size == 0:
        return False
    b, g, r = roi[..., 0].astype(int), roi[..., 1].astype(int), roi[..., 2].astype(int)
    lime = (g > 140) & (r > 130) & (b < 120) & (g + 15 >= r)
    return float(lime.mean()) > config.SKIP_LIME_MIN_FRACTION


def fight_skip(img: np.ndarray | None, texts: list[Text]) -> Text | None:
    """The green Skip button on a mode fight (arena, tower, ...).

    The grey button opens a paid offer and is never returned. "Skip" inside a VIP
    offer sits well above the fight bar, so it does not match either.
    """
    if img is None:
        return None
    button = find(texts, L.FIGHT_SKIP, exact=True)
    if button is None or button.center[1] < config.FIGHT_SKIP_MIN_Y:
        return None
    if not _lime_skip(img, button.center):
        return None
    return button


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


def parse_arena_opponents(texts: list[Text], img: np.ndarray | None = None, ocr: Ocr | None = None) -> ArenaOpponents | None:
    """The opponent panel. With `img` and `ocr`, a power that full-frame OCR garbles ("3,3m" read as
    "'mε", seen live) is re-read from a crop, so no opponent is left out of the choice."""
    def crop_power(region: tuple[int, int, int, int]) -> int | None:
        if ocr is None:
            return None
        return next((p for t in ocr.read(img, region) if (p := parse_power(t.norm)) is not None), None)

    if not find(texts, L.ARENA_PANEL):
        return None
    own = next((p for t in texts if config.ARENA_POWER_Y[0] < t.center[1] < config.ARENA_POWER_Y[1]
                and (p := parse_power(t.norm)) is not None and t.center[0] < config.ARENA_ROW_POWER_X[1]), None)
    if own is None:
        own = crop_power(config.ARENA_POWER_REGION)
    if own is None:
        return None
    opponents = []
    for b in texts:
        if not (matches(b, L.CHALLENGE, exact=True) and config.ARENA_ROWS_Y[0] < b.center[1] < config.ARENA_ROWS_Y[1]):
            continue
        dy = config.ARENA_ROW_POWER_BELOW
        power = next((p for t in texts if config.ARENA_ROW_POWER_X[0] < t.center[0] < config.ARENA_ROW_POWER_X[1]
                      and dy[0] < t.center[1] - b.center[1] < dy[1] and (p := parse_power(t.norm)) is not None), None)
        if power is None:
            power = crop_power((config.ARENA_ROW_POWER_X[0], b.center[1] + dy[0],
                                config.ARENA_ROW_POWER_X[1], b.center[1] + dy[1]))
        if power is not None:
            opponents.append(Opponent(power, b))
    return ArenaOpponents(own, opponents, find(texts, L.FREE_REFRESH))


def pick_opponent(own_power: int, opponents: list[Opponent]) -> Opponent | None:
    """The strongest opponent that is not stronger than us, or None if all are stronger."""
    weaker = [o for o in opponents if o.power <= own_power]
    return max(weaker, key=lambda o: o.power) if weaker else None


@dataclass(frozen=True)
class TowerScreen:
    challenge: Text
    tickets: int


def is_crimson_tower_title(text: Text) -> bool:
    return re.fullmatch(L.CRIMSON_TOWER_TITLE, text.norm) is not None


def parse_tower(texts: list[Text]) -> TowerScreen | None:
    """Tower main screen: tickets are the top-bar counter "13/10" (it can exceed the max)."""
    button = _bottom_challenge(texts)
    if button is None:
        return None
    crimson = any(190 <= t.center[1] <= 350
                  and (is_crimson_tower_title(t) or t.norm == "crimson tower") for t in texts)
    if crimson:
        floor = any(350 < t.center[1] <= 430 and re.fullmatch(r"floor\s*[1-9]\d*", t.norm)
                    for t in texts)
        if not floor or is_modes_list(texts) or fight_in_progress(texts) or parse_fight_result(texts):
            return None
        counters = [t for t in texts if 760 <= t.center[0] <= 950 and t.center[1] < 115]
        if len(counters) == 1 and (ratio := _RATIO_RE.fullmatch(counters[0].norm)) and int(ratio[2]) > 0:
            return TowerScreen(button, int(ratio[1]))
        return None
    if not find(texts, L.TOWER_TITLE):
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


def dojo_unavailable(img: np.ndarray, texts: list[Text], ocr: Ocr) -> bool:
    """A closed/zero-ticket Dojo card on the Modes list (also after pause/resume)."""
    entry = mode_entry(texts, L.DOJO)
    if not is_modes_list(texts) or entry is None:
        return False
    if mode_closed(texts, entry):
        return True
    y = entry.center[1]
    # The card's ticket pill is below its title, on the right. Never read another card's count.
    digits = [t for t in texts if t.norm.isdigit() and t.center[0] > 1240 and y + 120 < t.center[1] < y + 300]
    if not digits and img is not None:
        digits = [t for t in ocr.read(img, (1240, y + 120, 1405, y + 300)) if t.norm.isdigit()]
    return bool(digits) and all(int(t.norm) == 0 for t in digits)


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
    tickets: int | None
    cost: int | None = None
    reason: str = ""


_DIVE_TICKET = cv2.imread(str(Path(__file__).parent / "templates" / "dive_ticket.png"))
_DIVE_TICKET_EN = cv2.imread(str(Path(__file__).parent / "templates" / "dive_ticket_en.png"))


def spending_prompt(texts: list[Text]) -> bool:
    return any(re.search(r"[$€£¥]|\b(?:gems?|gold|diamonds?|cash|purchase|buy|refill|shop|"
                         r"subscription|subscribe|watch|video|ads?|recharge|recarga|comprar|"
                         r"tienda|vip|money|dollars?|paid|premium)\b", t.norm) for t in texts)


def dive_spending_prompt(texts: list[Text]) -> bool:
    """Keep purchase guards while excluding the evidenced in-level VIP status badge.

    The normal English board/skill HUD has separate VIP and Active lines at the
    bottom left. It is not a purchase prompt. Only that exact positioned pair is
    excluded; VIP offers, prices and all other spending text remain guarded.
    The entry loop still requires a recognized playable state before handoff.
    """
    status = {id(t) for t in texts if t.norm == "vip"
              and 0 <= t.x1 < t.x2 <= 250 and 2200 <= t.y1 < t.y2 <= 2360
              and any(a.norm == "active" and 0 <= a.x1 < a.x2 <= 250
                      and 2250 <= a.y1 < a.y2 <= 2420
                      and 0 < a.center[1] - t.center[1] <= 110
                      and abs(a.center[0] - t.center[0]) <= 80 for a in texts)}
    return spending_prompt([t for t in texts if id(t) not in status])


def is_dive_intro(texts: list[Text]) -> bool:
    """Match the centered intro banner and allow incidental OCR in the board artwork."""
    banner = []
    for t in texts:
        x, y = t.center
        if 590 <= x <= 850 and 450 <= t.y1 < t.y2 <= 700 and t.x2 - t.x1 >= 450:
            banner.append(t)
        # Both captures show edge artwork above the banner and small glyphs
        # on the board below it. A separate foreground text block is ambiguous.
        elif not (t.y2 <= 420 and (t.x2 <= 280 or t.x1 >= 1160)
                  or 900 <= y <= 1250 and t.x2 - t.x1 <= 90 and t.y2 - t.y1 <= 75):
            return False
    lines = tuple(t.norm.removesuffix("!") for t in sorted(banner, key=lambda t: t.center[1]))
    return lines in (L.DIVE_INTRO_LINES, (" ".join(L.DIVE_INTRO_LINES),))


def dive_modifiers_continue(texts: list[Text]) -> Text | None:
    """Find a single Continue on the centered Dive modifiers panel."""
    titles = [t for t in texts if matches(t, L.LEVEL_MODIFIERS, exact=True)]
    buttons = [t for t in texts if matches(t, L.CONTINUE, exact=True)]
    if len(titles) != 1 or len(buttons) != 1:
        return None
    title, button = titles[0], buttons[0]
    if not (605 <= title.center[0] <= 835 and 750 <= title.center[1] <= 950
            and 605 <= button.center[0] <= 835 and 1830 <= button.center[1] <= 2010):
        return None
    # Between the heading and the footer, OCR belongs to the three modifier
    # rows and the Continue button. A second text block is ambiguous.
    if any(t is not title and t is not button and 450 <= t.center[1] <= 2150
           and not 960 <= t.center[1] <= 1720 for t in texts):
        return None
    return button


def is_dive_menu(texts: list[Text]) -> bool:
    """The header and rewards panel can appear before the Challenge control."""
    title = any(190 <= t.center[1] <= 350 and
                re.fullmatch(r"(?:ruinas olvidadas|forgotten ruins) \d+|dungeon dive|descenso a la mazmorra",
                             t.norm) for t in texts)
    return bool(title and find(texts, L.DIVE_REWARDS, exact=True) and not find(texts, L.TOWER_TITLE)
                and not any(is_crimson_tower_title(t) or t.norm == "crimson tower" for t in texts))


DIVE_UNVERIFIED_COST = "Challenge cost is not exactly one recognized Dungeon Dive ticket"


def parse_dive(texts: list[Text], img=None, ocr: Ocr | None = None) -> DiveScreen | None:
    """Recognize the recorded Dive title/controls, retaining unreadable states for safe exit."""
    button = _bottom_challenge(texts)
    if not (button and is_dive_menu(texts)):
        return None
    counters = [t for t in texts if 760 <= t.center[0] <= 950 and t.center[1] < 115]
    ratios = [_RATIO_RE.fullmatch(t.norm) for t in counters]
    valid = [m for m in ratios if m]
    tickets = None
    if len(counters) == len(valid) == 1 and valid[0][2] == "2" and valid[0][1] in ("0", "1", "2"):
        tickets = int(valid[0][1])
    # The numeral is not enough: require the actual Dungeon Dive ticket icon beside it.
    # OCR can read the orange ticket artwork as a character ("网" in the
    # English capture). Validate that artwork by pixels, and read the numeral
    # to its right separately; never treat the icon's OCR as a price.
    costs = [t for t in texts if 500 <= t.center[0] <= 950 and 2440 <= t.center[1] <= 2530
             and not (t.norm == "网" and 630 <= t.center[0] < 735
                      and 2440 <= t.center[1] <= 2525)]
    cost = None
    prompt = (spending_prompt(texts) or find(texts, L.OK, exact=True)
              or any(t.norm in ("cancel", "cancelar") for t in texts))
    if (img is not None and getattr(img, "shape", None) == (2560, 1440, 3)
            and (not costs or len(costs) == 1 and costs[0].norm == "1")):
        roi = img[2440:2525, 630:765]
        for template in (_DIVE_TICKET_EN, _DIVE_TICKET):
            if template is None:
                continue
            _, score, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(roi, template, cv2.TM_CCOEFF_NORMED))
            if score < .97:
                continue
            if costs:
                cost = 1
            elif ocr is not None and tickets and not prompt and template is _DIVE_TICKET_EN:
                # The full read saw no numeral. Re-read only the price just beside
                # the verified English ticket icon, with a little padding for OCR.
                right = 630 + x + template.shape[1]
                top = 2440 + y
                if (button.x1 <= right - template.shape[1] and right + 113 <= button.x2
                        and 15 <= top - button.center[1] <= 100):
                    digits = ocr.read(img, (right - 1, top - 18, right + 113, top + 67))
                    if len(digits) == 1 and digits[0].norm == "1":
                        cost = 1
            break
    reason = "unreadable or contradictory tickets" if tickets is None else ""
    if prompt:
        reason = "unexpected prompt over Dive main screen"
    elif tickets and cost != 1:
        reason = DIVE_UNVERIFIED_COST
    return DiveScreen(button, tickets, cost, reason)


def dive_confirmation(texts: list[Text]) -> Text | None:
    """A deliberately narrow allowlist; every additional/unknown charge blocks confirmation.

    No captured confirmation exists yet. These explicit ticket-only forms are offline-tested;
    new layouts must be evidenced before widening this grammar.
    """
    confirm = [t for t in texts if matches(t, L.CONFIRM, exact=True) or t.norm == "ok"]
    if len(confirm) != 1:
        return None
    body = [t.norm for t in texts if t not in confirm and t.norm not in
            ("cancel", "cancelar", "dungeon dive", "descenso a la mazmorra")]
    if len(body) != 1:
        return None
    if not re.fullmatch(r"(?:spend|use) (?:exactly )?1 dungeon dive ticket\??|"
                        r"(?:usar|gastar) (?:exactamente )?1 boleto de descenso a la mazmorra\??", body[0]):
        return None
    return confirm[0]


def menu_entry(texts: list[Text], label: L.Label) -> Text | None:
    """An entry of the lobby's top-left ≡ menu (Correo, Recompensas Diarias...)."""
    return next((t for t in texts if matches(t, label, exact=True) and t.center[0] < config.MENU_MAX_X), None)


def daily_claim(texts: list[Text]) -> Text | None:
    """The daily rewards popup's claim button ("Reclamar", "Claim" or "Claim Rewards").

    It opens the game's web store. "Introducir Código" / "Enter Code" is never this button.
    """
    title = find(texts, L.DAILY_TITLE)
    if not title:
        return None
    below = [t for t in texts if t.center[1] > title.center[1]]
    rewards = next((t for t in below if matches(t, L.DAILY_CLAIM_REWARDS)), None)
    if rewards:
        return rewards
    return next((t for t in below if matches(t, L.DAILY_CLAIM, exact=True)), None)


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
    """Skill offer with confirmed pick progress and an optional Learn button."""
    cards: list[tuple[int, int]]  # tap points, best rarity first (ties keep top-to-bottom order)
    chosen: int
    needed: int
    learn: Text | None


def _rarity_rank(t: Text) -> int | None:
    return next((i for i, r in enumerate(L.RARITIES) if matches(t, r, exact=True)), None)


def parse_skill_choice(texts: list[Text], *, direct_progress: tuple[int, int] | None = None) -> SkillChoice | None:
    prompt = find(texts, L.SKILL_PROMPT)
    if prompt is None:
        return None
    learn = None
    progress = direct_progress
    if progress is None:
        learn = find(texts, L.LEARN_SKILLS)
        m = _LEARN_RE.search(learn.norm) if learn else None
        if m is None:
            return None
        progress = int(m[1]), int(m[2])
    tags = sorted((t for t in texts if t.center[1] > prompt.center[1] and _rarity_rank(t) is not None
                   and config.SKILL_RARITY_X[0] <= t.center[0] <= config.SKILL_RARITY_X[1]),
                  key=lambda t: (_rarity_rank(t), t.center[1]))
    cards = [(config.SKILL_CARD_TAP_X, t.center[1] + config.SKILL_CARD_TAP_BELOW_RARITY) for t in tags]
    return SkillChoice(cards, *progress, learn)


@dataclass(frozen=True)
class FightResult:
    victory: bool
    button: Text                 # OK / Tap to Continue
    next_floor: Text | None = None  # tower victory: "Próximo piso" (the next fight right away, one more ticket)
    saw_fight: bool = False      # a round (or loading) was on screen before this result. A victory
                                 # that is already up on the first look did not play out here.


def fight_in_progress(texts: list[Text]) -> bool:
    """A mode fight that has not reached victory or defeat yet.

    The tower HUD ("Tower of Heroes", "Floor 10", "Round: 1/30") is this. A result
    screen and a bare Loading screen are not: those have their own buttons and waits.
    """
    if parse_dive(texts) is not None or parse_fight_result(texts) or find(texts, L.LOADING):
        return False
    if find(texts, L.FIGHT_ROUND):
        return True
    return parse_skill_choice(texts) is not None


def tower_fight_in_progress(texts: list[Text]) -> bool:
    """Require a round counter or actionable skill panel before crediting a fight."""
    return any(re.match(r"^(?:round|ronda)\s*:?\s*\d+\s*/\s*\d+\b", t.norm) for t in texts) or (
        parse_skill_choice(texts) is not None)


def tower_next_floor(texts: list[Text]) -> Text | None:
    """Tower victory "Next" / "Próximo piso". Absent on floor 10 (Okay only)."""
    return find(texts, L.TOWER_NEXT_FLOOR) or find(texts, L.TOWER_NEXT, exact=True)


def parse_fight_result(texts: list[Text]) -> FightResult | None:
    """End of an arena / tower / mines / pets / raid fight."""
    nxt = tower_next_floor(texts)
    button = find(texts, L.OK, exact=True) or find(texts, L.TAP_TO_CONTINUE) or nxt
    if not button:
        return None
    if find(texts, L.VICTORY):
        return FightResult(True, button, nxt)
    if find(texts, L.DEFEAT):
        return FightResult(False, button)
    return None
