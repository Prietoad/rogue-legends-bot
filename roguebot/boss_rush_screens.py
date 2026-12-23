"""Recognition for the Boss Challenge hub and Boss Rush. All points use reference frames."""

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from roguebot import config, labels as L
from roguebot.mode_screens import FightResult, SkillChoice, fight_skip, parse_skill_choice, spending_prompt
from roguebot.screens import parse_lobby, popup_close
from roguebot.vision import Text, find, match_template, matches

FINAL_STAGE = 15
SKILL_PICKS = 3
_STAGE = re.compile(r"stage\s*(\d+)\s*/\s*15")
_HP = re.compile(r"remaining\s+hp\s*:?\s*(\d{1,3})\s*%")
_ROUND = re.compile(r"(?:round|ronda)\s*:?\s*([0-9]+)\s*/\s*([0-9]+)")
_REWARDS = re.compile(r"stage\s*(\d+)\s+rewards")


@lru_cache
def _portal_template(name: str) -> np.ndarray:
    path = Path(__file__).with_name("templates") / f"boss-rush-{name}.png"
    original = cv2.imread(str(path))
    return cv2.resize(original, None, fx=1440 / 745, fy=2560 / 1327,
                      interpolation=cv2.INTER_CUBIC)


def portal(img: np.ndarray, name: str, region: tuple[int, int, int, int],
           label: Text | None = None) -> tuple[int, int] | None:
    """Locate the green mouth in the event art. The badge and labels are outside the template."""
    x1, y1, x2, y2 = region
    center = match_template(img[y1:y2, x1:x2], _portal_template(name), .84)
    if center:
        x, y = x1 + center[0], y1 + center[1]
        if label and not (abs(x - label.center[0]) <= 95 and 10 <= label.center[1] - y <= 125):
            return None
        # A template correlation alone also matches the lobby darkened by an overlay.
        b, g, r = img[y - 14:y + 14, x - 14:x + 14].transpose(2, 0, 1).astype(int)
        if ((g > 125) & (g > r + 15) & (g > b + 25)).mean() > .3:
            return x, y
    return None


def _region(texts, x1, y1, x2, y2) -> list[Text]:
    return [t for t in texts if x1 <= t.center[0] <= x2 and y1 <= t.center[1] <= y2]


def lobby_entry(img, texts) -> tuple[int, int] | None:
    footer = _region(texts, 540, 2350, 900, 2560)
    if not (find(footer, L.LOBBY_TAB, exact=True) and parse_lobby(texts)):
        return None
    region = (1150, 210, 1440, 2150)
    label = find(_region(texts, *region), L.BOSS_RUSH, exact=True)
    return portal(img, "adventure", region, label)


def hub_entry(img, texts) -> tuple[int, int] | None:
    header = _region(texts, 170, 0, 800, 125)
    if not find(header, L.BOSS_CHALLENGE, exact=True) or spending_prompt(texts) or popup_close(texts):
        return None
    region = (465, 1700, 980, 2110)
    label = find(_region(texts, *region), L.BOSS_RUSH, exact=True)
    return portal(img, "hub", region, label)


@dataclass(frozen=True)
class PreFight:
    stage: int
    hp: int | None
    tickets: int | None
    challenge: Text | None


def _ticket_values(texts) -> set[int]:
    return {int(t.norm) for t in _region(texts, *config.BOSS_RUSH_TICKETS_REGION)
            if re.fullmatch(r"[0-9]{1,3}", t.norm)}


def _tickets(img, texts, ocr) -> int | None:
    """Read the ticket numeral on this frame. Never reuse or subtract an older count.

    A single full-frame numeral is the current read, including zero. Mixed numerals are
    unknown. When the full frame omits the digit, one crop of the header counter decides;
    a missing or mixed crop stays unknown.
    """
    wide = _ticket_values(texts)
    if len(wide) > 1:
        return None
    if len(wide) == 1:
        return next(iter(wide))
    if ocr is None:
        return None
    cropped = _ticket_values(ocr.read(img, config.BOSS_RUSH_TICKETS_REGION))
    return next(iter(cropped)) if len(cropped) == 1 else None


def pre_fight(img, texts, ocr=None) -> PreFight | None:
    if not find(_region(texts, 175, 0, 750, 125), L.BOSS_RUSH, exact=True):
        return None
    if spending_prompt(texts) or popup_close(texts):
        return None
    stages = [int(m[1]) for t in _region(texts, 40, 1675, 430, 1850)
              if (m := _STAGE.fullmatch(t.norm))]
    if len(stages) != 1 or not 1 <= stages[0] <= FINAL_STAGE:
        return None
    tickets = _tickets(img, texts, ocr)
    hp_values = [int(m[1]) for t in _region(texts, 475, 1510, 970, 1715)
                 if (m := _HP.fullmatch(t.norm)) and int(m[1]) <= 100]
    hp = hp_values[0] if len(hp_values) == 1 else None
    button = find(_region(texts, 515, 2350, 925, 2540), L.CHALLENGE, exact=True)
    if button:
        x, y = button.center
        hsv = cv2.cvtColor(img[y - 48:y + 48, x - 160:x + 160], cv2.COLOR_BGR2HSV)
        yellow = cv2.inRange(hsv, (13, 140, 150), (40, 255, 255))
        if np.count_nonzero(yellow) < .35 * yellow.size:
            button = None
    return PreFight(stages[0], hp, tickets, button)


def _pick_step(img: np.ndarray, prompt: Text) -> int | None:
    """Read the bright yellow numeral between completed orange and pending purple markers."""
    x, y = prompt.center
    y += 88
    markers = []
    for dx in (-93, 0, 93):
        patch = img[y - 18:y + 18, x + dx - 18:x + dx + 18]
        hue, saturation, value = cv2.cvtColor(patch, cv2.COLOR_BGR2HSV).transpose(2, 0, 1)
        warm = (hue <= 46) & (saturation >= 95) & (value >= 120)
        yellow = (hue >= 18) & (hue <= 46) & (saturation >= 110) & (value >= 205)
        purple = (hue >= 105) & (hue <= 165) & (saturation >= 20) & (value >= 65)
        if warm.mean() >= .60:
            markers.append("active" if yellow.mean() >= .15 else "complete")
        elif purple.mean() >= .60:
            markers.append("pending")
        else:
            return None

    for chosen in range(SKILL_PICKS):
        if markers == ["complete"] * chosen + ["active"] + ["pending"] * (SKILL_PICKS - chosen - 1):
            return chosen
    return None


def picker(img, texts) -> tuple[SkillChoice, list[Text]] | None:
    """Adapt the numbered direct-pick progress to the shared skill offer reader."""
    prompt = find(_region(texts, 530, 630, 910, 835), L.SKILL_PROMPT)
    if not prompt or popup_close(texts):
        return None
    chosen = _pick_step(img, prompt)
    if chosen is None:
        return None
    choice = parse_skill_choice(texts, direct_progress=(chosen, SKILL_PICKS))
    if choice is None or len(choice.cards) != 3:
        return None
    tag_ys = [y - config.SKILL_CARD_TAP_BELOW_RARITY for _, y in choice.cards]
    if any(not prompt.center[1] + 135 <= y <= 1840 for y in tag_ys):
        return None
    controls = _region(texts, 470, max(tag_ys) + config.SKILL_CARD_HEIGHT, 970, 2380)
    return None if spending_prompt(controls) else (choice, controls)


def battle(texts) -> bool:
    """Recognize the round counter or the Boss Rush title and combat footer."""
    if (find(texts, L.SKILL_PROMPT) or find(texts, L.LOADING) or popup_close(texts)
            or find(texts, L.VICTORY) or find(texts, L.DEFEAT)):
        return False
    if any(1 <= int(m[1]) <= int(m[2]) for t in _region(texts, 190, 35, 1250, 560)
           if (m := _ROUND.fullmatch(t.norm))):
        return True
    title = find(_region(texts, 480, 140, 960, 275), L.BOSS_RUSH, exact=True)
    skip = find(_region(texts, 760, 2350, 1050, 2520), L.FIGHT_SKIP, exact=True)
    speed = any(re.fullmatch(r"[x×][1-9]", t.norm)
                for t in _region(texts, 1210, 2350, 1415, 2520))
    return bool(title and skip and speed and _combat_vip_status(texts))


def _combat_vip_status(texts) -> Text | None:
    vip = next((t for t in _region(texts, 1090, 2220, 1250, 2305) if t.norm == "vip"), None)
    if vip and any(t.norm == "active" and abs(t.center[0] - vip.center[0]) <= 45
                   and 20 <= t.center[1] - vip.center[1] <= 85 for t in texts):
        return vip
    return None


@dataclass(frozen=True)
class SkipRead:
    button: Text | None = None
    reason: str | None = None
    visible: bool = False


def read_combat_skip(img, texts) -> SkipRead:
    """The existing Skip guard, plus why it withheld a tap when that is knowable.

    A button means the frame is tappable. A reason means this is a combat HUD or a
    visible Skip that the same guard rejected. Neither means there is nothing to record.
    """
    visible_text = find(texts, L.FIGHT_SKIP, exact=True)
    visible = visible_text is not None
    in_battle = battle(texts)

    def withheld(reason: str) -> SkipRead:
        if not in_battle and not visible:
            return SkipRead()
        return SkipRead(None, reason, visible)

    if not in_battle:
        if not visible:
            return SkipRead()
        if find(texts, L.VICTORY) or find(texts, L.DEFEAT):
            return withheld("result heading is on screen")
        if find(texts, L.SKILL_PROMPT):
            return withheld("skill picker is on screen")
        if find(texts, L.LOADING):
            return withheld("loading screen")
        if popup_close(texts):
            return withheld("popup close text is on screen")
        return withheld("round HUD was not recognized")
    vip_status = _combat_vip_status(texts)
    if spending_prompt([t for t in texts if t is not vip_status]):
        return withheld("spending prompt")
    if find(texts, L.BOSS_RUSH_OK, exact=True):
        return withheld("result OK is on screen")
    if visible_text is None:
        return withheld("Skip is not visible")
    if visible_text.center[1] < config.FIGHT_SKIP_MIN_Y:
        return withheld("Skip is above the fight bar")
    button = fight_skip(img, texts)
    if button is None:
        return withheld("Skip is not the enabled lime control")
    x, y = button.center
    nearby = _region(texts, x - 180, y - 115, x + 180, y + 115)
    if any(t is not button and (re.search(r"\d", t.norm) or matches(t, L.CHALLENGE, exact=True))
           for t in nearby):
        return withheld("Skip is next to a digit or Challenge")
    return SkipRead(button, None, True)


def combat_skip(img, texts) -> Text | None:
    """Require the battle HUD and the existing enabled Skip style, with no offer or price."""
    return read_combat_skip(img, texts).button


def fight_result(texts, stage: int) -> FightResult | None:
    """A centered result heading and a footer OK, scoped by the caller to an entered fight."""
    if spending_prompt(texts) or popup_close(texts):
        return None
    headings = _region(texts, 475, 420, 965, 1110)
    wins = any(matches(t, L.VICTORY, exact=True) or t.norm == "victory!" for t in headings)
    losses = any(matches(t, L.DEFEAT, exact=True) for t in headings)
    button = find(_region(texts, 480, 1970, 960, 2500), L.BOSS_RUSH_OK, exact=True)
    stages = [int(m[1]) for t in _region(texts, 410, 1050, 1030, 1560)
              if (m := _REWARDS.fullmatch(t.norm))]
    if wins == losses or not button or (stages and stages != [stage]) or (losses and not stages):
        return None
    return FightResult(wins, button)
