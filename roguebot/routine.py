"""Full routine: daily rewards (web claim and free spin), VIP cards, mail, the daily modes
(Arena, Dojo, Tower, Dungeon Dive, Crystal Mines, Pet Kingdom), patrol and the guild
(raid, free donation, personal vault) without leaving the guild map in between.
Each part spends its tickets/attempts; a part that gets stuck is reported as failed and the
routine goes on with the next one."""

import logging
import re
import time
from pathlib import Path
from typing import Callable

import cv2

from roguebot import config, labels as L, settings
from roguebot.build import Build
from roguebot.device import Device
from roguebot.mode_screens import (FightResult, DojoScreen, dojo_unavailable, back_arrow, daily_claim, fight_in_progress, fight_skip, free_donation, parse_patrol, parse_quick_patrol, guild_hall, guild_hall_donate, guild_screen, guild_vault, in_guild, is_guild_map, is_modes_list, mail_claim_all, menu_entry, mode_closed, mode_entry, parse_arena, parse_arena_opponents,
                                   DIVE_UNVERIFIED_COST, parse_dive, dive_confirmation, dive_modifiers_continue, dive_spending_prompt,
                                   is_dive_intro, is_dive_menu, is_crimson_tower_title, spending_prompt,
                                   parse_dojo, parse_dungeon_popup, parse_fight_result, parse_raid,
                                   parse_skill_choice, parse_tower, tower_fight_in_progress, TowerScreen, personal_vault_claim, pick_opponent,
                                   quick_patrol_close, quick_patrol_open, vip_cards_icon, vip_claim_all,
                                   web_back_to_shop, web_claim_now, web_collected, web_daily_claim, web_free_spin,
                                   web_page_ready, web_wheel_spin, web_you_won, weekly_silver_vault, vault_reward_claim)
from roguebot.mode_picker import ModeSkillPicker
from roguebot.navigation import NavigationError, Navigator, _still_there
from roguebot.play import PlayError
from roguebot.request import ROUTINE_PARTS
from roguebot.mode_screens import is_tower_pouch, tower_pouch_continue
from roguebot.screens import (LevelScreen, classify_level_screen, close_button, close_button_any_size, is_loading,
                              daily_login_close, parse_energy, parse_lobby, popup_close, vault_cinematic)
from roguebot.skills import Catalog
from roguebot.vision import Ocr, Text, find

log = logging.getLogger(__name__)
DEBUG_DIR: Path | None = None  # optional source/test override

PARTS = tuple(part for part in ROUTINE_PARTS if part != "daily_spin")  # one browser visit
MODE_PARTS = ("arena", "dojo", "tower", "dive", "mines", "pets")  # run from the modes list without going back to the lobby
GUILD_PARTS = ("raid", "donate", "vault")  # stay on the guild map between these
MAX_BACK_STEPS = 8   # screens to back out of (popups, arena panel, mode screen) to reach the modes list
DONE, SKIPPED, FAILED = "done", "skipped", "failed"
LOBBY_RETRIES = 3     # lobby reads before using whatever shows (the game may open a screen by itself)
SCREEN_TIMEOUT = 20  # seconds to wait for an expected screen
PART_RESTARTS = 2    # emulator restarts a part may cause before the routine marks it failed and moves on
PRESS_RETAP_AFTER = 4  # seconds with a pressed button still in place before tapping it again
PRESS_RETAPS = 2


class StuckError(NavigationError):
    """A part failed and the lobby can't be reached: the run restarts the emulator and resumes the
    routine at the next part."""


class DiveRecoveryBlocked(RuntimeError):
    """Dive could not verify a safe return; stop without generic recovery or retries."""


class VaultRecoveryBlocked(RuntimeError):
    """A vault transition was not verified; leave the screen for manual recovery."""


class Routine:
    def __init__(self, device: Device, ocr: Ocr, nav: Navigator, ads: bool = False,
                 play_level: Callable[[], object] | None = None, build: Build = Build(),
                 catalog: Catalog | None = None, skip_fights: bool = False):
        self.play_level = play_level  # plays a level board to its end (Player.play_level): Dungeon Dive runs
        self.build = build            # skill picks in Dojo / raid fights follow the build, like levels
        self.catalog = catalog
        self.ads = ads  # watch ads (dungeon tickets, quick patrol); only with an account that skips them
        self.skip_fights = skip_fights  # paid green Skip on mode fights; off, and when the button is grey
        self.device = device
        self.ocr = ocr
        self.nav = nav
        self.patrol_wait: float | None = None  # set by patrol(): seconds until it is worth opening again
        self._pushed = None  # one frame put back so a guild-map read can be used twice
        self._dive_recovery_blocked = False
        self._tower_exhausted = False
        self._tower_chest_pending = False

    def run_parts(self, progress: dict | None = None, *, selected: tuple[str, ...] | None = None) -> list[tuple[str, str]]:
        """Run selected parts in their usual order; returns (part, status) pairs.

        `progress` outlives an emulator restart (make_runner's state): parts already finished are not
        run again, so the routine resumes at the part that was running. A part that keeps breaking the
        run (more than PART_RESTARTS restarts) is marked failed and skipped."""
        progress = {} if progress is None else progress
        results = progress.setdefault("parts", [])
        tries = progress.setdefault("part_tries", {})
        finished = {part for part, _ in results}
        enabled = ROUTINE_PARTS if selected is None else selected
        daily_part = "daily" if "daily" in enabled else "daily_spin"
        order = tuple(daily_part if part == "daily" else part for part in PARTS)
        parts = tuple(part for part in order if part in enabled)
        daily = self.daily if "daily_spin" in enabled else lambda: self.daily(spin=False)
        if progress.get("tower_return_pending"):
            self.nav.go_to_lobby()
            progress.pop("tower_return_pending")
        steps = {"arena": self.arena, "dojo": self.dojo, "dive": self.dive, "daily": daily, "mail": self.mail,
                 "daily_spin": lambda: self.daily(collect=False),
                 "tower": self.tower, "mines": lambda: self.dungeon(L.MINES),
                 "pets": lambda: self.dungeon(L.PETS), "raid": self.raid, "vip": self.vip, "patrol": self.patrol,
                 "donate": self.donate, "vault": self.vault}
        for part, following in zip(parts, parts[1:] + (None,)):
            if part in finished:
                continue
            tries[part] = tries.get(part, 0) + 1
            if tries[part] > PART_RESTARTS + 1:
                log.error("Routine: %s broke the run %d times, skipping it", part, tries[part] - 1)
                results.append((part, FAILED))
                continue
            log.info("Routine: %s%s", part, f" (again after a restart, try {tries[part]})" if tries[part] > 1 else "")
            try:
                status = steps[part]()
            except (NavigationError, PlayError) as e:
                log.error("Routine: %s failed: %s", part, e)
                status = FAILED
            results.append((part, status))
            if self._dive_recovery_blocked:
                raise DiveRecoveryBlocked("Dungeon Dive return to modes was not verified; manual recovery required")
            if part == "tower" and self._tower_exhausted:
                progress["tower_return_pending"] = True
            # Stay in the modes tab between modes, and on the guild map between raid, donation and vault.
            # The lobby otherwise (after daily, before the raid, and before the levels).
            if part in GUILD_PARTS and following in GUILD_PARTS and self._back_to_guild():
                continue
            if part in MODE_PARTS and following in MODE_PARTS and self._back_to_modes():
                progress.pop("tower_return_pending", None)
                continue
            try:
                self.nav.go_to_lobby()
            except NavigationError as e:
                log.error("Routine: could not verify a return after %s: %s", part, e)
                if status == FAILED or progress.get("tower_return_pending"):
                    raise StuckError(f"Stuck after {part}: {e}") from e
            else:
                progress.pop("tower_return_pending", None)
        return results

    # --- parts ---------------------------------------------------------------------------

    def arena(self) -> str:
        """While there are tickets: fight the strongest opponent that is not stronger than us."""
        if not self._open_mode(L.ARENA):
            log.info("Arena: closed for now")
            return SKIPPED
        for _ in range(config.MAX_MODE_ACTIONS):
            screen = self._wait_for(lambda img, texts: self._claim_or(texts, lambda t: parse_arena(img, t, self.ocr)),
                                    "arena screen")
            if screen.tickets < 1:
                log.info("Arena: no tickets left")
                return DONE
            self._press(screen.challenge, lambda texts: parse_arena_opponents(texts) is not None)
            panel = self._wait_for(self._arena_panel, "arena opponent list")
            choice = pick_opponent(panel.own_power, panel.opponents)
            if choice is None and panel.free_refresh:
                log.info("Arena: every opponent is stronger, using the free refresh")
                self._tap(panel.free_refresh)
                time.sleep(config.UI_SETTLE)
                panel = self._wait_for(self._arena_panel, "arena opponent list")
                choice = pick_opponent(panel.own_power, panel.opponents)
            if choice is None:
                if not panel.opponents:
                    self._fail("No arena opponents recognized")
                choice = min(panel.opponents, key=lambda o: o.power)
            log.info("Arena: power %d vs %d of %s (%d tickets)", panel.own_power, choice.power,
                     [o.power for o in panel.opponents], screen.tickets)
            self._tap(choice.challenge)
            self._fight()
        self._fail("Arena did not run out of tickets")

    def _arena_panel(self, img, texts: list[Text]):
        return self._claim_or(texts, lambda t: parse_arena_opponents(t, img, self.ocr))

    def tower(self) -> str:
        """Climb until the first defeat or until no tickets are left.

        Floors 1-9 show Next (or "Próximo piso"): tap it and stay in the fight. The ticket count
        is not what decides that — a wrong count used to tap Okay and bounce back to the tower
        menu. Floor 10 has no Next: Okay, then the chest on the clear screen.

        Next starts the next floor's fight at once (Round 1 is already on screen). That fight is
        waited out. A fixed action budget must not give up in the second after Next: four cleared
        towers are 40 floors, which used to expire the budget as floor 10 of the next tower began.
        Floor-index changes and observed fights reset the elapsed stall timer. Repeated reads
        of the same victory without a transition eventually fail; advancing floors have no action cap.
        """
        self._tower_exhausted = False
        self._tower_chest_pending = False
        self._open_mode(L.TOWER)
        climbing = False  # Next was tapped: the next floor follows, the tower menu does not
        last_floor = None
        progress_at = time.monotonic()
        while True:
            if not climbing:
                screen = self._wait_for(
                    lambda img, texts: (self._tower_or_chest(texts) if is_tower_pouch(texts)
                                        else self._claim_or(texts, self._tower_or_chest)),
                    "tower screen")
                if screen.tickets < 1:
                    return self._finish_tower_exhausted()
                log.info("Tower: challenge (%d tickets)", screen.tickets)
                self._press(screen.challenge, lambda texts: (
                    (current := parse_tower(texts)) is None or current.tickets != screen.tickets))
            img, texts = self._capture()
            # A skip can finish before a Round frame is observed. Its floor index is progress too.
            floor = self._tower_floor(texts)
            self._push(img, texts)
            result = self._fight(next_floor=True, after_next=climbing)
            if isinstance(result, TowerScreen):
                if not result.tickets:
                    return self._finish_tower_exhausted()
                climbing = False
                continue
            if not result.victory:
                return DONE
            if any(floor) and floor != last_floor:
                last_floor, progress_at = floor, time.monotonic()
            if result.next_floor:
                climbing = True
            else:
                log.info("Tower: floor cleared")  # Okay, then the chest if the tower is done
                climbing = False
            if result.saw_fight:
                progress_at = time.monotonic()
            elif time.monotonic() - progress_at >= config.MODE_FIGHT_TIMEOUT:
                self._fail("Tower did not finish: stuck on the same result")

    def _finish_tower_exhausted(self) -> str:
        log.info("Tower: no tickets left")
        self._tower_exhausted = True
        return DONE

    @staticmethod
    def _tower_floor(texts: list[Text]) -> tuple[str | None, int | None]:
        title = next((t.norm for t in texts if is_crimson_tower_title(t)
                      or re.fullmatch(r"(?:tower of heroes|torre de los heroes) \d+", t.norm)), None)
        floor = next((int(m[1]) for t in texts if (m := re.fullmatch(r"(?:floor|piso)\s*(\d+)", t.norm))), None)
        return title, floor

    @staticmethod
    def _tower_loading(texts: list[Text]) -> bool:
        return any(t.norm.rstrip(".…").strip() in L.LOADING.variants for t in texts)

    def dungeon(self, label: L.Label) -> str:
        """Crystal Mines / Pet Kingdom: challenge the shown (highest) difficulty; after a defeat,
        sweep the previous stage. A defeat does not spend the ticket. At 0 tickets, watch the free
        ad for another one while it is offered."""
        self._open_mode(label)
        lost = False
        for _ in range(config.MAX_MODE_ACTIONS):
            popup = self._wait_for(lambda img, texts: self._claim_or(texts, parse_dungeon_popup), "dungeon popup")
            if popup.tickets < 1:
                if not (popup.ad and self.ads):
                    log.info("%s: no tickets left", label.variants[0])
                    return DONE
                log.info("%s: watching an ad for a ticket", label.variants[0])
                self.device.tap(*popup.ad.center, settle=config.VIDEO_SETTLE)
            elif lost:
                if not popup.sweep:
                    self._fail("Sweep button not found")
                log.info("%s: sweeping the previous stage (%d tickets)", label.variants[0], popup.tickets)
                self._tap(popup.sweep)
            else:
                if not popup.challenge:
                    self._fail("Challenge button not found")
                log.info("%s: challenging difficulty %s", label.variants[0], popup.difficulty)
                self._press(popup.challenge)
                lost = not self._fight().victory
        self._fail("Dungeon did not run out of tickets")

    def dojo(self) -> str:
        """Dojo Battle: fight the training dummy (most damage wins rank) while there are tickets; skills by
        rarity, like the raid. Also claims the free progress chest ("Intenta el Dojo N veces")
        whenever its label is on screen, including while tickets remain (no red-dot required)."""
        if not self._open_mode(L.DOJO):
            log.info("Dojo: closed for now")
            return SKIPPED
        for _ in range(config.MAX_MODE_ACTIONS):
            screen = self._wait_for(self._dojo_screen, "dojo screen")
            if screen.chest:
                log.info("Dojo: claiming the progress chest")
                self._tap(screen.chest)
                time.sleep(config.UI_SETTLE)
            elif screen.tickets < 1 or not screen.challenge:
                log.info("Dojo: no tickets left")
                return DONE
            else:
                log.info("Dojo: challenge (%d tickets)", screen.tickets)
                self._press(screen.challenge)
                self._fight()
        self._fail("Dojo did not run out of tickets")

    def _dojo_screen(self, img, texts):
        if dojo_unavailable(img, texts, self.ocr):
            return DojoScreen(None, 0, None)
        if is_modes_list(texts):
            # A pause may leave the card unopened; retry against the current frame.
            entry = mode_entry(texts, L.DOJO)
            if entry:
                self._tap(entry)
            return None
        return self._claim_or(texts, lambda t: parse_dojo(img, t, self.ocr))

    def dive(self) -> str:
        """Spend only verified Dive tickets, one attempt at a time; never refill or watch ads."""
        if not self._open_mode(L.DIVE):
            return SKIPPED
        self._dive_recovery_blocked = False
        previous = None
        for _ in range(3):  # daily capacity is exactly two tickets
            img, texts = self._dive_main_frame(returning=previous is not None)
            if is_modes_list(texts):
                return self._dive_exit(img, texts)
            screen = self._dive_screen(img, texts)
            for _ in range(3):
                if screen is None or screen.reason != DIVE_UNVERIFIED_COST:
                    break
                log.info("Dungeon Dive: re-reading the Challenge cost before exiting")
                time.sleep(config.POLL_INTERVAL)
                img, texts = self._capture()
                screen = self._dive_screen(img, texts)
            if screen is None or screen.tickets is None or screen.reason:
                return self._dive_exit(img, texts, screen.reason if screen else "unrecognized Dive main screen")
            if previous is not None and screen.tickets != previous - 1:
                return self._dive_exit(img, texts, "ticket count did not decrease by exactly one")
            if screen.tickets == 0:
                return self._dive_exit(img, texts)
            previous = screen.tickets
            self._tap(screen.challenge)  # one tap; never generic _press retries over a prompt
            if not self._dive_start():
                return DONE
            log.info("Dungeon Dive finished: %s", self.play_level().value)
        return DONE

    def _dive_main_frame(self, *, returning=False):
        deadline = time.monotonic() + SCREEN_TIMEOUT
        dismissed = False
        while True:
            img, texts = self._capture()
            state = classify_level_screen(img, texts) if img is not None else None
            if (state and state.kind in (LevelScreen.VICTORY, LevelScreen.DEFEAT)
                    and state.tap and not dismissed):
                self.device.tap(*state.tap)
                dismissed = True
                continue
            settling = (returning and is_dive_menu(texts) and not spending_prompt(texts)
                        and not find(texts, L.OK, exact=True)
                        and not any(t.norm in ("cancel", "cancelar") for t in texts)
                        and parse_dive(texts, img) is None)
            if (is_loading(texts) or settling) and time.monotonic() < deadline:
                time.sleep(min(config.POLL_INTERVAL, max(0, deadline - time.monotonic())))
                continue
            return img, texts

    def _dive_exit(self, img, texts, reason="", *, read_only=False) -> str:
        if reason:
            log.warning("Dungeon Dive: safe exit: %s", reason)
            self._save_guard("dive_guard", img, texts, reason)
        self._recover_dive(img, texts, read_only=read_only)
        return DONE

    def _save_guard(self, name, img, texts, reason):
        directory = self._debug_dir()
        stem = directory / f"{name}_{time.strftime('%Y%m%d_%H%M%S')}"
        try:
            directory.mkdir(parents=True, exist_ok=True)
            stem.with_suffix(".txt").write_text(reason + "\n" + "\n".join(t.text for t in texts), encoding="utf-8")
            if img is not None and not cv2.imwrite(str(stem.with_suffix(".png")), img):
                log.warning("Could not save screenshot at %s", stem.with_suffix(".png"))
        except (OSError, cv2.error) as e:
            log.warning("Could not save diagnostics at %s: %s", stem, e)
        return stem

    def _recover_dive(self, img, texts, *, read_only=False) -> bool:
        """Use one evidenced menu arrow, then verify fresh frames. Never Android Back.

        Unknown prompts and failed dismissals are bounded read-only failures. Latch
        them so the routine's subsequent generic recovery cannot reinterpret the
        same enemy preview as a fight or retry the failed input.
        """
        self._dive_recovery_blocked = True
        tapped = False
        for attempt in range(4):
            foreground = getattr(self.device, "foreground_package", None)
            if foreground:
                try:
                    package = foreground()
                except Exception:
                    log.warning("Dungeon Dive: foreground unavailable; stopping recovery")
                    return False
                if package and package != config.PACKAGE:
                    log.warning("Dungeon Dive: another app in front (%s); stopping recovery", package)
                    return False
            if is_modes_list(texts):
                log.info("Dungeon Dive: recovery verified the modes list")
                self._dive_recovery_blocked = False
                self._push(img, texts)
                return True
            if not (read_only or tapped) and parse_dive(texts, img) is not None:
                back = back_arrow(img) if img is not None else None
                if back:
                    self.device.tap(*back)
                    tapped = True
            if attempt < 3:
                time.sleep(config.POLL_INTERVAL)
                img, texts = self._capture()
        log.warning("Dungeon Dive: modes list not verified; stopping recovery")
        return False

    def _dive_start(self) -> bool:
        deadline = time.monotonic() + SCREEN_TIMEOUT
        confirmed = False
        saw_intro = False
        modifiers_sent = False
        while True:
            img, texts = self._capture()
            if img is None or getattr(img, "shape", None) != (2560, 1440, 3):
                self._dive_exit(img, texts, "unreadable screenshot after Challenge", read_only=True)
                return False
            if dive_spending_prompt(texts):
                self._dive_exit(img, texts, "spending/refill/ad prompt after Challenge", read_only=True)
                return False
            # A ticket-only confirmation is allowed once, before the automatic intro.
            confirm = dive_confirmation(texts)
            prompt = find(texts, L.OK, exact=True) or any(t.norm in ("cancel", "cancelar") for t in texts)
            if (confirm or prompt) and (confirm is None or confirmed or saw_intro or modifiers_sent):
                self._dive_exit(img, texts, "unexpected confirmation after Challenge", read_only=True)
                return False
            # The last captured frame can confirm entry. The deadline still gates input.
            expired = time.monotonic() >= deadline
            if confirm is not None:
                if not expired:
                    self._tap(confirm)
                    confirmed = True
            elif is_dive_intro(texts):
                if not saw_intro:
                    log.info("Dungeon Dive: automatic intro observed; waiting for board or skills")
                    saw_intro = True
            elif any(line in t.norm for t in texts for line in L.DIVE_INTRO_LINES):
                # The intro advances automatically. Uncertain artwork/overlay OCR
                # authorizes no input, but also must not abort before it clears.
                # Keep the original entry deadline and block late confirmations.
                if not saw_intro:
                    log.info("Dungeon Dive: intro text with uncertain surrounding OCR; waiting without input")
                saw_intro = True
            elif is_loading(texts) or parse_dive(texts, img) is not None:
                pass  # transient/stale main frame: no repeated Challenge tap
            elif modifier := dive_modifiers_continue(texts):
                if not expired and not modifiers_sent:
                    self._tap(modifier)
                    modifiers_sent = True
                    log.info("Dungeon Dive: Level Modifiers Continue dispatched; waiting for board or skills")
            else:
                state = classify_level_screen(img, texts)
                if (state.kind in (LevelScreen.BOARD_READY, LevelScreen.AUTO_PLAY)
                      or state.kind is LevelScreen.SKILL_PICK and state.tap is not None):
                    log.info("Dungeon Dive: observed %s; handing off to Player", state.kind.value)
                    return True  # Player reads a fresh screenshot and keeps its build/reroll behavior
                # The intro banner can fade out before the modifiers panel is drawn.
                if not expired and not (saw_intro and not modifiers_sent and state.kind is LevelScreen.UNKNOWN):
                    self._dive_exit(img, texts, "unexpected screen after Challenge", read_only=True)
                    return False
            if expired:
                if modifiers_sent:
                    reason = "timed out waiting for board or skills after Level Modifiers Continue"
                elif saw_intro:
                    reason = "timed out waiting for board or skills after Dive intro"
                else:
                    reason = "Dive did not start after one Challenge tap"
                self._dive_exit(img, texts, reason, read_only=saw_intro or modifiers_sent)
                return False
            time.sleep(min(config.POLL_INTERVAL, max(0, deadline - time.monotonic())))

    def _dive_screen(self, img, texts: list[Text]):
        return parse_dive(texts, img, self.ocr)

    def daily(self, *, collect: bool = True, spin: bool = True) -> str:
        """Lobby ≡ menu → Daily Rewards → the web store.

        Wait until the page is up, claim the daily reward, scroll down and take the free spin,
        then Back to the game. VIP runs after this. The popup is closed (its ✕) before this
        returns, including when the browser never opens.
        """
        if not (collect or spin) or not self._open_menu(L.MENU_DAILY):
            return SKIPPED
        try:
            texts = self._wait_for(lambda img, texts: find(texts, L.DAILY_TITLE) and texts, "daily rewards popup")
            claim = daily_claim(texts)
            if claim is None:
                log.info("Daily rewards: claim unavailable; closing the popup")
                return DONE
            self._tap(claim)
            try:
                self._claim_web_daily(collect=collect, spin=spin)
            except NavigationError:
                log.info("Daily rewards: web claim not finished; returning to the game")
            finally:
                self._back_to_game()
        finally:
            self._close_named_popup(L.DAILY_TITLE)
        return DONE

    def _until(self, pred: Callable[[list[Text]], object], timeout: float):
        """Poll until pred(texts) is truthy, or the deadline. One read, then waits. Never a bare sleep."""
        deadline = time.monotonic() + timeout
        while True:
            _, texts = self._capture()
            found = pred(texts)
            if found:
                return found
            if time.monotonic() >= deadline:
                return None
            time.sleep(config.POLL_INTERVAL)

    def _dismiss_web_popup(self, title: Callable[[list[Text]], object], what: str) -> None:
        """Tap "Back to the shop" while `title` is on screen, then wait until the popup is gone."""
        back = self._until(lambda t: web_back_to_shop(t) if title(t) else None, config.WEB_POPUP_TIMEOUT)
        if back is None:
            log.info("Daily rewards: %s popup had no Back to the shop", what)
            return
        log.info("Daily rewards: %s, back to the shop", what)
        self._tap(back)
        self._until(lambda t: True if title(t) is None else None, config.WEB_POPUP_TIMEOUT)

    def _claim_web_daily(self, *, collect: bool = True, spin: bool = True) -> None:
        """Claim Now opens the shop, Collect takes the day, then the free wheel is spun.

        "Claim Now" only navigates. The shop opens on the Daily Rewards cards, so Collect is
        looked up before any scroll. A scroll, if one is still needed, is a short step, and an
        overshoot (the heading leaves the screen) scrolls back up. The wheel is further down;
        its FREE SPIN is found by text after the page stops moving, not by a fixed coordinate.
        Already collected, or no free spin, is skipped. This always returns; the caller leaves
        the browser either way.
        """
        log.info("Daily rewards: waiting for the browser")
        ready = self._wait_for(lambda img, texts: web_page_ready(texts), "daily reward web page",
                               timeout=config.WEB_PAGE_TIMEOUT)
        self._push(None, ready)
        self._open_shop_from_claim_now()
        if collect:
            self._collect_day()
        if spin:
            self._spin_free_wheel()

    def _open_shop_from_claim_now(self) -> None:
        """Tap Claim Now when the landing page is up. A shop that is already showing is kept."""
        deadline = time.monotonic() + config.WEB_PAGE_TIMEOUT
        while True:
            img, texts = self._capture()
            button = web_claim_now(texts)
            if button:
                log.info("Daily rewards: Claim Now")
                self._tap(button)
                if self._until(lambda t: True if web_claim_now(t) is None else None,
                               config.WEB_PAGE_TIMEOUT) is None:
                    log.info("Daily rewards: Claim Now stayed on screen")
                    shot, _ = self._capture()
                    self._debug_shot(shot, "daily_claim_now")
                return
            if self._shop_visible(texts):
                log.info("Daily rewards: shop already open (no Claim Now)")
                self._push(img, texts)
                return
            if time.monotonic() >= deadline:
                log.info("Daily rewards: Claim Now did not appear")
                self._debug_shot(img, "daily_claim_now")
                return
            time.sleep(config.POLL_INTERVAL)

    @staticmethod
    def _shop_visible(texts: list[Text]) -> bool:
        """The shop, not the Claim Now landing page and not the in-game popup."""
        if not find(texts, L.WEB_STORE):
            return False
        return bool(web_daily_claim(texts) or web_free_spin(texts) or web_collected(texts)
                    or web_you_won(texts) or find(texts, L.DAILY_WHEEL)
                    or find(texts, L.DAILY_TITLE))

    def _collect_day(self) -> None:
        log.info("Daily rewards: looking for Collect")
        button = self._find_collect()
        if button is None:
            log.info("Daily rewards: no Collect button; already collected or not offered")
            return
        log.info("Daily rewards: collecting the daily reward")
        self._tap(button)
        outcome = self._until(
            lambda t: "popup" if web_collected(t) else ("gone" if web_daily_claim(t) is None else None),
            config.WEB_POPUP_TIMEOUT)
        if outcome == "popup":
            self._dismiss_web_popup(web_collected, "collected")
        elif outcome == "gone":
            log.info("Daily rewards: collect button left the page")
        else:
            log.info("Daily rewards: collect was not confirmed")
            shot, _ = self._capture()
            self._debug_shot(shot, "daily_collect")

    def _spin_free_wheel(self) -> None:
        log.info("Daily rewards: looking for the free spin")
        button = self._scroll_for(web_free_spin, "FREE SPIN")
        if button is None:
            log.info("Daily rewards: no free spin")
            return
        log.info("Daily rewards: free spin")
        self._tap(button)
        wheel = self._until(web_wheel_spin, config.WHEEL_SPIN_TIMEOUT)
        if wheel is None:
            log.info("Daily rewards: wheel did not open")
            shot, _ = self._capture()
            self._debug_shot(shot, "daily_wheel")
            return
        log.info("Daily rewards: spinning the wheel")
        self._tap(wheel)
        if self._until(web_you_won, config.WHEEL_SPIN_TIMEOUT) is None:
            log.info("Daily rewards: spin finished without a prize popup")
            shot, _ = self._capture()
            self._debug_shot(shot, "daily_wheel")
            return
        self._dismiss_web_popup(web_you_won, "you won")

    def _page_signature(self, texts: list[Text]) -> tuple:
        return tuple((t.norm, t.center[0] // 40, t.center[1] // 40) for t in texts)

    def _daily_heading(self, texts: list[Text]) -> Text | None:
        return find(texts, L.DAILY_TITLE)

    def _find_collect(self):
        """Collect, without scrolling past the Daily Rewards section.

        The page after Claim Now already sits on that section. Wait until the text is there
        or the page stops moving. Only then take small steps down, and step back up if the
        heading scrolls off.
        """
        previous = None
        deadline = time.monotonic() + config.WEB_COLLECT_PATIENCE
        while True:
            _, texts = self._capture()
            hit = web_daily_claim(texts)
            if hit:
                return hit
            signature = self._page_signature(texts)
            if previous is not None and signature == previous:
                break
            previous = signature
            if time.monotonic() >= deadline:
                break
            time.sleep(config.POLL_INTERVAL)
        saw_heading = False
        previous = None
        ups = 0
        for _step in range(config.WEB_COLLECT_SCROLLS):
            _, texts = self._capture()
            hit = web_daily_claim(texts)
            if hit:
                return hit
            heading = self._daily_heading(texts)
            signature = self._page_signature(texts)
            if heading:
                saw_heading = True
            elif saw_heading and ups < 3:
                log.info("Daily rewards: scrolled past Daily Rewards; scrolling up")
                self.device.swipe(*config.WEB_SCROLL_UP_SMALL, duration=config.SCROLL_DURATION)
                ups += 1
                previous = None
                saw_heading = False
                continue
            if previous is not None and signature == previous:
                log.info("Daily rewards: page settled while looking for Collect")
                return None
            previous = signature
            log.info("Daily rewards: scrolling for Collect")
            self.device.swipe(*config.WEB_SCROLL_DOWN_SMALL, duration=config.SCROLL_DURATION)
        log.info("Daily rewards: Collect not on the page")
        return None

    def _scroll_for(self, pred: Callable[[list[Text]], object], what: str):
        """Swipe down the shop until `pred` matches, or the page stops changing.

        The Daily Rewards cards and the wheel sit at different heights, so a fixed coordinate
        misses them. Two identical reads in a row means the page has bottomed out.
        """
        previous = None
        for i in range(config.WEB_SCROLLS + 1):
            _, texts = self._capture()
            hit = pred(texts)
            if hit:
                return hit
            signature = tuple((t.norm, t.center[0] // 40, t.center[1] // 40) for t in texts)
            if previous is not None and signature == previous:
                log.info("Daily rewards: page settled while looking for %s", what)
                return None
            previous = signature
            if i == config.WEB_SCROLLS:
                break
            log.info("Daily rewards: scrolling for %s", what)
            self.device.swipe(*config.WEB_SCROLL_DOWN, duration=config.SCROLL_DURATION)
        log.info("Daily rewards: %s not on the page", what)
        return None

    def _debug_shot(self, img, name: str) -> None:
        if img is None:
            return
        directory = self._debug_dir()
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{name}_{time.strftime('%Y%m%d_%H%M%S')}.png"
        cv2.imwrite(str(path), img)
        log.info("Daily rewards: saved %s", path)

    @staticmethod
    def _debug_dir() -> Path:
        return DEBUG_DIR if DEBUG_DIR is not None else settings.debug_dir(Path("debug"))

    def mail(self) -> str:
        """Lobby ≡ menu → "Correo" → "Reclamar todo" (never "Eliminar todo"); claim popups; ✕."""
        if not self._open_menu(L.MENU_MAIL):
            return SKIPPED
        self._tap(self._wait_for(lambda img, texts: mail_claim_all(texts), "mail popup"))
        log.info("Mail: claim all")
        time.sleep(config.UI_SETTLE)
        # Reward popups ("Tap anywhere to claim") until the mail shows again; go_to_lobby closes it (✕).
        self._wait_for(lambda img, texts: self._claim_or(texts, mail_claim_all), "mail popup")
        return DONE

    def raid(self) -> str:
        """Guild raid boss: challenge until no attempts are left. Skipped when not in a guild."""
        texts = self._lobby_texts()
        if not in_guild(texts):
            log.info("Not in a guild, skipping the raid")
            return SKIPPED
        self.device.tap(*config.GUILD_BUTTON)
        self._tap(self._wait_for(lambda img, texts: find(texts, L.RAID_BOSS), "guild map"))
        for _ in range(config.MAX_MODE_ACTIONS):
            screen = self._wait_for(lambda img, texts: parse_raid(texts), "raid screen")
            if screen.attempts < 1:
                log.info("Raid: no attempts left")
                return DONE
            log.info("Raid: %d attempts left", screen.attempts)
            log.info("Raid: Challenge dispatched at %s", screen.challenge.center)
            self._press(screen.challenge, first_read=self._raid_challenge_frame)
            self._fight()
        self._fail("Raid did not run out of attempts")

    def _raid_challenge_frame(self, img, texts):
        if screen := parse_raid(texts):
            observed = f"Raid menu, {screen.attempts} attempts"
        elif parse_fight_result(texts):
            observed = "fight result"
        elif fight_in_progress(texts):
            observed = "fight in progress"
        else:
            observed = "loading" if is_loading(texts) else "unrecognized screen"
        log.info("Raid: first frame after Challenge: %s", observed)
        self._save_guard("raid_after_challenge", img, texts, observed)

    def patrol(self) -> str:
        """Patrulla (lobby): claim the reward once the counter reaches PATROL_CLAIM_AFTER (2 h; it stops
        at 8 h), then every quick patrol with uses left: the free video, then energy (only with enough
        energy). Never gems, never the VIP card offer below."""
        texts = self._lobby_texts()
        button = find(texts, L.PATROL)
        if not button:
            self._fail("Patrol button not found in the lobby")
        self._tap(button)
        popup = self._wait_for(self._patrol_menu, "patrol popup")
        # Seconds until the reward is worth claiming (None: unknown). Quick patrols are used up below.
        self.patrol_wait = None if popup.elapsed is None else max(0, config.PATROL_CLAIM_AFTER - popup.elapsed)
        if popup.elapsed is not None and popup.elapsed >= config.PATROL_CLAIM_AFTER:
            log.info("Patrol: claiming the reward (%d:%02d)", popup.elapsed // 3600, popup.elapsed % 3600 // 60)
            self._tap(popup.claim)
            self.patrol_wait = config.PATROL_CLAIM_AFTER  # the counter starts again from 0
            time.sleep(config.UI_SETTLE)
            popup = self._wait_for(self._patrol_menu, "patrol popup")
        else:
            log.info("Patrol: not claiming yet (counter %s)",
                     "unreadable" if popup.elapsed is None else f"{popup.elapsed // 3600}:{popup.elapsed % 3600 // 60:02d}")
        self._tap(popup.quick)
        for _ in range(config.MAX_MODE_ACTIONS):
            quick, energy = self._wait_for(lambda img, texts: self._claim_or(
                texts, lambda t: (q := parse_quick_patrol(img, t)) and (q, parse_energy(t) or 0)), "quick patrol popup")
            if quick.video and self.ads:
                log.info("Patrol: quick patrol with a free video")
                self._tap(quick.video)
                time.sleep(config.VIDEO_SETTLE)
            elif quick.energy and energy >= quick.energy_cost:
                log.info("Patrol: quick patrol for %d energy (%d)", quick.energy_cost, energy)
                self._tap(quick.energy)
                time.sleep(config.UI_SETTLE)
            else:
                log.info("Patrol: no free quick patrol left")
                return DONE
        self._fail("Quick patrol did not run out")

    def donate(self) -> str:
        """Guild hall donation, only the free one(s). Stays on the guild map when the raid just ended."""
        if not self._open_guild():
            log.info("Not in a guild, skipping the donation")
            return SKIPPED
        self._tap(self._wait_for(lambda img, texts: guild_hall(texts), "guild hall"))
        self._tap(self._wait_for(lambda img, texts: guild_hall_donate(texts), "guild hall"))
        self._wait_for(lambda img, texts: find(texts, L.DONATION_TITLE), "donation popup")
        for _ in range(config.DONATE_FREE_MAX):
            # Reward popups ("Tap anywhere to claim") until the donation popup shows again.
            texts = self._wait_for(lambda img, texts: self._claim_or(
                texts, lambda t: find(t, L.DONATION_TITLE) and t), "donation popup")
            free = free_donation(texts)
            if not free:
                log.info("Guild donation: no free donation left")
                return DONE
            log.info("Guild donation: free donation")
            self._tap(free)
            # After the free donation the same button shows a gem price: decide again only on a frame
            # where the free button is gone (reward popup), never on a stale one that still says "Gratis".
            self._wait_change(lambda t: free_donation(t) is None)
        return DONE

    def vault(self) -> str:
        """Handle the weekly silver safe, when present, before the free personal claim."""
        if not self._open_guild():
            log.info("Guild vault: not in a guild")
            return SKIPPED
        building = guild_vault(self._capture()[1])
        if building is None:
            building = self._wait_for(lambda img, texts: guild_vault(texts), "guild vault")
        log.info("Guild vault: opening")
        self._tap(building)
        deadline = time.monotonic() + SCREEN_TIMEOUT
        opened = False
        weekly_reward = None
        while True:
            img, texts = self._capture()
            claimed = weekly_reward is not None
            if time.monotonic() >= deadline:
                expected = ("weekly reward after opening the silver safe" if opened and not claimed
                            else "personal vault after weekly reward" if claimed else "Guild Vault screen")
                self._vault_blocked(img, texts, f"timed out waiting for {expected}")
            if (not opened or claimed) and guild_screen(texts) and not is_guild_map(texts):
                break
            if not is_guild_map(texts) and spending_prompt(texts):
                self._vault_blocked(img, texts, "unexpected spending prompt")
            if not opened:
                point = weekly_silver_vault(img, texts)
                if point is not None:
                    opened = True
                    log.info("Guild vault: opening the weekly silver safe")
                    self.device.tap(*point)
            elif not claimed:
                reward = vault_reward_claim(texts)
                if reward is not None:
                    weekly_reward = tuple(t.norm for t in texts)
                    log.info("Guild vault: claiming the weekly silver reward")
                    self._tap(reward)
            time.sleep(min(config.POLL_INTERVAL, max(0, deadline - time.monotonic())))
        claim = personal_vault_claim(texts)
        if not claim:
            log.info("Guild vault: no free daily personal claim")
        else:
            log.info("Guild vault: daily personal claim")
            self._tap(claim)
        self._leave_guild(verify=True, after_claim=claim is not None, weekly_reward=weekly_reward)
        return DONE

    def _vault_blocked(self, img, texts, reason) -> None:
        path = self._save_guard("vault_guard", img, texts, reason)
        raise VaultRecoveryBlocked(f"Guild Vault: {reason} (diagnostics: {path})")

    def _leave_guild(self, *, verify=False, after_claim=False, weekly_reward=None) -> None:
        """Close the vault (or the hall) and leave the guild map by the bottom-left arrow.

        One back from the vault returns to the map. The next back leaves the map for the
        main screen. The arrow is the same bottom-left button as the star list's.
        """
        backed_out = set()
        dismissed = False
        cinematic_dismissed = False
        login_dismissed = False
        for _ in range(MAX_BACK_STEPS):
            img, texts = self._capture()
            if parse_lobby(texts) and not any(t.norm == "daily login" for t in texts):
                return
            if verify and True in backed_out and not login_dismissed:
                close = daily_login_close(img, texts)
                if close is not None:
                    login_dismissed = True
                    log.info("Closing Daily Login popup after leaving the guild")
                    self.device.tap(*close)
                    time.sleep(config.UI_SETTLE)
                    continue  # A dispatched close is not verified lobby recovery.
            if verify and after_claim and personal_vault_claim(texts) is not None:
                time.sleep(config.POLL_INTERVAL)
                continue
            if (verify and after_claim and not dismissed and tuple(t.norm for t in texts) != weekly_reward
                    and (reward := vault_reward_claim(texts)) is not None):
                dismissed = True
                self._tap(reward)
                continue
            if weekly_reward is None and not cinematic_dismissed and vault_cinematic(img, texts):
                cinematic_dismissed = True
                self.device.tap(config.SCREEN_SIZE[0] // 2, config.SCREEN_SIZE[1] // 2)
                time.sleep(config.UI_SETTLE)
                continue
            if guild_screen(texts):
                on_map = is_guild_map(texts)
                if not verify or on_map not in backed_out:
                    backed_out.add(on_map)
                    back = back_arrow(img) if img is not None else None
                    log.info("Leaving the guild")
                    self.device.tap(*(back or config.LIST_BACK))
            elif not verify:
                return
            time.sleep(config.UI_SETTLE)
        if verify:
            self._vault_blocked(img, texts, "guild exit could not be verified")

    def vip(self) -> str:
        """VIP cards: "Reclamar todo" (daily rewards). A grey button (already claimed) ignores the tap."""
        texts = self._lobby_texts()
        icon = vip_cards_icon(texts)
        if not icon:
            log.info("No VIP cards icon in the lobby, skipping")
            return SKIPPED
        self._tap(icon)
        self._tap(self._wait_for(lambda img, texts: vip_claim_all(texts), "VIP cards screen"))
        log.info("VIP cards: claim all")
        time.sleep(config.UI_SETTLE)
        # Reward popups ("Tap anywhere to claim") until the VIP screen shows again.
        self._wait_for(lambda img, texts: self._claim_or(texts, vip_claim_all), "VIP cards screen")
        return DONE

    # --- steps ---------------------------------------------------------------------------

    def _open_mode(self, label: L.Label) -> bool:
        """Tap the mode's card in the modes list. False (no tap) if the card says it opens later."""
        _, texts = self._capture()
        if not is_modes_list(texts):
            self.nav.go_to_lobby()
            self.device.tap(*config.MODES_BUTTON)
            texts = self._wait_for(lambda img, texts: is_modes_list(texts) and texts, "modes list")
        # A newly verified modes list ends any failed Dive recovery context.
        self._dive_recovery_blocked = False
        scrolled = False
        for _ in range(config.MODES_MAX_SCROLLS):  # the list keeps its scroll: back to the top (Arena)
            if find(texts, L.ARENA, exact=True):
                break
            log.info("Modes list scrolled down, scrolling to the top")
            self.device.swipe(*config.MODES_SCROLL_UP, duration=config.SCROLL_DURATION)
            _, texts = self._capture()
            scrolled = True
        entry = mode_entry(texts, label)
        while scrolled and entry:  # inertia: only tap a card seen twice in the same place
            _, texts = self._capture()
            again = mode_entry(texts, label)
            scrolled = not (again and abs(again.center[1] - entry.center[1]) < 20)
            entry = again
        if not entry:
            self._fail(f"{label.variants[0]} not found in the modes list")
        if mode_closed(texts, entry):
            return False
        self._tap(entry)
        return True

    def _open_menu(self, label: L.Label) -> bool:
        """Open the lobby's ≡ menu and tap an entry. False (logged) if the menu or the entry isn't there."""
        self._lobby_texts()
        self.device.tap(*config.MENU_BUTTON)
        deadline = time.monotonic() + SCREEN_TIMEOUT
        while time.monotonic() < deadline:
            _, texts = self._capture()
            if menu_entry(texts, L.MENU_MAIL):  # the menu is open
                entry = menu_entry(texts, label)
                if entry:
                    self._tap(entry)
                    return True
                break
            time.sleep(config.POLL_INTERVAL)
        log.info("No %s in the lobby menu, skipping", label.variants[0])
        return False

    def _back_to_game(self) -> None:
        """Leave the in-app browser and confirm the game is back.

        The browser's own close (top-left ✕) is tried first, then Android Back. The game is
        back when the shop address is gone and the lobby (or the game package) is showing.
        Launching the game is the last step. MuMu is not closed.
        """
        tried_close = False
        for _ in range(config.BROWSER_BACK_MAX):
            img, texts = self._capture()
            if self._game_screen(texts):
                log.info("Daily rewards: back in the game")
                return
            close = None if tried_close else self._browser_close(img)
            if close:
                log.info("Daily rewards: closing the browser")
                self.device.tap(*close)
                tried_close = True
                continue
            log.info("Daily rewards: Android back")
            self.device.back()
        img, texts = self._capture()
        if self._game_screen(texts):
            log.info("Daily rewards: back in the game")
            return
        self._debug_shot(img, "daily_browser")
        launch = getattr(self.device, "launch", None)
        if launch:
            log.info("Daily rewards: bringing the game forward")
            launch(config.PACKAGE)
        log.info("Daily rewards: left the browser")

    def _game_screen(self, texts: list[Text]) -> bool:
        if find(texts, L.WEB_STORE):
            return False
        if parse_lobby(texts) or find(texts, L.LOBBY_TAB, exact=True) or find(texts, L.START_NORMAL, exact=True):
            return True
        try:
            package = self.device.foreground_package()
        except Exception:
            package = ""
        return package == config.PACKAGE

    def _browser_close(self, img) -> tuple[int, int] | None:
        """The in-app browser's ✕, in the top bar. A game popup's ✕ is lower and is not this."""
        if img is None:
            return None
        close = close_button(img) or close_button_any_size(img)
        if close and close[1] < 320:
            return close
        return None

    def _back_to_modes(self) -> bool:
        """Back out of a mode (popups, ✕, ← arrows) to the modes list. False if it was not reached.

        A tower fight has no ← (Skip and x4 only). Leaving in the middle of Round 1 used to
        burn the attempts on a screen that cannot be closed and report that the modes list
        was unreachable. The fight is waited out and its result dismissed first; then the
        tower screen's ← can be tapped.
        """
        if self._dive_recovery_blocked:
            return False
        idle = 0
        for _ in range(MAX_BACK_STEPS * 4):
            img, texts = self._capture()
            if is_modes_list(texts):
                self.nav.tower_pouch_sent = False
                return True
            if self._tower_chest_pending and is_tower_pouch(texts):
                self._tower_or_chest(texts)
                time.sleep(config.UI_SETTLE)
                continue
            # Dive's enemy preview is a menu even when generic fight OCR matches.
            if parse_dive(texts, img) is not None:
                return self._recover_dive(img, texts)
            if fight_in_progress(texts) or parse_fight_result(texts):
                log.info("Finishing the fight before leaving the mode")
                self._push(img, texts)  # _fight decides on this frame, not the one after it
                self._fight(next_floor=False)
                idle = 0
                continue
            close_text, close_x, back = popup_close(texts), close_button(img), back_arrow(img)
            if close_text:
                self._tap(close_text)
            elif close_x:
                self.device.tap(*close_x)
            elif back:
                self.device.tap(*back)
            else:  # loading or an animation: wait, never guess
                idle += 1
                if idle >= MAX_BACK_STEPS:
                    break
                time.sleep(config.UI_SETTLE)
        log.info("Could not get back to the modes list")
        return False

    def _patrol_menu(self, img, texts: list[Text]):
        """The patrol menu. A Quick Patrol sheet on top is closed by its bright ✕ first, so the
        green Reclamar of the timed reward can be read (the sheet used to be the only thing checked)."""
        if quick_patrol_open(texts):
            close = quick_patrol_close(img, texts)
            if close:
                log.info("Closing Quick Patrol")
                self.device.tap(*close)
            return None
        return self._claim_or(texts, parse_patrol)

    def _close_named_popup(self, title: L.Label) -> None:
        """Tap the ✕ while this popup's title is still on screen. A few tries, then give up."""
        for _ in range(6):
            img, texts = self._capture()
            if find(texts, title) is None:
                return
            close = close_button(img) or close_button_any_size(img)
            if close:
                log.info("Closing %s", title.variants[0] if title.variants else "popup")
                self.device.tap(*close)
                time.sleep(config.UI_SETTLE)
            else:
                time.sleep(config.POLL_INTERVAL)

    def _fight(self, next_floor: bool = False, *, after_next: bool = False) -> FightResult | TowerScreen:
        """Wait out a mode/raid fight, picking skills (Dojo, raid) by the build when asked.

        Skip is off unless the run asked for it. Even then only the green Skip is tapped, once,
        and the fight is then allowed to finish: the grey button opens a paid offer, and tapping
        Skip on every frame races the result. With `next_floor`, a tower win taps Next when it
        is on screen (floors 1-9) and Okay otherwise (floor 10). A Loading screen is a
        transition, not a loss: the fight keeps waiting through it and reads the result again.
        An offer that does not have enough preferred skills to fill the pick is rerolled, the same
        ranking a level uses, while the button still shows free uses ("(1)"). A gem price is never tapped.
        """
        deadline = time.monotonic() + config.MODE_FIGHT_TIMEOUT
        picker = ModeSkillPicker(self.build, self.catalog)
        skipped = False
        loading_since = None
        saw_fight = False  # a round, a skill step, or Loading came up before the result
        loading = self._tower_loading if next_floor else is_loading
        in_progress = tower_fight_in_progress if next_floor else fight_in_progress
        img = None
        while True:
            img, texts = self._capture()
            if next_floor:
                menu = parse_tower(texts)
                if menu is not None and (after_next or not menu.tickets):
                    if menu.tickets:
                        self._push(img, texts)
                    return menu
            if loading(texts):
                saw_fight = True
                if loading_since is None:
                    loading_since = time.monotonic()
                    log.info("Fight: waiting through Loading")
                if time.monotonic() - loading_since > config.FIGHT_LOADING_WAIT:
                    break
                time.sleep(config.POLL_INTERVAL)
                continue
            loading_since = None
            result = parse_fight_result(texts)
            if result:
                log.info("Fight finished: %s", "victory" if result.victory else "defeat")
                use_next = next_floor and result.victory and result.next_floor
                self._tap(result.next_floor if use_next else result.button)
                if use_next:
                    log.info("Tower: next floor")
                    transition = self._after_tower_next(self._tower_floor(texts))
                    if isinstance(transition, TowerScreen):
                        return transition
                    return FightResult(True, result.button, result.next_floor,
                                       saw_fight=saw_fight or transition)
                return FightResult(result.victory, result.button, saw_fight=saw_fight)
            if time.monotonic() >= deadline:
                break
            saw_fight = saw_fight or in_progress(texts)
            if self.skip_fights and not skipped:
                button = fight_skip(img, texts)
                if button:
                    log.info("Skipping the fight")
                    self._tap(button)
                    skipped = True
                    time.sleep(config.UI_SETTLE)  # one tap, then let the result show
                    continue
            choice = parse_skill_choice(texts)
            if not choice:
                time.sleep(config.POLL_INTERVAL)
                continue
            offer = picker.read(texts, choice)
            self.catalog = picker.catalog
            action = picker.action(offer)
            if action is None:
                self._fail("Skill cards not recognized", img)
            if action.kind == "pick":
                skill = action.skill
                log.info("Skill: %s (%s, %s, %s)", skill.name, skill.rarity,
                         skill.damage_type or "-", skill.role or "-")
                self.device.tap(*action.target)
            else:
                if action.kind == "reroll":
                    log.info("No wanted skill in %s: rerolling", [s.name for s in offer.skills])
                self._tap(action.target)
        self._fail("Fight did not finish", img)

    def _tower_or_chest(self, texts: list[Text]):
        """Tower screen, or (after clearing a whole tower) open the "Congrats" reward chest."""
        if find(texts, L.TOWER_CLEARED):
            if not self._tower_chest_pending:
                self._tower_chest_pending = True
                self.nav.tower_pouch_sent = False
                log.info("Tower cleared: opening the reward chest")
                self.device.tap(*config.TOWER_CHEST)
            return None
        if self._tower_chest_pending and (reward := tower_pouch_continue(texts)) is not None:
            if not self.nav.tower_pouch_sent:
                self.nav.tower_pouch_sent = True
                log.info("Tower: pouch contents Continue dispatched; waiting for the tower screen")
                self._tap(reward)
            return None
        screen = parse_tower(texts)
        if screen is not None:
            if self._tower_chest_pending:
                log.info("Tower: return after reward chest verified")
            self._tower_chest_pending = False
            self.nav.tower_pouch_sent = False
        return screen

    def _claim_or(self, texts: list[Text], parse: Callable):
        """Tap away reward popups ("Tap anywhere to claim") and popups that close by text (arena season
        promotion: "Felicidades por tu ascenso!"); otherwise parse the screen."""
        away = find(texts, L.TAP_TO_CLAIM) or popup_close(texts)
        if away:
            self._tap(away)
            return None
        return parse(texts)

    def _lobby_texts(self) -> list[Text]:
        """The lobby's texts. The game can open a screen by itself right after the lobby shows (new
        events, "Fondo del Álbum"): read again, and go back to the lobby if it is gone."""
        for _ in range(LOBBY_RETRIES):
            self.nav.go_to_lobby()
            _, texts = self._capture()
            if parse_lobby(texts):
                return texts
        return texts

    def _after_tower_next(self, previous_floor: tuple[str | None, int | None]) -> TowerScreen | bool:
        """Keep reading until a new Tower state is evidenced. Only combat/loading confirms a fight."""
        deadline = time.monotonic() + config.MODE_FIGHT_TIMEOUT
        while True:
            img, texts = self._capture()
            menu = parse_tower(texts)
            if menu is not None:
                if menu.tickets:
                    self._push(img, texts)
                return menu
            result = parse_fight_result(texts)
            started = result is None and (self._tower_loading(texts) or tower_fight_in_progress(texts))
            advanced = result and any(old is not None and new is not None and old != new
                                      for old, new in zip(previous_floor, self._tower_floor(texts)))
            if started or result and (not result.victory or advanced):
                self._push(img, texts)
                return started
            if time.monotonic() >= deadline:
                self._fail("Tower did not finish: stuck after Next", img)
            time.sleep(config.POLL_INTERVAL)

    def _wait_change(self, changed: Callable[[list[Text]], bool]) -> None:
        """Wait (up to CHANGE_TIMEOUT) until a tap's effect shows, so the next decision is not taken on a
        stale frame."""
        deadline = time.monotonic() + config.CHANGE_TIMEOUT
        while not changed(self._capture()[1]) and time.monotonic() < deadline:
            time.sleep(config.POLL_INTERVAL)

    def _wait_for(self, parse: Callable, what: str, timeout: float | None = None):
        timeout = SCREEN_TIMEOUT if timeout is None else timeout
        deadline = time.monotonic() + timeout
        loading_since = None
        img = None
        while True:
            img, texts = self._capture()
            if is_loading(texts):
                if loading_since is None:
                    loading_since = time.monotonic()
                    log.info("Waiting through Loading for the %s", what)
                if time.monotonic() - loading_since > config.FIGHT_LOADING_WAIT:
                    break
                deadline = max(deadline, time.monotonic() + timeout)
                time.sleep(config.POLL_INTERVAL)
                continue
            loading_since = None
            found = parse(img, texts)
            if found:
                return found
            if time.monotonic() >= deadline:
                break
            time.sleep(config.POLL_INTERVAL)
        self._fail(f"Expected the {what}", img)

    # --- helpers -------------------------------------------------------------------------

    def _capture(self) -> tuple:
        if self._pushed is not None:
            frame = self._pushed
            self._pushed = None
            return frame
        img = self.device.screenshot()
        texts = self.ocr.read(img)
        from roguebot.expedition import guard_normal
        guard_normal(img, texts)
        return img, texts

    def _push(self, img, texts: list[Text]) -> None:
        self._pushed = (img, texts)

    def _open_guild(self) -> bool:
        """True once the guild map can be read. Already there: the frame is kept for the caller.
        From the lobby: open it. Not in a guild: False."""
        img, texts = self._capture()
        if is_guild_map(texts):
            self._push(img, texts)
            return True
        if parse_lobby(texts):
            if not in_guild(texts):
                return False
            self.device.tap(*config.GUILD_BUTTON)
            return True
        self._push(img, texts)
        if self._back_to_guild():
            return True
        texts = self._lobby_texts()
        if not in_guild(texts):
            return False
        self.device.tap(*config.GUILD_BUTTON)
        return True

    def _back_to_guild(self) -> bool:
        """Back out of the raid or the guild hall onto the guild map. False if it was not reached."""
        for _ in range(MAX_BACK_STEPS):
            img, texts = self._capture()
            if is_guild_map(texts):
                self._push(img, texts)
                return True
            if parse_lobby(texts):
                return False
            close_text = popup_close(texts)
            close_x = close_button(img) if img is not None else None
            back = back_arrow(img) if img is not None else None
            if close_text:
                self._tap(close_text)
            elif close_x:
                self.device.tap(*close_x)
            elif back:
                self.device.tap(*back)
            elif find(texts, L.RAID_TITLE) or find(texts, L.DONATION_TITLE) or guild_hall_donate(texts):
                self.device.tap(*config.LIST_BACK)
            else:
                time.sleep(config.UI_SETTLE)
        return False

    def _tap(self, t: Text) -> None:
        self.device.tap(*t.center)

    def _press(self, button: Text, left: Callable[[list[Text]], bool] | None = None, *,
               first_read: Callable | None = None) -> None:
        """Tap a button that leaves the screen (a mode's Challenge). The game sometimes ignores a tap (a
        toast over the screen, still settling): while the button is still in place after
        PRESS_RETAP_AFTER s, tap it again (a tap that registered leaves the screen, so this never spends
        twice). `left(texts)` tells that it worked when the button stays visible under the next screen."""
        self._tap(button)
        for _ in range(PRESS_RETAPS):
            deadline = time.monotonic() + PRESS_RETAP_AFTER
            while True:
                img, texts = self._capture()
                if first_read is not None:
                    first_read(img, texts)
                    first_read = None
                if left(texts) if left else not _still_there(button, texts):
                    return
                if time.monotonic() > deadline:
                    break
                time.sleep(config.POLL_INTERVAL)
            if not _still_there(button, texts):
                return  # another screen (popup, loading): the caller's wait handles it
            log.info("The tap on %s did not register, tapping again", button.text)
            self._tap(button)

    def _fail(self, msg: str, img=None) -> None:
        self.nav._fail(msg, self.device.screenshot() if img is None else img)
