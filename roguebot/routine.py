"""Full routine: VIP cards, daily rewards, mail, pet battles, the daily modes (Arena, Dojo, Tower, Dungeon Dive,
Crystal Mines, Pet Kingdom), patrol and the guild raid/donation/voyages. Each part spends its tickets/attempts;
a part that gets stuck is reported as failed and the routine goes on with the next one."""

import logging
import time
from typing import Callable

from roguebot import config, labels as L
from roguebot.build import Build, BuildState, shop_order
from roguebot.device import Device
from roguebot.mode_screens import (FightResult, back_arrow, tower_cleared, daily_claim, free_docks, free_donation, guard_pay, parse_guards, parse_patrol, parse_send, parse_quick_patrol, patrol_button, guild_hall, guild_hall_donate, in_guild, is_modes_list, mail_claim_all, menu_entry, mode_closed, mode_entry, parse_arena, parse_arena_opponents,
                                   parse_dive, parse_dojo, parse_dungeon_popup, parse_fight_result, parse_own_power,
                                   parse_pet_battles, parse_pet_opponents, parse_plunder, parse_raid, pet_battles_icon, parse_skill_choice, parse_tower, parse_voyages, pick_opponent,
                                   pick_ship, ship_spots, vip_cards_icon, vip_claim_all, voyages_label)
from roguebot.navigation import NavigationError, Navigator, _still_there
from roguebot.play import PlayError
from roguebot.screens import close_button, open_lobby, parse_energy, parse_skill_cards, popup_close, rarity_name
from roguebot.skills import Catalog, Skill
from roguebot.vision import Ocr, Text, find

log = logging.getLogger(__name__)

PARTS = ("vip", "daily", "mail", "patrol", "petbattle", "arena", "dojo", "tower", "dive", "mines", "pets", "raid", "donate", "voyage")
MODE_PARTS = ("arena", "dojo", "tower", "dive", "mines", "pets")  # run from the modes list without going back to the lobby
MAX_BACK_STEPS = 8   # screens to back out of (popups, arena panel, mode screen) to reach the modes list
DONE, SKIPPED, FAILED = "done", "skipped", "failed"
LOBBY_RETRIES = 3     # lobby reads before using whatever shows (the game may open a screen by itself)
SCREEN_TIMEOUT = 20  # seconds to wait for an expected screen
PART_RESTARTS = 2    # emulator restarts a part may cause before the routine marks it failed and moves on
DEAD_LOBBY_PARTS = 2  # parts in a row whose first tap left the plain lobby on screen: it takes no input
PRESS_RETAP_AFTER = 4  # seconds with a pressed button still in place before tapping it again
PRESS_RETAPS = 2


class StuckError(NavigationError):
    """A part failed and the lobby can't be reached: the run restarts the emulator and resumes the
    routine at the next part."""


class LobbyStill(NavigationError):
    """A part's screen never opened: the plain lobby is still there. One part: its button may not be unlocked.
    Several in a row: the lobby takes no input any more (seen 2026-12-19: 10 parts lost until a restart)."""


class Routine:
    def __init__(self, device: Device, ocr: Ocr, nav: Navigator, ads: bool = False,
                 play_level: Callable[[], object] | None = None, build: Build = Build(),
                 catalog: Catalog | None = None):
        self.play_level = play_level  # plays a level board to its end (Player.play_level): Dungeon Dive runs
        self.build = build            # skill picks in Dojo / raid fights follow the build, like levels
        self.catalog = catalog
        self.ads = ads  # watch ads (dungeon tickets, quick patrol); only with an account that skips them
        self.device = device
        self.ocr = ocr
        self.nav = nav
        self.patrol_wait: float | None = None  # set by patrol(): seconds until it is worth opening again

    def run_parts(self, progress: dict | None = None) -> list[tuple[str, str]]:
        """Run every part in order; returns (part, status) pairs.

        `progress` outlives an emulator restart (make_runner's state): parts already finished are not
        run again, so the routine resumes at the part that was running. A part that keeps breaking the
        run (more than PART_RESTARTS restarts) is marked failed and skipped."""
        progress = {} if progress is None else progress
        results = progress.setdefault("parts", [])
        tries = progress.setdefault("part_tries", {})
        finished = {part for part, _ in results}
        still = 0  # parts in a row that never left the lobby
        steps = {"arena": self.arena, "petbattle": self.petbattle, "dojo": self.dojo, "dive": self.dive, "daily": self.daily, "mail": self.mail,
                 "tower": self.tower, "mines": lambda: self.dungeon(L.MINES),
                 "pets": lambda: self.dungeon(L.PETS), "raid": self.raid, "vip": self.vip, "patrol": self.patrol,
                 "donate": self.donate, "voyage": self.voyage}
        for part, following in zip(PARTS, PARTS[1:] + (None,)):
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
                still = still if status == SKIPPED else 0
            except (NavigationError, PlayError) as e:
                log.error("Routine: %s failed: %s", part, e)
                status = FAILED
                still = still + 1 if isinstance(e, LobbyStill) else 0
                if still >= DEAD_LOBBY_PARTS and not progress.get("dead_lobby"):  # one restart per routine
                    progress["dead_lobby"] = True
                    while results and results[-1][1] != DONE:  # played again after the restart
                        tries.pop(results.pop()[0], None)
                    tries.pop(part, None)
                    raise StuckError(f"The lobby does not react to taps: {e}") from e
            results.append((part, status))
            # Stay in the modes tab between modes; the lobby after VIP, before the raid and before the levels.
            if not (part in MODE_PARTS and following in MODE_PARTS and self._back_to_modes()):
                try:
                    self.nav.go_to_lobby()
                except NavigationError as e:  # the next part goes back to the lobby itself
                    log.error("Routine: could not get back to the lobby after %s: %s", part, e)
                    if status == FAILED:  # stuck where the part broke: every next part would fail the same way
                        raise StuckError(f"Stuck after {part} failed: {e}") from e
        return results

    # --- parts ---------------------------------------------------------------------------

    def arena(self) -> str:
        """While there are tickets: fight the highest opponent in the list that is not stronger than us."""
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
            self._fight_opponent("Arena", parse_arena_opponents, screen.tickets)
        self._fail("Arena did not run out of tickets")

    def petbattle(self) -> str:
        """Pet Battles (lobby, right column): "Mi equipo" → "Optimización Auto" (the game's best team), then
        like the arena while there are tickets: the highest opponent in the list not stronger than our team."""
        icon = self._pet_battles_icon()
        if not icon:
            log.info("No Pet Battles in the lobby, skipping")
            return SKIPPED
        self._tap(icon)
        screen = self._wait_for(self._pet_battles, "pet battles screen")
        if screen.tickets < 1:
            log.info("Pet Battles: no tickets left")
            return DONE
        self._press(screen.team, lambda texts: find(texts, L.PET_AUTO) is not None)
        self._tap(self._wait_for(lambda img, texts: find(texts, L.PET_AUTO), "pet team screen"))
        log.info("Pet Battles: team auto-optimized")
        img, _ = self._capture()
        back = back_arrow(img)
        if not back:
            self._fail("The pet team screen has no back arrow", img)
        self.device.tap(*back)  # the team is kept without any confirmation
        for _ in range(config.MAX_MODE_ACTIONS):
            screen = self._wait_for(self._pet_battles, "pet battles screen")
            if screen.tickets < 1:
                log.info("Pet Battles: no tickets left")
                return DONE
            self._press(screen.challenge, lambda texts: find(texts, L.PET_PANEL) is not None)
            self._fight_opponent("Pet Battles", parse_pet_opponents, screen.tickets, config.PET_LIST_SCROLL)
        self._fail("Pet Battles did not run out of tickets")

    def _pet_battles(self, img, texts: list[Text]):
        return self._claim_or(texts, lambda t: parse_pet_battles(img, t, self.ocr))

    def _pet_battles_icon(self) -> Text | None:
        """Its lobby icon; that column scrolls when there are many events: look at its lower half too."""
        icon = pet_battles_icon(self._lobby_texts())
        if not icon:
            self.device.swipe(*config.LOBBY_RIGHT_SCROLL, duration=config.SCROLL_DURATION)
            icon = pet_battles_icon(self._lobby_texts())
        return icon

    def _fight_opponent(self, mode: str, parse: Callable, tickets: int,
                        scroll: tuple[tuple[int, int], tuple[int, int]] | None = None) -> None:
        """Opponent list (arena, pet battles): fight the highest one not stronger than us. None: the rows
        below (`scroll`, when the list does not fit), then the free refresh, then the weakest."""
        def read():
            return self._wait_for(lambda img, texts: self._claim_or(texts, lambda t: parse(t, img, self.ocr)),
                                  f"{mode} opponent list")
        panel = read()
        choice = pick_opponent(panel.own_power, panel.opponents)
        for refresh in (False, True):
            if choice is None and refresh and panel.free_refresh:
                log.info("%s: every opponent is stronger, using the free refresh", mode)
                self._tap(panel.free_refresh)
                time.sleep(config.UI_SETTLE)
                panel = read()
                choice = pick_opponent(panel.own_power, panel.opponents)
            if choice is None and scroll:
                self.device.swipe(*scroll, duration=config.SCROLL_DURATION)
                panel = read()
                choice = pick_opponent(panel.own_power, panel.opponents)
        if choice is None:
            if not panel.opponents:
                self._fail(f"No {mode} opponents recognized")
            choice = min(panel.opponents, key=lambda o: o.power)
        log.info("%s: power %d vs %d of %s (%d tickets)", mode, panel.own_power, choice.power,
                 [o.power for o in panel.opponents], tickets)
        self._tap(choice.challenge)
        self._fight()

    def tower(self) -> str:
        """Climb until the first defeat or until no tickets are left. After a win, "Próximo piso" starts
        the next floor right away (no loading, no tower screen) while another ticket is left; it is
        never tapped for the last ticket (it could offer tickets for gems)."""
        self._open_mode(L.TOWER)
        tickets = 0
        while True:  # no action limit: each cleared tower's chest gives tickets back, so a strong account climbs on
            if tickets < 1:  # read the tower screen (at the start, or after "Confirmar")
                screen = self._wait_for(lambda img, texts: self._claim_or(texts, self._tower_or_chest), "tower screen")
                tickets = screen.tickets
                if tickets < 1:
                    log.info("Tower: no tickets left")
                    return DONE
                log.info("Tower: challenge (%d tickets)", tickets)
                self._press(screen.challenge)
            result = self._fight(next_floor=tickets > 1)
            if not result.victory:
                return DONE
            tickets = tickets - 1 if result.next_floor else 0  # 0: back on the tower screen
            if tickets:
                log.info("Tower: next floor (%d tickets)", tickets)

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
        rarity, like the raid. Also claims the free progress chest ("Intenta el Dojo N veces")."""
        if not self._open_mode(L.DOJO):
            log.info("Dojo: closed for now")
            return SKIPPED
        for _ in range(config.MAX_MODE_ACTIONS):
            screen = self._wait_for(lambda img, texts: self._claim_or(texts, lambda t: parse_dojo(img, t, self.ocr)),
                                    "dojo screen")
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

    def dive(self) -> str:
        """Dungeon Dive: a 3-depth level board, played like a normal level (build, auto-play) while there
        are tickets, whatever the result."""
        if not self._open_mode(L.DIVE):
            log.info("Dungeon Dive: closed for now")
            return SKIPPED
        for _ in range(config.MAX_MODE_ACTIONS):
            screen = self._wait_for(lambda img, texts: self._claim_or(texts, parse_dive), "dungeon dive screen")
            if screen.tickets < 1:
                log.info("Dungeon Dive: no tickets left")
                return DONE
            log.info("Dungeon Dive: challenge (%d tickets)", screen.tickets)
            self._press(screen.challenge)
            log.info("Dungeon Dive finished: %s", self.play_level().value)
        self._fail("Dungeon Dive did not run out of tickets")

    def daily(self) -> str:
        """Lobby ≡ menu → "Recompensas Diarias" → "Reclamar": the game opens its web store in a browser,
        where only "Reclamar ahora!" is tapped (the store sells things); then Back to the game. The
        reward arrives by mail (the mail part comes next)."""
        if not self._open_menu(L.MENU_DAILY):
            return SKIPPED
        self._tap(self._wait_for(lambda img, texts: daily_claim(texts), "daily rewards popup"))
        try:
            claim = self._wait_for(lambda img, texts: find(texts, L.DAILY_WEB_CLAIM), "daily reward web page")
            log.info("Daily rewards: claiming on the web page")
            self._tap(claim)
            time.sleep(config.VIDEO_SETTLE)  # the page loads the store with the claimed day
        finally:
            self._back_to_game()
        return DONE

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
        texts = self._open_guild(lambda t: find(t, L.RAID_BOSS))
        if texts is None:
            return SKIPPED
        self._tap(find(texts, L.RAID_BOSS))
        for _ in range(config.MAX_MODE_ACTIONS):
            screen = self._wait_for(lambda img, texts: parse_raid(texts), "raid screen")
            if screen.attempts < 1:
                log.info("Raid: no attempts left")
                return DONE
            log.info("Raid: %d attempts left", screen.attempts)
            self._press(screen.challenge)
            self._fight()
        self._fail("Raid did not run out of attempts")

    def patrol(self) -> str:
        """Patrulla (lobby): claim the reward once the counter reaches PATROL_CLAIM_AFTER (2 h; it stops
        at 8 h), then every quick patrol with uses left: the free video, then energy (only with enough
        energy). Never gems, never the VIP card offer below."""
        texts = self._lobby_texts()
        button = patrol_button(texts)
        if not button:
            self._fail("Patrol button not found in the lobby")
        self._tap(button)
        popup = self._wait_for(lambda img, texts: self._claim_or(texts, parse_patrol), "patrol popup")
        # Seconds until the reward is worth claiming (None: unknown). Quick patrols are used up below.
        self.patrol_wait = None if popup.elapsed is None else max(0, config.PATROL_CLAIM_AFTER - popup.elapsed)
        # An unreadable counter is claimed too: past its 8 h cap it shows no time any more, and the bot
        # never claimed again (seen 2026-11-20 and 2026-12-13, after a night with the bot off). A claim is free.
        if popup.elapsed is None or popup.elapsed >= config.PATROL_CLAIM_AFTER:
            log.info("Patrol: claiming the reward (%s)", "counter unreadable" if popup.elapsed is None
                     else f"{popup.elapsed // 3600}:{popup.elapsed % 3600 // 60:02d}")
            self._tap(popup.claim)
            self.patrol_wait = config.PATROL_CLAIM_AFTER  # the counter starts again from 0
            time.sleep(config.UI_SETTLE)
            popup = self._wait_for(lambda img, texts: self._claim_or(texts, parse_patrol), "patrol popup")
        else:
            log.info("Patrol: not claiming yet (counter %d:%02d)", popup.elapsed // 3600, popup.elapsed % 3600 // 60)
        self._press(popup.quick, lambda t: find(t, L.QUICK_PATROL_TEXT) is not None)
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
        """Guild hall donation, only the free one(s). Skipped when not in a guild."""
        texts = self._lobby_texts()
        if not in_guild(texts):
            log.info("Not in a guild, skipping the donation")
            return SKIPPED
        texts = self._open_guild(guild_hall)
        if texts is None:
            return SKIPPED
        self._tap(guild_hall(texts))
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

    def voyage(self) -> str:
        """Guild harbour ("Viajes"): collect the ships that are back, send ours from the free docks (3 voyages
        a day) with the strongest allied guard, then plunder rival ships while attempts are left. Skipped outside a guild or without the harbour on the guild map."""
        texts = self._lobby_texts()
        if not in_guild(texts):
            log.info("Not in a guild, skipping the voyages")
            return SKIPPED
        own = parse_own_power(texts) or parse_own_power(self.ocr.read(self._capture()[0], config.LOBBY_POWER_REGION))
        texts = self._open_guild(lambda t: guild_hall(t) or find(t, L.RAID_BOSS))
        if texts is None:
            return SKIPPED
        harbour = voyages_label(texts)
        if not harbour:
            log.info("No voyages on the guild map, skipping")
            return SKIPPED
        self._tap(harbour)
        for _ in range(config.MAX_MODE_ACTIONS):
            screen = self._wait_for(lambda img, t: self._harbour(t, parse_voyages), "voyages screen")
            if screen.collect:
                log.info("Voyages: collecting a ship that is back")
                self._tap(screen.collect)
                self._wait_change(lambda t: find(t, L.VOYAGE_COLLECT, exact=True) is None)  # never tap it twice
                continue
            docks = free_docks(self._capture()[0]) if screen.voyages_left else []
            if not docks:
                break
            self._send_ship(docks[0])
        log.info("Voyages: %s left today", "?" if screen.voyages_left is None else screen.voyages_left)
        if screen.plunder_tab is None:
            self._fail("Plunder tab not found on the voyages screen")
        if own is None:
            log.info("Plunder: our power not read in the lobby, skipping it")
            return DONE
        self._tap(screen.plunder_tab)
        return self._plunder(own)

    def _harbour(self, texts: list[Text], parse: Callable):
        """A harbour tab, taking the guard's pay and reward popups that cover it."""
        pay = guard_pay(texts)
        if pay:
            log.info("Voyages: collecting the pay for guarding a ship")
            self._tap(pay)
            return None
        return self._claim_or(texts, parse)

    def _send_ship(self, dock: tuple[int, int]) -> None:
        """A free dock's dialog: the strongest allied guard on the list (without one, the second plunder of
        the ship is free for a rival), then "Zarpar". Never "Nueva tirada": it costs gems."""
        self.device.tap(*dock)
        dialog = self._wait_for(lambda img, t: parse_send(t), "voyage dialog")
        guard = None
        if dialog.choose:
            self._press(dialog.choose, lambda t: parse_guards(t) is not None)
            guards = self._wait_for(lambda img, t: ((g := parse_guards(t)) is not None) and (g, img), "allied guard list")
            rows, img = guards
            if rows:
                guard = rows[0].power
                self._tap(rows[0].challenge)
                self._wait_change(lambda t: parse_guards(t) is None)
                img, texts = self._capture()
            if not rows or parse_guards(texts) is not None:  # nobody free to guard it: sail without one
                guard = None
                close = close_button(img)
                if close:
                    self.device.tap(*close)
            dialog = self._wait_for(lambda img, t: parse_send(t), "voyage dialog")
        log.info("Voyages: sending a ship (guard's power %s)", guard)
        self._press(dialog.sail, lambda t: parse_voyages(t) is not None)

    def _plunder(self, own: int) -> str:
        """Rival ships: while attempts are left, the best tier whose defender is weaker than us. No ship
        like that: the free refresh once, then stop."""
        refreshed = False
        for _ in range(config.MAX_MODE_ACTIONS):
            screen = self._wait_for(lambda img, t: self._harbour(t, parse_plunder), "plunder screen")
            if not screen.attempts:
                log.info("Plunder: no attempts left")
                return DONE
            ships = self._read_ships()
            i = pick_ship(own, ships)
            log.info("Plunder: power %d, ships %s", own, [(s.name, L.SHIP_TIERS[s.tier].variants[0] if s.tier is not None
                                                           else "?", s.power, "done" if s.plundered else "") for s in ships])
            if i is None:
                if screen.free_refresh and not refreshed:
                    log.info("Plunder: no weaker ship to plunder, using the free refresh")
                    self._tap(screen.free_refresh)
                    refreshed = True
                    time.sleep(config.UI_SETTLE)
                    continue
                log.info("Plunder: no weaker ship to plunder")
                return DONE
            ship = self._select_ship(ships[i])
            log.info("Plunder: attacking %s (%s, power %d)", ship.name, L.SHIP_TIERS[ship.tier].variants[0], ship.power)
            self._press(ship.button)
            self._fight()
        self._fail("Plunder did not run out of attempts")

    def _ship_panel(self, previous: tuple | None = None):
        """The selected ship's panel, once it shows another ship than `previous` (or after CHANGE_TIMEOUT:
        a single ship never changes)."""
        if previous is not None:
            self._wait_change(lambda t: (p := parse_plunder(t)) is not None and p.ship is not None and p.ship.id != previous)
        return self._wait_for(lambda img, t: (p := parse_plunder(t, img, self.ocr)) and p.ship, "rival ship panel")

    def _read_ships(self) -> list:
        """Every rival ship's panel: tap one ship, then the › arrow until the first one shows again."""
        img, _ = self._capture()
        spots = ship_spots(img)
        if not spots:
            self._fail("No rival ships found", img)
        self.device.tap(*spots[0])
        ships = [self._ship_panel()]
        for _ in range(config.PLUNDER_MAX_SHIPS):
            self.device.tap(*config.PLUNDER_NEXT)
            ship = self._ship_panel(ships[-1].id)
            if ship.id == ships[0].id:
                break
            ships.append(ship)
        return ships

    def _select_ship(self, wanted):
        """Step with the › arrow until the wanted ship's panel shows."""
        ship = self._ship_panel()
        for _ in range(config.PLUNDER_MAX_SHIPS):
            if ship.id == wanted.id:
                return ship
            self.device.tap(*config.PLUNDER_NEXT)
            ship = self._ship_panel(ship.id)
        self._fail("The chosen rival ship did not show again")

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

    def _open_guild(self, on_map: Callable[[list[Text]], object]) -> list[Text] | None:
        """Lobby → guild map; its texts once `on_map` finds what the part needs. None without a guild: the
        lobby's button then opens the list of guilds to join (seen 2026-12-17), where nothing is tapped."""
        self.device.tap(*config.GUILD_BUTTON)
        texts = self._wait_for(lambda img, t: self._claim_or(t, lambda t: (find(t, L.GUILD_LIST) or on_map(t)) and t),
                               "guild map")
        if find(texts, L.GUILD_LIST):
            log.info("Not in a guild (the list of guilds opened), skipping")
            return None
        return texts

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
        """Back key until the game is in front again (it opened a browser)."""
        for _ in range(config.BROWSER_BACK_MAX):
            if self.device.foreground_package() == config.PACKAGE:
                return
            self.device.back()
        self._fail("Could not get back to the game from the browser")

    def _back_to_modes(self) -> bool:
        """Back out of a mode (popups, ✕, ← arrows) to the modes list. False if it was not reached."""
        for _ in range(MAX_BACK_STEPS):
            img, texts = self._capture()
            if is_modes_list(texts):
                return True
            close_text, close_x, back = popup_close(texts), close_button(img), back_arrow(img)
            # a reward banner (the tower chest's) or an opened bag
            close_text = close_text or find(texts, L.TAP_TO_CLAIM) or find(texts, L.TAP_TO_CONTINUE)
            if close_text:
                self._tap(close_text)
            elif close_x:
                self.device.tap(*close_x)
            elif back:
                self.device.tap(*back)
            elif tower_cleared(texts):  # no arrow on this screen: its chest is the only way out
                self.device.tap(*config.TOWER_CHEST)
            else:  # loading or an animation: wait, never guess
                time.sleep(config.UI_SETTLE)
        log.info("Could not get back to the modes list")
        return False

    def _fight(self, next_floor: bool = False) -> FightResult:
        """Wait out a mode/raid fight, picking skills (Dojo, raid) by the build when asked. Never taps
        "Skip": it opens a paid VIP offer. With `next_floor`, a tower win goes on with "Próximo piso"
        (when shown) instead of "Confirmar"; the result's next_floor says which one was tapped."""
        deadline = time.monotonic() + config.MODE_FIGHT_TIMEOUT
        state, learned = BuildState(), None  # skills taken in this fight; the last offer learned
        while time.monotonic() < deadline:
            img, texts = self._capture()
            result = parse_fight_result(texts)
            if result:
                log.info("Fight finished: %s", "victory" if result.victory else "defeat")
                if not (next_floor and result.victory):
                    result = FightResult(result.victory, result.button)
                self._tap(result.next_floor or result.button)
                if result.next_floor:  # the next fight follows: never read this win again on a stale frame
                    self._wait_change(lambda t: parse_fight_result(t) is None)
                return result
            choice = parse_skill_choice(texts)
            if not choice:
                time.sleep(config.POLL_INTERVAL)
                continue
            skills = self._choice_skills(texts, choice)
            order = shop_order(skills, self.build, state, can_reroll=False)  # wanted first, then rarest
            if choice.chosen < choice.needed:
                if choice.chosen >= len(choice.cards):
                    self._fail("Skill cards not recognized", img)
                skill = skills[order[choice.chosen]]
                log.info("Skill: %s (%s, %s, %s)", skill.name, skill.rarity, skill.damage_type or "-", skill.role or "-")
                self.device.tap(*choice.cards[order[choice.chosen]])
            else:
                offer = tuple(s.name for s in skills)
                if offer != learned:  # the same offer again = the Learn tap did not land: count it once
                    for i in order[:choice.needed]:
                        state.take(skills[i])
                learned = offer
                self._tap(choice.learn)
        self._fail("Fight did not finish", img)

    def _choice_skills(self, texts: list[Text], choice) -> list[Skill]:
        """The skills on a Dojo / raid pick, in the order of choice.cards. A card whose name was not read
        counts by its rarity only (the build never wants it)."""
        below = config.SKILL_CARD_TAP_BELOW_RARITY
        named = {c.tag.center[1] + below: c for c in parse_skill_cards(texts)}
        rarities = {t.center[1] + below: r for t in texts if (r := rarity_name(t))}
        skills = []
        for _, y in choice.cards:
            card = named.get(y)
            if card:
                if self.catalog is None:
                    self.catalog = Catalog()
                skills.append(self.catalog.lookup(card.name, card.description, card.rarity, L.active_language()))
            else:
                skills.append(Skill("?", None, rarities.get(y, ""), None, "", ""))
        return skills

    def _tower_or_chest(self, texts: list[Text]):
        """Tower screen, or (after clearing a whole tower) open the "Congrats" reward chest."""
        if tower_cleared(texts):
            log.info("Tower cleared: opening the reward chest")
            self.device.tap(*config.TOWER_CHEST)
            return None
        return parse_tower(texts)

    def _claim_or(self, texts: list[Text], parse: Callable):
        """Tap away reward popups ("Tap anywhere to claim"), opened bags ("Bolsa de adepto" after a tower:
        "Toca para continuar") and popups that close by text (arena season promotion: "Felicidades por tu
        ascenso!"); otherwise parse the screen."""
        away = find(texts, L.TAP_TO_CLAIM) or popup_close(texts) or find(texts, L.TAP_TO_CONTINUE)
        if away:
            self._tap(away)
            return None
        return parse(texts)

    def _lobby_texts(self) -> list[Text]:
        """The lobby's texts. The game can open a screen by itself right after the lobby shows (new
        events, "Fondo del Álbum"): read again, and go back to the lobby if it is gone."""
        for _ in range(LOBBY_RETRIES):
            self.nav.go_to_lobby()
            img, texts = self._capture()
            if open_lobby(img, texts):
                return texts
        return texts

    def _wait_change(self, changed: Callable[[list[Text]], bool]) -> None:
        """Wait (up to CHANGE_TIMEOUT) until a tap's effect shows, so the next decision is not taken on a
        stale frame."""
        deadline = time.monotonic() + config.CHANGE_TIMEOUT
        while not changed(self._capture()[1]) and time.monotonic() < deadline:
            time.sleep(config.POLL_INTERVAL)

    def _wait_for(self, parse: Callable, what: str):
        deadline = time.monotonic() + SCREEN_TIMEOUT
        while time.monotonic() < deadline:
            img, texts = self._capture()
            found = parse(img, texts)
            if found:
                return found
            time.sleep(config.POLL_INTERVAL)
        self._fail(f"Expected the {what}", img, LobbyStill if open_lobby(img, texts) else NavigationError)

    # --- helpers -------------------------------------------------------------------------

    def _capture(self) -> tuple:
        img = self.device.screenshot()
        return img, self.ocr.read(img)

    def _tap(self, t: Text) -> None:
        self.device.tap(*t.center)

    def _press(self, button: Text, left: Callable[[list[Text]], bool] | None = None) -> None:
        """Tap a button that leaves the screen (a mode's Challenge). The game sometimes ignores a tap (a
        toast over the screen, still settling): while the button is still in place after
        PRESS_RETAP_AFTER s, tap it again (a tap that registered leaves the screen, so this never spends
        twice). `left(texts)` tells that it worked when the button stays visible under the next screen."""
        self._tap(button)
        for _ in range(PRESS_RETAPS):
            deadline = time.monotonic() + PRESS_RETAP_AFTER
            while True:
                texts = self._capture()[1]
                if left(texts) if left else not _still_there(button, texts):
                    return
                if time.monotonic() > deadline:
                    break
                time.sleep(config.POLL_INTERVAL)
            if not _still_there(button, texts):
                return  # another screen (popup, loading): the caller's wait handles it
            log.info("The tap on %s did not register, tapping again", button.text)
            self._tap(button)

    def _fail(self, msg: str, img=None, error: type[NavigationError] = NavigationError) -> None:
        self.nav._fail(msg, self.device.screenshot() if img is None else img, error)
