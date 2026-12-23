"""In-level loop: roll dice, let fights play, pick skills, until the level ends.

Mode-agnostic: normal and elite levels share the same gameplay.
"""

import logging
import threading
import time
from dataclasses import replace
from pathlib import Path

import cv2

from roguebot import config, labels, settings
from roguebot.build import Build, BuildState, choose, core_index, shop_order
from roguebot.device import Device
from roguebot.mode_screens import back_arrow, is_dive_menu, spending_prompt
from roguebot.screens import (LevelScreen, LevelState, SkillCard, campfire_non_heal_tap, classify_level_screen,
                              close_button, close_button_any_size, dice_duel_round, dice_duel_stalled_stand,
                              game_speed, is_google_access_prompt, is_star_list, monk_spin_button, parse_fortune_teller, parse_shop,
                              parse_skill_cards, rarity_name, skill_reroll)
from roguebot.skills import Catalog, Skill, infer_tags, skill_key, skill_name_rejected
from roguebot.vision import Ocr, find
from roguebot import world2
from roguebot.luxury_pass import is_luxury_pass, dismissal_tap, LuxuryPassBlocked

log = logging.getLogger(__name__)

DEBUG_DIR = Path("debug")
_level_abandoned = False


def level_abandoned() -> bool:
    """The watchdog ended the level. go_to_lobby must leave it, not play it again."""
    return _level_abandoned


def clear_level_abandoned() -> None:
    global _level_abandoned
    _level_abandoned = False


def frames_match(a, b, tol: float = 1.2) -> bool:
    """Two screenshots of a settled UI. Sparkle is under the tolerance; a slide-in is not."""
    if a is None or b is None or getattr(a, "shape", None) != getattr(b, "shape", None):
        return False
    if a.ndim != 3 or a.shape[0] < 400:
        return False
    gray_a = cv2.resize(cv2.cvtColor(a, cv2.COLOR_BGR2GRAY), (72, 128))
    gray_b = cv2.resize(cv2.cvtColor(b, cv2.COLOR_BGR2GRAY), (72, 128))
    return float(cv2.absdiff(gray_a, gray_b).mean()) < tol


def wait_until_settled(grab, first, now=time.monotonic, sleep=time.sleep):
    """The first frame that matches the one before it, after at least ~0.8s, or the hard cap."""
    started = now()
    prev = first
    while now() - started < config.SETTLE_CAP:
        sleep(config.SETTLE_GAP)
        nxt = grab()
        if frames_match(prev, nxt) and now() - started >= config.SETTLE_MIN:
            return nxt
        prev = nxt
    return prev
MAX_SHOP_STEPS = 16  # refreshes + purchases in one shop visit


def load_seen(folder: Path) -> set[str]:
    """Keys already written under `folder`, so a capture is not repeated next run."""
    index = folder / "seen.txt"
    if not index.exists():
        return set()
    return {line.strip() for line in index.read_text(encoding="utf-8").splitlines() if line.strip()}


def capture_once(folder: Path, key: str, img, body: str, seen: set[str], sync: bool = False) -> bool:
    """Write screenshot + text the first time `key` is seen. Later calls are a set lookup.

    The image write is threaded so a new skill does not hold the next tap. Tests pass sync=True.
    """
    if not key or key in seen:
        return False
    seen.add(key)
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "seen.txt").open("a", encoding="utf-8") as fh:
        fh.write(key + "\n")
    stamp = time.strftime("%Y%m%d_%H%M%S")
    stem = folder / f"{stamp}_{world2.slug(key)}"
    n = 2
    while stem.with_suffix(".txt").exists():
        stem = folder / f"{stamp}_{world2.slug(key)}_{n}"
        n += 1
    image = None if img is None else img.copy()

    def write() -> None:
        stem.with_suffix(".txt").write_text(body, encoding="utf-8")
        if image is not None:
            cv2.imwrite(str(stem.with_suffix(".png")), image)

    if sync:
        write()
    else:
        threading.Thread(target=write, daemon=True).start()
    return True


def refresh_leaves_a_buy(money: int, cost: int, wanted_costs: list[int],
                         floor: int = config.SHOP_SKILL_FLOOR) -> bool:
    """True when paying `cost` still leaves a wanted skill buyable.

    A free refresh (cost 0) always passes. If a wanted skill is already affordable, the
    coins left must still cover the cheapest of those: refreshing must not spend the
    money that would buy it. If none is affordable yet, keep enough for the cheapest
    skill a shop rolls (`floor`) so a later wanted card can be bought.
    """
    if cost <= 0:
        return money >= 0
    if money < cost:
        return False
    after = money - cost
    affordable = [c for c in wanted_costs if c <= money]
    if affordable:
        return after >= min(affordable)
    return after >= floor


class PlayError(Exception):
    pass


def _same_tap(a, b) -> bool:
    """Same screen kind and (nearly) the same point: OCR jitters text centers by a few pixels."""
    return (b is not None and a[0] is b[0]
            and abs(a[1][0] - b[1][0]) <= config.SAME_TAP_TOLERANCE and abs(a[1][1] - b[1][1]) <= config.SAME_TAP_TOLERANCE)


class Player:
    def __init__(self, device: Device, ocr: Ocr, build: Build = Build(), catalog: Catalog | None = None,
                 ads: bool = False, level_title: str | None = None):
        self.device = device
        self.ads = ads  # watch ads (x2 rewards, free revive); only with an account that skips them
        self.ocr = ocr
        self.build = build
        self.catalog = catalog if catalog is not None else Catalog()
        self._state = BuildState()   # skills taken in the current level
        self._rerolled = False       # the skill pick on screen is already the rerolled one
        self._doubles = 0            # x2 rewards taps at this level end
        self._last_offer = None      # names of the last skill pick decided (a repeat = the tap did not land)
        self._speed_tapped = False  # tapped x1 -> x2 and waiting to see the label change
        self._speed_locked = False  # x2 is not unlocked on this account
        self._auto_held = False     # held the dice for auto-play and not seen it on yet
        self._auto_missing = False  # a hold brought the red dice back: no auto-play here, tap instead
        self._auto_seen = False     # auto-play worked in this level: a hold that brings the red dice back was missed
        self._auto_misses = 0       # such missed holds in a row
        self._fortune_bought = []   # Fortune Teller balls bought this visit (chances)
        self._fortune_tap = None    # (chance, orbs before, time) of the last ball tap, until the orbs drop
        self._monk_spins = 0        # Wise Monk spins whose reward was claimed this visit
        self._monk_armed: float | None = None  # when the current spin was tapped; cleared when its reward is claimed
        self._monk_leave_since: float | None = None  # Salir showed while a spin was still owed
        self._monk_since: float | None = None  # start of the current unresolved Monk wait
        self._monk_retapped = False  # the in-flight spin was tapped a second time (the first one missed)
        self._monk_yielded = False  # timed out: the generic level loop owns this screen
        self._campfire_waits = 0  # frames the upgrade label was missing at HP that must not heal
        self._x4_available = False  # seen x4 this session; a missing badge does not clear it
        self._speed_cycle: list[int] = []
        self._speed_pending: int | None = None  # label we just tapped; unchanged next read = the button did nothing
        self._speed_steps = 0
        self._event_bailed = False
        self._event_stuck_tap = None
        self._event_alts: list[tuple[int, int]] = []
        self._rolls = world2.RollTracker()
        self._board = world2.board_from_title(level_title)
        self._clearing_since: float | None = None  # after an event choice, tap through until the map
        self._miner = None  # 7x7 board, kept for the whole level (later visits refill pickaxes)
        self._miner_centers = None
        self._miner_used = 0
        self._miner_pending = None  # (row, col, point, signature) of a dig not yet confirmed
        self._miner_skips: set[tuple[int, int]] = set()  # taps that did not change a tile
        self._open_chest = False  # goblin raid: the blue chest is still closed
        self._unknown_saved: set[str] = set()
        self._min_skill_price = config.SHOP_SKILL_FLOOR
        self._left_shop_tokens: int | None = None  # tokens when the last shop was left
        self._flip_sig = None
        self._flip_rest: list[tuple[str, tuple[int, int]]] = []
        # Deduped across runs. A lookup is cheap; the file write happens once per new name.
        self._seen_skills = load_seen(DEBUG_DIR / "new_skills")
        self._seen_curses = load_seen(DEBUG_DIR / "new_cursed_vendor")
        self._seen_boons = load_seen(DEBUG_DIR / "boons")
        self._watch = world2.StuckWatch()
        self._event_snap = None
        self._event_since: float | None = None
        self._skill_wait: float | None = None
        self._luxury_attempted = False

    def play_level(self, *, dive=False) -> LevelScreen:
        """Play until the level ends, or return UNKNOWN when its menu shows without a result."""
        last_known = time.monotonic()
        last_tap, repeats, first_repeat = None, 0, time.monotonic()
        self._state, self._rerolled, self._doubles, self._last_offer = BuildState(), False, 0, None
        self._fortune_bought, self._fortune_tap = [], None
        self._reset_monk()
        self._campfire_waits = 0
        self._miner, self._miner_centers, self._miner_used = None, None, 0
        self._miner_wait_since = None
        self._miner_pending, self._miner_skips = None, set()
        self._clearing_since, self._open_chest = None, False
        self._unknown_saved = set()
        self._left_shop_tokens = None
        self._flip_sig, self._flip_rest = None, []
        self._watch = world2.StuckWatch()
        self._event_snap = None
        self._event_since = None
        self._skill_wait = None
        # A false "speed is locked" must not stick for the session. x4, once seen, does.
        self._speed_locked = False
        self._speed_cycle = []
        self._speed_pending = None
        self._speed_steps = 0
        self._event_bailed = False
        self._event_stuck_tap = None
        self._event_alts = []
        self._rolls.reset()
        duel_key, duel_taps, duel_at = None, 0, 0.0
        duel_reward_kind = None
        duel_reward_sent = False
        duel_reward_at = None
        autoplay_trace = None
        autoplay_frames = set()
        while True:
            img = self.device.screenshot()
            texts = self.ocr.read(img)
            if is_google_access_prompt(texts):
                raise PlayError("Google account prompt interrupted the level")
            from roguebot.expedition import guard_normal
            guard_normal(img, texts)
            if self._handle_luxury_pass(img, texts):
                # The very next action is a fresh screenshot, classified in this loop.
                continue
            if self._real_frame(img) and world2.card_screen(texts):
                img = wait_until_settled(self.device.screenshot, img)
                texts = self.ocr.read(img)
                if is_google_access_prompt(texts):
                    raise PlayError("Google account prompt interrupted the level")
                guard_normal(img, texts)
                if self._handle_luxury_pass(img, texts):
                    continue
            if is_star_list(texts):
                self._save_unknown(img, texts, "Star Challenge return without result")
                log.warning("Star Challenge returned to the list without a visible result")
                return LevelScreen.UNKNOWN
            if is_dive_menu(texts) and not spending_prompt(texts):
                if not dive:
                    self._fail("Dungeon Dive menu returned outside the Dive routine", img)
                log.info("Dungeon Dive menu observed during play; result unknown")
                return LevelScreen.UNKNOWN
            texts = self._reread_hp(img, texts)
            self._rolls.observe(texts)
            world2.LAST = None
            state = classify_level_screen(img, texts, self._core_build(), self._board, None,
                                           self._min_skill_price, rolls=self._rolls.cached(),
                                           left_shop_tokens=self._left_shop_tokens)
            if world2.LAST is not None and world2.LAST.event == "path":
                self._left_shop_tokens = None
            if world2.vendor_needs_shot(world2.LAST):
                self._capture_vendor(img, texts, world2.LAST)
            if (state.kind in (LevelScreen.DICE_DUEL_REWARD, LevelScreen.DICE_DUEL_PAYOUT)
                    or (duel_reward_at is not None and state.kind is LevelScreen.UNKNOWN)):
                now = time.monotonic()
                if duel_reward_kind is None or (
                        state.kind is LevelScreen.DICE_DUEL_PAYOUT and duel_reward_kind is not state.kind):
                    duel_reward_kind, duel_reward_sent = state.kind, False
                    duel_reward_at = now
                action = "payout dismissal" if duel_reward_kind is LevelScreen.DICE_DUEL_PAYOUT else "streak Claim"
                if now - duel_reward_at > config.UNKNOWN_SCREEN_TIMEOUT:
                    self._fail(f"Dice Battle: {action} or the following screen could not be verified", img)
                if state.tap and state.kind is duel_reward_kind and not duel_reward_sent:
                    duel_reward_sent = True
                    log.info("Dice Battle: %s dispatched", action)
                    self.device.tap(*state.tap)
                else:
                    time.sleep(config.POLL_INTERVAL)
                duel_key, last_tap, repeats = None, None, 0
                continue
            if duel_reward_at is not None:
                if duel_reward_sent:
                    action = "payout dismissal" if duel_reward_kind is LevelScreen.DICE_DUEL_PAYOUT else "streak Claim"
                    log.info("Dice Battle: observed %s after %s", state.kind.value, action)
                duel_reward_at, duel_reward_kind, duel_reward_sent = None, None, False
            state = self._world2(img, texts, state)
            log.debug("screen: %s", state.kind.value)
            raw_kind = state.kind

            if raw_kind is LevelScreen.SKILL_PICK:
                tap = self._pick_skill(texts, img)
                if tap is None and state.tap is None:
                    now = time.monotonic()
                    if self._skill_wait is None:
                        self._skill_wait = now
                    log.info("Skill pick not readable yet; waiting (%.0fs)", now - self._skill_wait)
                    state = LevelState(state.kind, None)
                else:
                    self._skill_wait = None
                    state = LevelState(state.kind, tap or state.tap)
            elif raw_kind is LevelScreen.SHOP:
                self._shop(texts, img)  # buys what the build wants and the coins allow; then state.tap exits
            elif raw_kind is LevelScreen.FORTUNE_TELLER:
                state = LevelState(state.kind, self._fortune(texts))
            elif raw_kind is LevelScreen.MONK and not self._monk_yielded:
                tap = self._monk_tap(texts, img)
                if self._monk_yielded and tap is None and state.tap is None:
                    state = LevelState(LevelScreen.UNKNOWN)  # nothing to tap: the unknown-screen guard applies
                elif not (self._monk_yielded and tap is None):
                    state = LevelState(LevelScreen.MONK, tap)
                # yielded with no handler tap but the classifier found SPIN/Leave: that tap is the recovery
            elif raw_kind is LevelScreen.MONK and state.tap is None:
                state = LevelState(LevelScreen.UNKNOWN)
            elif raw_kind in (LevelScreen.BOARD_READY, LevelScreen.AUTO_PLAY):
                self._fortune_bought = []  # back on the board: a later Fortune Teller is a new visit
                self._reset_monk()
            if raw_kind is not LevelScreen.MONK:
                self._monk_yielded = False

            if state.kind is LevelScreen.DOUBLE_REWARD:
                self._doubles += 1
                proceed = find(texts, labels.CONTINUE, exact=True)
                # No ads, or the x2 button stays after the tries: just continue
                if (not self.ads or self._doubles > config.DOUBLE_REWARD_TRIES) and proceed:
                    state = LevelState(LevelScreen.CONTINUE, proceed.center)
                elif not self.ads:  # Continue not read yet: never the ad button. Unknown, so the stuck guard applies
                    state = LevelState(LevelScreen.UNKNOWN)
            elif state.kind is LevelScreen.REVIVE and not self.ads:
                state = LevelState(LevelScreen.UNKNOWN)  # the free revive is a video: let the 10 s countdown run out

            if autoplay_trace and self._auto_held:
                self._trace_dive_autoplay(autoplay_trace, "after_hold", img, texts, state, autoplay_frames)
                if state.kind is LevelScreen.CONTINUE and state.tap:
                    self._trace_dive_autoplay(autoplay_trace, "continue", img, texts, state, autoplay_frames)
                elif state.kind in (LevelScreen.BOARD_READY, LevelScreen.AUTO_PLAY):
                    self._trace_dive_autoplay(autoplay_trace, "board", img, texts, state, autoplay_frames)
            if state.kind in (LevelScreen.BOARD_READY, LevelScreen.AUTO_PLAY) and self._ensure_double_speed(texts):
                continue
            if state.kind is LevelScreen.AUTO_PLAY and self._auto_held:
                log.info("Auto-play on")
                self._auto_held, self._auto_seen, self._auto_misses = False, True, 0
            elif state.kind is LevelScreen.BOARD_READY and self._auto_held:
                self._auto_held, self._auto_misses = False, self._auto_misses + 1
                if self._auto_seen and self._auto_misses < config.AUTO_PLAY_RETRIES:
                    log.info("Holding the dice did not start auto-play this time; holding again")
                else:
                    log.info("Holding the dice did not start auto-play; rolling by taps")
                    self._auto_missing = True

            if state.kind is LevelScreen.EVENT and state.tap is None and not world2.is_miner(texts):
                # The upgrade label was not on this frame. Reading the campfire in the same
                # breath as the previous screen (a skill pick dismissing) used to see only
                # "Descansar" and heal at 100% HP. Wait, then take the non-heal side.
                self._campfire_waits += 1
                if self._campfire_waits <= config.CAMPFIRE_REREADS:
                    log.info("Campfire: skill upgrade not readable, rereading (%d)", self._campfire_waits)
                    time.sleep(config.POLL_INTERVAL)
                    continue
                fallback = campfire_non_heal_tap(img, texts)
                self._campfire_waits = 0
                if fallback is None:
                    log.info("Campfire: no non-heal option; not restoring HP")
                    time.sleep(config.POLL_INTERVAL)
                    continue
                log.info("Campfire: upgrade still unreadable; choosing the non-heal option")
                state = LevelState(LevelScreen.EVENT, fallback)
            else:
                self._campfire_waits = 0

            if state.kind in (LevelScreen.VICTORY, LevelScreen.DEFEAT):
                log.info("Level finished: %s", state.kind.value)
                self.device.tap(*state.tap)
                return state.kind

            if state.kind is LevelScreen.UNKNOWN:
                # A fight, a claim, the board, a chest, or the miner is not an unknown event.
                quiet = (world2.is_miner(texts) or world2.known_screen(texts)
                         or world2.is_battle(texts) or world2.is_quiet_map(texts))
                if quiet:
                    last_known = time.monotonic()
                    if world2.is_battle(texts) or world2.is_quiet_map(texts):
                        self._clearing_since = None
                elif (self._clearing_since is not None
                        and time.monotonic() - self._clearing_since >= config.EVENT_CLEAR_TIMEOUT):
                    if world2.skip_unknown_save(texts):
                        log.info("Event follow-up is a battle, the board, or a chest; not saving it")
                    else:
                        self._save_unknown(img, texts, "after event")
                    if world2.transient_kind(texts) == "chest" or not world2.skip_unknown_save(texts):
                        log.warning("Event follow-up still up; tapping through")
                        state = LevelState(LevelScreen.CONTINUE, config.EVENT_CLEAR_TAP)
                        self._clearing_since = time.monotonic()
                    else:
                        self._clearing_since = None
                elif time.monotonic() - last_known > config.UNKNOWN_SCREEN_TIMEOUT and self._clearing_since is None:
                    self._fail("Stuck on an unknown screen", img)
            else:
                last_known = time.monotonic()
            watched = self._watch.see(world2.progress_signature(texts),
                                      last_known if state.kind is not LevelScreen.UNKNOWN else time.monotonic())
            if watched != "ok" and self._watchdog(img, texts, watched):
                return LevelScreen.DEFEAT

            snap = world2.event_snapshot(texts) if state.kind is LevelScreen.EVENT else None
            if (state.kind is LevelScreen.EVENT and self._event_snap is not None and snap != self._event_snap):
                repeats = 0
                self._event_bailed = False
                self._event_stuck_tap = None
                self._event_alts = []
                self._event_since = time.monotonic()
                log.info("W2 event changed (hp or description); keeping the chosen button")
            if state.kind is LevelScreen.EVENT:
                self._event_snap = snap
                if self._event_since is None:
                    self._event_since = time.monotonic()
            else:
                self._event_snap = None
                self._event_since = None

            if state.kind is LevelScreen.DICE_DUEL and (duel := dice_duel_round(texts)):
                last_tap, repeats = None, 0
                key = (duel.score, duel.choice.norm)
                if key != duel_key:
                    if duel_key is not None:
                        log.info("Dice Battle: score changed to %d", duel.score)
                    duel_key, duel_taps = key, 0
                now = time.monotonic()
                if duel_taps and now - duel_at < config.STUCK_TAP_SECONDS:
                    time.sleep(config.POLL_INTERVAL)
                    continue
                if duel_taps < 2:
                    button = duel.choice
                elif duel_taps == 2 and (stand := dice_duel_stalled_stand(texts, duel)):
                    log.warning("Dice Battle: Roll left the same score twice; trying Stand once")
                    button = stand
                else:
                    self._fail(f"Dice Battle: {duel.choice.text} did not advance score {duel.score}", img)
                duel_taps += 1
                duel_at = now
                log.info("Dice Battle: %s dispatched at score %d", button.text, duel.score)
                self.device.tap(*button.center)
                continue
            if state.kind is not LevelScreen.UNKNOWN:
                duel_key = None

            if state.tap:
                if _same_tap((state.kind, state.tap), last_tap):
                    repeats += 1
                else:
                    repeats, first_repeat = 1, time.monotonic()
                last_tap = (state.kind, state.tap)
                stuck = getattr(self, "_event_stuck_tap", None)
                if (self._event_bailed and state.kind is LevelScreen.EVENT and stuck is not None
                        and _same_tap((state.kind, state.tap), (state.kind, stuck))):
                    point = self._event_alts.pop(0) if self._event_alts else None
                    if point is None:
                        point = self._event_escape(texts, stuck)
                        log.info("W2 event still on the tap that did nothing; trying %s", point)
                    else:
                        log.info("W2 event still on the tap that did nothing; trying %s", point)
                    state = LevelState(LevelScreen.EVENT, point)
                    repeats, first_repeat = 1, time.monotonic()
                    last_tap = (state.kind, state.tap)
                if state.kind is LevelScreen.EVENT and repeats >= 3 and not self._event_bailed:
                    self._event_bailed = True
                    self._event_stuck_tap = state.tap
                    self._event_alts = world2.recovery_taps(texts, state.tap)
                    self._save_unknown(img, texts, "event stuck")
                    point = self._event_alts.pop(0) if self._event_alts else self._event_escape(texts, state.tap)
                    log.info("W2 event had no effect; trying %s", point)
                    state = LevelState(LevelScreen.EVENT, point)
                    repeats, first_repeat = 1, time.monotonic()
                    last_tap = (state.kind, state.tap)
                if repeats > config.MAX_REPEATED_TAPS and time.monotonic() - first_repeat > config.STUCK_TAP_SECONDS:
                    self._fail(f"Tapping {state.tap} on {state.kind.value} has no effect", img)
                if state.kind is LevelScreen.EVENT:
                    self._clearing_since = time.monotonic()
                if state.kind is LevelScreen.BOARD_READY and not self._auto_missing:
                    if dive and autoplay_trace is None:
                        autoplay_trace = str(time.time_ns())
                        self._trace_dive_autoplay(autoplay_trace, "before_hold", img, texts, state, autoplay_frames)
                    log.info("board_ready -> hold %s for auto-play", state.tap)
                    self.device.hold(*state.tap, config.AUTO_PLAY_HOLD)
                    self._auto_held = True
                    self._rolls.note_roll()
                else:
                    log.info("%s -> tap %s", state.kind.value, state.tap)
                    self.device.tap(*state.tap)
                    if state.kind is LevelScreen.BOARD_READY:
                        self._rolls.note_roll()
            else:
                last_tap, repeats = None, 0  # screen changed on its own: the last tap worked
                time.sleep(config.POLL_INTERVAL)

    @staticmethod
    def _trace_dive_autoplay(trace, phase, img, texts, state, seen):
        key = f"{trace}_{phase}"
        if key in seen:
            return
        body = f"{phase}: {state.kind.value}, tap={state.tap}\n" + "\n".join(t.text for t in texts)
        try:
            capture_once(DEBUG_DIR / "dive_autoplay", key, img, body, seen)
        except OSError as exc:
            log.warning("Could not save Dive auto-play diagnostic: %s", exc)

    def _handle_luxury_pass(self, img, texts) -> bool:
        if not is_luxury_pass(img, texts):
            # Only a recognized play state proves that a popup appearance ended.
            state = classify_level_screen(img, texts) if self._luxury_attempted else None
            if state and state.kind not in (LevelScreen.UNKNOWN, LevelScreen.LUXURY_PASS):
                self._luxury_attempted = False
            return False
        tap = dismissal_tap(img, texts)
        if tap is None or self._luxury_attempted:
            self._save_unknown(img, texts, "luxury pass blocked")
            raise LuxuryPassBlocked("Luxury Pass unchanged or outside-tap guards failed; "
                                    "automation stopped (debug/unknown_events)")
        self._luxury_attempted = True  # set before I/O; never reset by play_level retries
        log.info("Luxury Pass: one guarded outside tap, then read a fresh screen")
        self.device.tap(*tap)
        return True

    def _real_frame(self, img) -> bool:
        return img is not None and getattr(img, "ndim", 0) == 3 and img.shape[0] >= 400

    def _reread_hp(self, img, texts):
        """A max HP of 1, or no HP on a screen that shows the heart, is read again from the HUD crop."""
        if not self._real_frame(img) or self.ocr is None:
            return texts
        hud = world2.read_hud(texts)
        rejected = hud.hp is None and any(
            t.center[1] <= config.TOP_BAR_MAX_Y and world2._HP_LINE.match(t.norm.replace(" ", ""))
            for t in texts)
        wants = world2.match_event(texts) in ("boiling_springs", "goblin") or any(
            "boiling springs" in t.norm or "short rest" in t.norm or "momento de descanso" in t.norm
            for t in texts)
        if not rejected and not (wants and hud.hp is None):
            return texts
        return list(texts) + self.ocr.read(img, config.HP_CROP)

    def _watchdog_shot(self, img, action: str) -> None:
        DEBUG_DIR.mkdir(exist_ok=True)
        path = DEBUG_DIR / f"watchdog_{action}_{time.strftime('%Y%m%d_%H%M%S')}.png"
        if self._real_frame(img):
            cv2.imwrite(str(path), img)
        log.warning("Watchdog: %s (screenshot: %s)", action, path)

    def _watchdog(self, img, texts, action: str) -> bool:
        """Back arrow, then a safe exit, then end the level. True when the level is over."""
        global _level_abandoned
        self._watchdog_shot(img, action)
        if action == "stop":
            log.warning("Watchdog: screen unchanged for %.0fs; ending the level", config.WATCHDOG_STOP)
            _level_abandoned = True
            return True
        if action == "back":
            point = None
            if self._real_frame(img):
                point = back_arrow(img) or close_button(img)
            if point and not world2.tap_forbidden(point):
                log.warning("Watchdog: back %s", point)
                self.device.tap(*point)
                return False
            action = "exit"
        point = world2.safe_exit_point(texts)
        if point:
            log.warning("Watchdog: safe exit %s", point)
            self.device.tap(*point)
        else:
            log.warning("Watchdog: no back arrow or safe exit on this screen")
        return False

    def _event_escape(self, texts, failed):
        """Re-tap the icon. After the hard cap, the safe exit. Never the description text."""
        idle = 0.0 if self._event_since is None else time.monotonic() - self._event_since
        point = world2.safe_exit_point(texts)
        if idle >= config.EVENT_HARD_CAP and point is not None:
            log.warning("W2 event idle %.0fs; taking the exit", idle)
            return point
        return failed

    def _skill(self, card: SkillCard) -> Skill:
        """Catalog entry for this card. A user-locked tag (auto false) wins; otherwise a damage type
        read on the card itself wins over a stale saved tag, so a skill named shuriken is shuriken."""
        name = world2.clean_card_name(card.name)
        if name != card.name:
            card = replace(card, name=name)
        known = self.catalog.lookup(card.name, card.description, card.rarity, labels.active_language())
        if not known.auto:
            return known
        damage_type, nature, role = infer_tags(card.name, card.description)
        if damage_type and damage_type != known.damage_type:
            log.info("Skill %s read as %s from its card (saved tag %s)", card.name, damage_type,
                     known.damage_type or "-")
            return replace(known, damage_type=damage_type, nature=nature, role=role)
        return known

    def _offer_text(self, texts, cards) -> list[str]:
        """Full OCR of each card, not only the one line the name parser kept."""
        blobs = []
        for i, card in enumerate(cards):
            nxt = cards[i + 1].tag if i + 1 < len(cards) else None
            blob = world2.card_blob(texts, card.tag, nxt)
            blobs.append(blob or card.description or card.name)
        return blobs

    def _note_unknown_card(self, img, texts, card: SkillCard, description: str) -> None:
        name = world2.clean_card_name(card.name)
        key = skill_key(name)
        # A faded fragment is not recorded, so a later clean frame of the same skill is saved.
        if not key or skill_name_rejected(name, description) or world2.name_unreadable(name):
            return
        if self.catalog.contains(name):
            return
        body = (f"name: {name}\nrarity: {card.rarity}\n"
                f"description: {description}\n\n" + "\n".join(t.text for t in texts))
        capture_once(DEBUG_DIR / "new_skills", key, img, body, self._seen_skills)

    def _save_reroll(self, img, texts, skills) -> None:
        """Every reroll keeps a screenshot, so a core skill that was thrown away can be checked."""
        folder = DEBUG_DIR / "rerolls"
        folder.mkdir(parents=True, exist_ok=True)
        stem = folder / time.strftime("%Y%m%d_%H%M%S")
        n = 2
        while stem.with_suffix(".txt").exists():
            stem = folder / f"{time.strftime('%Y%m%d_%H%M%S')}_{n}"
            n += 1
        body = "reroll\n" + "\n".join(s.name for s in skills) + "\n\n" + "\n".join(t.text for t in texts)
        stem.with_suffix(".txt").write_text(body, encoding="utf-8")
        if self._real_frame(img):
            cv2.imwrite(str(stem.with_suffix(".png")), img)
        log.info("Reroll saved: %s", stem)

    def _pick_skill(self, texts, img=None) -> tuple[int, int] | None:
        """Tap point of the card the build wants, or of the reroll button. None if no card was read."""
        wide = (80, 720) if find(texts, labels.SKILL_PROMPT) else None
        cards = parse_skill_cards(texts, wide)
        if not cards:
            return None
        blobs = self._offer_text(texts, cards)
        if img is not None:
            for card, blob in zip(cards, blobs):
                self._note_unknown_card(img, texts, card, blob)
        if world2.is_boon_screen(texts):
            return self._pick_boon(img, texts, cards, blobs)
        skills = [self._skill(c) for c in cards]
        if len(cards) == 1 and (cards[0].rarity == "useless" or world2.normalize(cards[0].name) == "trash"):
            log.info("Skill: Trash (only choice)")
            self._rerolled = False
            return config.SCREEN_SIZE[0] // 2, cards[0].tag.center[1] + config.SKILL_TAP_BELOW_RARITY
        tags = [t for t in texts if t.center[1] > 400 and rarity_name(t)]
        partial = len(cards) < len(tags) or any(world2.name_unreadable(c.name) for c in cards)
        shown = core_index(skills, self.build)
        reroll = skill_reroll(texts)
        if partial and shown is None:
            log.info("Skill names still unreadable %s; not rerolling", [c.name for c in cards])
            return None
        i = shown if partial else choose(
            skills, self.build, self._state, can_reroll=reroll is not None and not self._rerolled)
        if i is None:
            if shown is not None:
                log.info("Not rerolling: core skill %s is showing", skills[shown].name)
                i = shown
            else:
                log.info("No wanted skill in %s: rerolling", [s.name for s in skills])
                self._save_reroll(img, texts, skills)
                if reroll is None:
                    return None
                self._rerolled = True
                return reroll.center
        if partial and shown is not None:
            log.info("Not rerolling: core skill %s is showing", skills[shown].name)
        self._rerolled = False
        offer = tuple(s.name for s in skills)
        if offer != self._last_offer:  # the same offer again = the last tap did not land: count it once
            self._state.take(skills[i])
        self._last_offer = offer
        log.info("Skill: %s (%s, %s, %s); cards %s", skills[i].name, skills[i].rarity,
                 skills[i].damage_type or "-", skills[i].role,
                 [f"{s.name}:{s.damage_type or '-'}" for s in skills])
        return config.SCREEN_SIZE[0] // 2, cards[i].tag.center[1] + config.SKILL_TAP_BELOW_RARITY

    def _pick_boon(self, img, texts, cards, blobs) -> tuple[int, int]:
        """Major boon. Rank by the interim list, log the full text, and keep one screenshot."""
        offers = [(world2.clean_card_name(c.name), blob) for c, blob in zip(cards, blobs)]
        i = world2.choose_boon(offers, self._core_build())
        log.info("Boon offer: %s", offers)
        log.info("Boon pick: %s", offers[i][0])
        key = skill_key(" ".join(name for name, _blob in offers)) or "boon"
        body = "pick: %s\n%s\n\n%s" % (offers[i][0], offers, "\n".join(t.text for t in texts))
        capture_once(DEBUG_DIR / "boons", key, img, body, self._seen_boons)
        skills = [self._skill(c) for c in cards]
        offer = tuple(s.name for s in skills)
        if offer != self._last_offer:
            self._state.take(skills[i])
        self._last_offer = offer
        self._rerolled = False
        return config.SCREEN_SIZE[0] // 2, cards[i].tag.center[1] + config.SKILL_TAP_BELOW_RARITY

    def _shop(self, texts, img=None) -> None:
        """Buy wanted skills the coins can pay, refreshing to find one while a refresh stays safe.

        An already-affordable wanted skill is bought before any refresh. A refresh (free, then
        paid, more than once) is used only when it leaves enough coins for a wanted skill.
        """
        tapped, free_used = set(), False
        last_money = None
        shot = img
        for _ in range(MAX_SHOP_STEPS):
            shop = parse_shop(texts)
            if shop is None or shop.money is None:
                break
            last_money = shop.money
            if shot is not None:
                for card in shop.cards:
                    self._note_unknown_card(shot, texts, card, card.description)
            cards = [c for c in shop.cards if not c.sold and c.cost is not None and c.name not in tapped]
            skills = [self._skill(c) for c in cards]
            preferred = shop_order(skills, self.build, self._state, can_reroll=True, fill=False)
            if preferred:
                affordable = [i for i in preferred if cards[i].cost <= shop.money]
                if affordable:
                    self._buy(shop, cards, skills, affordable[0], tapped)
                elif not self._refresh_shop(shop, [cards[i].cost for i in preferred], free_used):
                    break
                else:
                    free_used = free_used or shop.free_reroll is not None
            elif self._refresh_shop(shop, [], free_used):
                free_used = free_used or shop.free_reroll is not None
            else:
                fallback = shop_order(skills, self.build, self._state, can_reroll=False, fill=False) or []
                affordable = [i for i in fallback if cards[i].cost <= shop.money]
                if not affordable:
                    break
                self._buy(shop, cards, skills, affordable[0], tapped)
            shot = self.device.screenshot()
            texts = self.ocr.read(shot)
        if last_money is not None:
            self._left_shop_tokens = last_money

    def _buy(self, shop, cards, skills, i: int, tapped: set) -> None:
        log.info("Shop: buying %s (%s) for %d (coins %d)", skills[i].name,
                 skills[i].damage_type or skills[i].role, cards[i].cost, shop.money)
        self.device.tap(*cards[i].price.center)
        tapped.add(cards[i].name)
        self._state.take(skills[i])

    def _refresh_shop(self, shop, wanted_costs: list[int], free_used: bool) -> bool:
        """Tap the reroll when it is free, or when paying for it still leaves a wanted buy."""
        if shop.free_reroll is not None and not free_used:
            log.info("Shop: no affordable wanted skill, free refresh")
            self.device.tap(*shop.free_reroll.center)
            return True
        if shop.reroll is None or shop.reroll_cost is None or shop.money is None:
            return False
        if shop.reroll_cost > config.SHOP_REFRESH_MAX:
            log.info("Shop: refresh costs %d (>50); keeping the coins", shop.reroll_cost)
            return False
        if not refresh_leaves_a_buy(shop.money, shop.reroll_cost, wanted_costs):
            log.info("Shop: refresh (%d) would leave too few coins (have %d)", shop.reroll_cost, shop.money)
            return False
        log.info("Shop: refresh for %d (coins %d)", shop.reroll_cost, shop.money)
        self.device.tap(*shop.reroll.center)
        return True

    def _fortune(self, texts) -> tuple[int, int] | None:
        """Fortune Teller: buy the balls in FORTUNE_BUYS order while the orbs allow, then the back arrow.
        A buy counts once the orb counter drops (a missed tap is tapped again); None = wait for it."""
        teller = parse_fortune_teller(texts)
        if self._fortune_tap:
            chance, orbs, tapped = self._fortune_tap
            if teller.orbs is not None and teller.orbs < orbs:
                self._fortune_bought.append(chance)
            elif time.monotonic() - tapped < config.FORTUNE_RETAP_AFTER:
                return None
            self._fortune_tap = None
        if teller.orbs is not None:
            for chance, times in config.FORTUNE_BUYS:
                if (self._fortune_bought.count(chance) < times and chance in teller.balls
                        and teller.orbs >= config.FORTUNE_COST[chance]):
                    log.info("Fortune Teller: %d%% ball (orbs %d)", chance, teller.orbs)
                    self._fortune_tap = chance, teller.orbs, time.monotonic()
                    return teller.balls[chance]
        return config.FORTUNE_TELLER_BACK

    def _reset_monk(self) -> None:
        self._monk_spins, self._monk_armed, self._monk_leave_since = 0, None, None
        self._monk_since, self._monk_retapped, self._monk_yielded = None, False, False

    def _monk_claim(self, texts) -> tuple[int, int] | None:
        """The reward overlay after a spin ("Tap anywhere to claim" / "You Received")."""
        claim = find(texts, labels.TAP_TO_CLAIM)
        if claim is not None:
            return claim.center
        if find(texts, labels.MONK_REWARD) is not None:
            return config.SCREEN_SIZE[0] // 2, config.SCREEN_SIZE[1] // 2
        return None

    def _monk_wait(self, img, texts, message: str) -> tuple[int, int] | None:
        """One frame of a Monk wait. Past MONK_WAIT_TIMEOUT, recover instead of returning None forever."""
        now = time.monotonic()
        if self._monk_since is None:
            self._monk_since = now
        if now - self._monk_since >= config.MONK_WAIT_TIMEOUT:
            return self._monk_give_up(img, texts)
        log.info(message)
        return None

    def _monk_give_up(self, img, texts) -> tuple[int, int] | None:
        """The wait never ended. Warn, keep a screenshot, tap a reward or Leave if one is readable,
        and hand the screen back to the level loop (unknown-screen / repeated-tap guards)."""
        waited = 0.0 if self._monk_since is None else time.monotonic() - self._monk_since
        log.warning("Wise Monk: timed out after %.0fs with %d/%d spins claimed; recovering",
                    waited, self._monk_spins, config.MONK_SPINS)
        if img is not None:
            DEBUG_DIR.mkdir(exist_ok=True)
            path = DEBUG_DIR / f"monk_{time.strftime('%Y%m%d_%H%M%S')}.png"
            cv2.imwrite(str(path), img)
            log.warning("Wise Monk: saved %s", path)
        self._monk_yielded = True
        self._monk_armed = None
        self._monk_since = None
        self._monk_leave_since = None
        self._monk_retapped = False
        claim = self._monk_claim(texts)
        if claim is not None:
            log.info("Wise Monk: recovery tap on the reward")
            return claim
        cont = find(texts, labels.TAP_TO_CONTINUE) or find(texts, labels.CONTINUE, exact=True)
        if cont is not None:
            log.info("Wise Monk: recovery tap to continue")
            return cont.center
        leave = find(texts, labels.LEAVE, exact=True)
        if leave is not None:
            log.info("Wise Monk: recovery tap on Leave")
            return leave.center
        log.info("Wise Monk: no reward or Leave to tap; back to screen detection")
        return None

    def _monk_tap(self, texts, img=None) -> tuple[int, int] | None:
        """Wise Monk: spin twice, claim each reward, then leave. HP is never a reason to stop early.

        A spin counts only when its reward overlay is tapped, so the next spin cannot start
        on the assumption that the previous one finished. The button still being there after
        MONK_SPIN_SETTLE means the tap missed: it is tapped once more and still not counted.
        The button leaving the screen means the wheel is spinning; that is not a finished spin.
        Salir before both claims is ignored until the spin button fails to come back.
        Every wait is bounded by MONK_WAIT_TIMEOUT.
        """
        claim = self._monk_claim(texts)
        if claim is not None:
            if self._monk_armed is not None:
                self._monk_spins += 1
                self._monk_armed = None
                log.info("Wise Monk: spin %d/%d done", self._monk_spins, config.MONK_SPINS)
            self._monk_leave_since = None
            self._monk_since = None
            self._monk_retapped = False
            log.info("Wise Monk: claiming the reward")
            return claim
        spin = monk_spin_button(texts)
        leave = find(texts, labels.LEAVE, exact=True)
        if spin is not None and self._monk_spins < config.MONK_SPINS:
            self._monk_leave_since = None
            now = time.monotonic()
            if self._monk_armed is None:
                self._monk_armed = now
                self._monk_since = now
                self._monk_retapped = False
                log.info("Wise Monk: spin %d/%d", self._monk_spins + 1, config.MONK_SPINS)
                return spin.center
            if not self._monk_retapped and now - self._monk_armed >= config.MONK_SPIN_SETTLE:
                self._monk_retapped = True
                self._monk_armed = now
                log.info("Wise Monk: spin %d/%d was not claimed; tapping SPIN again",
                         self._monk_spins + 1, config.MONK_SPINS)
                return spin.center
            return self._monk_wait(img, texts, "Wise Monk: waiting for the reward of spin %d/%d"
                                    % (self._monk_spins + 1, config.MONK_SPINS))
        if leave is not None and self._monk_armed is None and self._monk_spins >= config.MONK_SPINS:
            self._monk_since = None
            return leave.center
        if leave is not None and spin is None:
            if self._monk_leave_since is None:
                self._monk_leave_since = time.monotonic()
            if time.monotonic() - self._monk_leave_since >= config.MONK_LEAVE_WAIT:
                log.info("Wise Monk: spin button did not return (%d/%d claimed); leaving",
                         self._monk_spins, config.MONK_SPINS)
                self._monk_armed = None
                self._monk_since = None
                self._monk_retapped = False
                return leave.center
            return self._monk_wait(img, texts, "Wise Monk: waiting to spin again (%d/%d)"
                                    % (self._monk_spins, config.MONK_SPINS))
        if self._monk_armed is not None:
            return self._monk_wait(img, texts, "Wise Monk: waiting for the reward of spin %d/%d"
                                    % (self._monk_spins + 1, config.MONK_SPINS))
        if self._monk_spins >= config.MONK_SPINS:
            return self._monk_wait(img, texts, "Wise Monk: waiting to leave")
        return self._monk_wait(img, texts, "Wise Monk: waiting to spin again (%d/%d)"
                                % (self._monk_spins, config.MONK_SPINS))

    def _ensure_double_speed(self, texts) -> bool:
        """Cycle the speed button to the highest it offers. Returns True if it tapped.

        x4 is VIP and is not shown by a badge while x1 or x2 is selected, so the only way to
        know is to tap and read the label. Stop when the label reads x4, or when it comes back
        to one already seen (x4 is not on this account) and the current label is the highest of
        those. A tap that does not change the label means the button is not usable this level.
        Seeing x4 once is remembered for the session. A missing badge is not "not unlocked".
        """
        speed = game_speed(texts)
        if speed is None or self._speed_locked:
            return False
        if speed == 4:
            arrived = not self._x4_available or self._speed_pending is not None or bool(self._speed_cycle)
            self._x4_available = True
            self._speed_cycle = []
            self._speed_pending = None
            self._speed_steps = 0
            if arrived:
                log.info("Speed is x4")
            return False
        if self._speed_pending is not None and speed == self._speed_pending:
            self._speed_locked = True
            self._speed_pending = None
            log.info("Speed button did not change from x%s", speed)
            return False
        self._speed_pending = None
        if speed not in self._speed_cycle:
            self._speed_cycle.append(speed)
            return self._tap_speed(speed)
        best = max(self._speed_cycle)
        if self._x4_available and self._speed_steps < 4:
            return self._tap_speed(speed)
        if speed != best:
            return self._tap_speed(speed)
        log.info("Highest speed available is x%s", best)
        self._speed_cycle = []
        self._speed_steps = 0
        return False

    def _tap_speed(self, speed: int) -> bool:
        self._speed_steps += 1
        if self._speed_steps > 6:
            self._speed_locked = True
            log.info("Leaving speed at x%s", speed)
            return False
        self._speed_pending = speed
        log.info("Cycling speed from x%s", speed)
        self.device.tap(*config.SPEED_BUTTON)
        return True

    def _core_build(self) -> Build:
        return world2.active_build(self.build, settings.load())

    def _world2(self, img, texts, state: LevelState) -> LevelState:
        """Miner, unknown events, and the goblin chest. Known events are already in `state`."""
        if world2.is_skill_info(texts):
            return LevelState(LevelScreen.CONTINUE, close_button_any_size(img) if self._real_frame(img) else None)
        if world2.is_skills_overlay(texts):
            point = config.SKILLS_BACK
            if self._real_frame(img):
                point = back_arrow(img) or point
            log.info("Skills overlay: back %s", point)
            return LevelState(LevelScreen.EVENT, point)
        nxt = world2.powerup_next(texts)
        if nxt is not None:
            log.info("POWER UP result: NEXT")
            return LevelState(LevelScreen.CONTINUE, nxt.center)
        if world2.is_bandits(texts):
            if world2.bandits_done(texts):
                log.info("Captured by Bandits: escaped")
                return LevelState(LevelScreen.CONTINUE, (config.SCREEN_SIZE[0] // 2, config.SCREEN_SIZE[1] // 2))
            log.info("Captured by Bandits: rolling the dice")
            return LevelState(LevelScreen.EVENT, config.BANDITS_DICE)
        if world2.is_miner(texts):
            return LevelState(LevelScreen.EVENT, self._miner_tap(img, texts))
        if state.kind in (LevelScreen.BOARD_READY, LevelScreen.AUTO_PLAY):
            if self._clearing_since is not None:
                hud = world2.read_hud(texts)
                log.info("W2 back on the map: hp=%s/%s tokens=%s", hud.hp, hud.max_hp, hud.tokens)
            self._clearing_since = None
            self._miner_used = 0
            self._miner_pending = None
            self._miner_skips = set()
            self._flip_sig, self._flip_rest = None, []
            self._open_chest = False
            self._event_bailed = False
            self._event_stuck_tap = None
            self._event_alts = []
        if world2.is_shop_screen(texts):
            # The greeting and the item lines look like an event title. Buying happens in _shop;
            # do not hand this frame to the unknown-event catcher (it taps Exit).
            if state.kind is LevelScreen.SHOP:
                return state
            leave = find(texts, labels.LEAVE, exact=True)
            return LevelState(LevelScreen.SHOP, leave.center if leave else state.tap)
        if world2.transient_kind(texts):
            return state
        if find(texts, labels.MONK):
            # The reward overlay ("You Received" / "Tap anywhere to claim") belongs to the
            # monk handler, which taps the claim line. A generic center tap would skip a spin.
            return state
        if world2.match_event(texts) == "goblin" and world2.LAST and world2.LAST.choice == "raid":
            self._open_chest = True
        if (state.kind is not LevelScreen.UNKNOWN or world2.is_quiet_map(texts)
                or find(texts, labels.REVIVE_PROMPT)):
            return state
        # Fights, skill picks and path forks are not unknown events. Path choice already
        # happened in classify (level_tap). A battle is waited out. A skill pick is the
        # normal picker, which runs after this returns.
        if world2.is_battle(texts):
            return LevelState(LevelScreen.FIGHT)
        if world2.ordinary_level_screen(texts):
            return state
        passive = world2.known_screen(texts)
        if passive == "battle" and state.kind is LevelScreen.UNKNOWN:
            return LevelState(LevelScreen.FIGHT)
        if passive == "claim" and not state.tap:
            point = world2.dismiss_point(texts) or (config.SCREEN_SIZE[0] // 2, config.SCREEN_SIZE[1] // 2)
            return LevelState(LevelScreen.CONTINUE, point)
        if passive:
            # Victory, dice, and a claim that already has a tap. Do not save them as unknown.
            return state
        title = world2.event_title(texts)
        if title and not world2.is_known_title(title) and world2.looks_like_event(texts):
            self._save_unknown(img, texts, title)
            leave = world2.safe_leave_label(texts)
            if leave is not None:
                point = world2.choice_tap(leave, texts)
                if world2.tap_forbidden(point):
                    log.info("Unknown event %s: safe option sits on the speed button; waiting", title)
                    return state
                log.info("Unknown event %s: %s", title, leave.text)
                return LevelState(LevelScreen.EVENT, point)
            # TODO: remove coin flip after full data.
            flipped = self._coin_flip(texts, title)
            if flipped is not None:
                return LevelState(LevelScreen.EVENT, flipped)
            log.info("Unknown event %s: no safe option; waiting", title)
            return state
        if self._open_chest and state.kind is LevelScreen.UNKNOWN:
            chest = world2.find_blue_chest(img)
            if chest:
                self._open_chest = False
                log.info("Goblin raid: opening the chest")
                return LevelState(LevelScreen.EVENT, chest)
        return state

    def _miner_tap(self, img, texts) -> tuple[int, int] | None:
        """Dig unopened tiles until the pickaxes are gone, then tap Leave.

        Leave is not on screen before that, and this path never asks the coin flip to
        pick an exit. A tap that does not change its tile is not counted; the next
        unopened tile is tried instead.
        """
        leave = find(texts, labels.LEAVE, exact=True)
        if leave is not None:
            self._miner_pending = None
            log.info("Treasure Miner: out of pickaxes")
            return leave.center
        if world2.miner_out(texts):
            return self._miner_wait_for_leave()
        claim = find(texts, labels.TAP_TO_CLAIM)
        if claim:
            return claim.center
        viewed = world2.read_miner_grid(img, texts)
        if viewed is None:
            centers = world2.fallback_miner_centers()
            board = self._miner if self._miner is not None else world2.blank_miner()
            log.info("Treasure Miner: grid not located; using the measured fallback")
        else:
            board, centers = viewed
            board = world2.merge_board(self._miner, board)
        if self._miner_pending:
            r, c, point, sig = self._miner_pending
            if world2.tile_changed(sig, world2.cell_signature(img, point)):
                if board[r][c] == world2.UNK:
                    board[r][c] = world2.DUG
                self._miner_used += 1
                self._miner_skips.discard((r, c))
                log.info("Treasure Miner: dig %s changed the tile (%d pickaxes left)",
                         (r, c), max(0, world2.MINER_PICKAXES - self._miner_used))
            else:
                self._miner_skips.add((r, c))
                log.info("Treasure Miner: dig %s did not change the tile; trying another", (r, c))
            self._miner_pending = None
        for rr in range(world2.MINER_SIZE):
            for cc in range(world2.MINER_SIZE):
                if board[rr][cc] != world2.UNK:
                    self._miner_skips.discard((rr, cc))
        self._miner = board
        self._miner_centers = centers
        icons = world2.count_pickaxes(img, centers)
        log.debug("Treasure Miner: icons=%s confirmed digs=%d", icons, self._miner_used)
        counted = world2.MINER_PICKAXES - self._miner_used
        # Confirmed digs are authoritative; neither stuck-high nor stuck-low icons override them.
        left = max(0, counted)
        # Leave is the real end (it appears only after the last pickaxe). A 0 from the
        # icon reader must not stop the digs early. Nine confirmed tile changes is the
        # other stop, and then we wait for Leave instead of flipping a coin.
        if left <= 0:
            return self._miner_wait_for_leave()
        self._miner_wait_since = None
        nxt = world2.next_unopened(board, self._miner_skips)
        if nxt is None:
            # Discard a stale merged board, re-locate with the measured fallback, and retry.
            board, centers = world2._board_at(img, world2.scaled_fallback_centers(img))
            self._miner, self._miner_centers = board, centers
            self._miner_skips.clear()
            nxt = world2.next_unopened(board)
            if nxt is None:
                # Misclassified cracked tiles: probe an unconfirmed cell, never a popup control.
                nxt = (self._miner_used // world2.MINER_SIZE, self._miner_used % world2.MINER_SIZE)
        r, c = nxt
        if (r, c) in self._miner_skips:
            # Every unopened cell missed once. Try the board again instead of stopping.
            self._miner_skips.clear()
        point = centers[r][c]
        self._miner_pending = (r, c, point, world2.cell_signature(img, point))
        log.info("Treasure Miner: dig %s (%d pickaxes left) -> tap %s", nxt, left, point)
        return point

    def _miner_wait_for_leave(self):
        now = time.monotonic()
        since = getattr(self, "_miner_wait_since", None)
        if since is None:
            self._miner_wait_since = now
        elif now - since >= 8:
            log.info("Treasure Miner: Leave missing after spent pickaxes; using Android back")
            self.device.back()
            self._miner_wait_since = now
        return None

    def _coin_flip(self, texts, title: str) -> tuple[int, int] | None:
        """TODO: remove coin flip after full data.

        One random safe button. If that tap does not change the screen, the next
        button is tried. Gems, gold, and the VIP x4 badge are never in the list.
        The miner does not use this.
        """
        if world2.is_miner(texts) or not world2.COIN_FLIP_TEMPORARY:
            return None
        dismiss = world2.dismiss_point(texts)
        if dismiss is not None:
            log.info("Unknown event %s: tap anywhere", title)
            return dismiss
        sig = tuple(t.norm for t in texts)
        if self._flip_sig == sig:
            if not self._flip_rest:
                return None
            label, point = self._flip_rest.pop(0)
            world2.coin_flip_temporary([label] + [n for n, _p in self._flip_rest], pick=label)
            return point
        options = world2.coin_flip_labels(texts)
        if not options:
            self._flip_sig, self._flip_rest = None, []
            return None
        labels = [name for name, _point in options]
        pick = world2.coin_flip_temporary(labels)
        if pick is None:
            return None
        idx = labels.index(pick)
        ordered = options[idx:] + options[:idx]
        self._flip_sig = sig
        self._flip_rest = list(ordered[1:])
        log.info("Unknown event %s: %s", title, ordered[0][0])
        return ordered[0][1]

    def _capture_vendor(self, img, texts, decision) -> None:
        """Unknown blessing/curse lines, once each, with both cards' OCR."""
        lines = list(decision.inputs.get("unknown") or [])
        if not lines:
            if not decision.inputs.get("left_parsed"):
                lines.append(decision.inputs.get("left_text") or "left unparsed")
            if not decision.inputs.get("right_parsed"):
                lines.append(decision.inputs.get("right_text") or "right unparsed")
        body = f"pick: {decision.choice}\n\n" + "\n".join(t.text for t in texts)
        for line in lines:
            key = world2.slug(str(line))
            if not key:
                continue
            capture_once(DEBUG_DIR / "new_cursed_vendor", key, img, f"line: {line}\n{body}",
                         self._seen_curses)

    def _save_unknown(self, img, texts, title: str) -> None:
        slug = world2.slug(title)
        if slug in self._unknown_saved:
            return
        self._unknown_saved.add(slug)
        folder = DEBUG_DIR / "unknown_events"
        folder.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d_%H%M%S")
        stem = folder / f"{stamp}_{slug}"
        if img is not None:
            cv2.imwrite(str(stem.with_suffix(".png")), img)
        stem.with_suffix(".txt").write_text("\n".join(t.text for t in texts), encoding="utf-8")
        log.info("Unknown event saved: %s", stem)

    def _fail(self, msg: str, img) -> None:
        DEBUG_DIR.mkdir(exist_ok=True)
        path = DEBUG_DIR / f"play_{time.strftime('%Y%m%d_%H%M%S')}.png"
        cv2.imwrite(str(path), img)
        raise PlayError(f"{msg} (screenshot: {path})")
