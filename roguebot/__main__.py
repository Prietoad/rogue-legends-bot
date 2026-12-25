"""Entry point: python -m roguebot [--dry-run] [-v]"""

import argparse
import logging
import re
import sys
import threading
import time
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable

from roguebot import config, settings
from roguebot.device import Device, Stopped
from roguebot.emulator import PERMANENT_ERRORS, Emulator, EmulatorError
from roguebot.navigation import (ChaosUnavailable, EliteUnavailable, LevelUnavailable, StarsUnavailable, NavigationError,
                                 Navigator)
from roguebot.play import Player, PlayError
from roguebot.report import Report
from roguebot.request import RunRequest
from roguebot.routine import Routine
from roguebot.screens import Mode
from roguebot.skills import Catalog
from roguebot.vision import Ocr

log = logging.getLogger("roguebot")
ENERGY_READS = 3
LOG_FILE_BYTES = 5_000_000
PATROL_FAILS_TO_BACK_OFF = 2  # after-level patrol failures in a row before trying it only hours later

def _start_level(nav: Navigator, request: RunRequest) -> int | None:
    """Start the requested level; returns its number when known."""
    if request.chaos:
        nav.start_chaos()
        return None
    if request.pending_stars:
        played = nav.start_pending_stars(request.mode)
        if played is not None:
            return played
    if request.last_beaten:
        return nav.start_last_beaten(request.mode)
    if request.level is None:
        return nav.start_latest(request.mode)
    nav.start_star_challenge(request.mode, request.level)
    return request.level


class NoEnergyError(NavigationError):
    """A normal end (nothing to play), not a fault: never retried."""


def _error_key(e: Exception) -> str:
    """Errors that differ only in numbers or screenshot paths count as the same error."""
    return re.sub(r"\(screenshot:.*?\)|\d+", "", f"{type(e).__name__}: {e}").strip()


def _energy(nav: Navigator) -> int:
    """Lobby energy. An unreadable counter is read again, never taken as 0 (that would waste the
    free energy claims and could end the run early)."""
    for _ in range(ENERGY_READS):
        energy = nav.go_to_lobby().energy
        if energy is not None:
            return energy
    raise NavigationError("Could not read the energy counter")


def _patrol_next(wait: float | None, now: float) -> float:
    """When the patrol is worth opening again: its reward reaches PATROL_CLAIM_AFTER, or local midnight
    (the daily quick patrols come back), whichever is first. Unknown wait: next time."""
    if wait is None:
        return now
    midnight = (datetime.fromtimestamp(now) + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return min(now + wait, midnight.timestamp())


def _claim_patrol(routine: Routine, state: dict) -> None:
    """Before each level: patrol reward and free/energy quick patrols. A problem here never stops the run.
    Skipped while nothing can be there (it costs ~10 s per level otherwise)."""
    if time.time() < state.get("patrol_next", 0):
        return
    try:
        routine.patrol()
        state["patrol_next"] = _patrol_next(routine.patrol_wait, time.time())
        state["patrol_fails"] = 0
    except (NavigationError, PlayError) as e:
        log.error("Patrol failed: %s", e)
        state["patrol_fails"] = state.get("patrol_fails", 0) + 1
        if state["patrol_fails"] >= PATROL_FAILS_TO_BACK_OFF:  # likely not unlocked on this account: much later
            state["patrol_next"] = _patrol_next(config.PATROL_CLAIM_AFTER, time.time())
        routine.nav.go_to_lobby()


def _wait_for_energy(nav: Navigator, device: Device, chaos: bool = False) -> None:
    """Loop mode: idle in the lobby until a run is affordable again (energy refills over time). The
    Portal del Caos has its own energy, read on its map."""
    need = config.CHAOS_MIN_ENERGY if chaos else config.MIN_RUN_ENERGY
    while True:
        try:
            energy = (nav.chaos_energy() if chaos else nav.go_to_lobby().energy) or 0
            if energy >= need:
                return
            log.info("Waiting for %senergy (%d/%d)", "Portal del Caos " if chaos else "", energy, need)
        except NavigationError as e:  # e.g. a screen that settles later: check again next time
            log.error("Waiting for energy: %s", e)
        device.wait(config.ENERGY_WAIT_POLL)


def make_runner(dry_run: bool, stop: threading.Event | None = None) -> Callable[[RunRequest], Report]:
    """The UI's Start action: starts MuMu Player and opens Rogue Legend if needed (emulator.py), so
    a missing emulator or game shows up as an error in the window instead of crashing at launch.
    Setting `stop` makes the run raise device.Stopped at its next wait, screenshot or tap."""
    ocr: Ocr | None = None
    catalog: Catalog | None = None

    def attempt(state: dict) -> Report:
        """One try: emulator and game up, then the requested work. `state` keeps the results (and the
        request) across tries, so a recovery continues instead of starting over."""
        nonlocal ocr, catalog
        request = state["request"]
        serial, adb, launched = Emulator(request.mumu_folder, stop).start()
        device = Device(serial, stop=stop, adb=adb)
        ocr = ocr or Ocr()
        catalog = catalog or Catalog()
        nav = Navigator(device, ocr, dry_run=dry_run, ads=request.ads, world=None if request.chaos else request.world)
        play_level = lambda: Player(device, ocr, request.build, catalog, request.ads).play_level()

        def resume_level():  # an interrupted run (its energy is spent): play it out; progress for run()
            play_level()
            state["resumed"] = state.get("resumed", 0) + 1

        nav.resume_level = resume_level
        if not launched and nav.level_in_progress():  # left running by a stopped bot: play it out first
            log.info("A level is in progress: playing it out")
            play_level()
        elif launched:
            nav.wait_for_lobby(config.GAME_LOAD_TIMEOUT)
        nav.detect_language()
        if dry_run:
            _start_level(nav, request)
            return Report(dry_run=True)
        results = state["results"]
        cycle = 0
        while True:
            cycle += 1
            if request.full and not state["routine_done"]:  # a retry after an error resumes at the part that broke
                routine = Routine(device, ocr, nav, request.ads, play_level, request.build, catalog)
                routine.run_parts(state)
                if routine.patrol_wait is not None:  # just opened by the routine: not again before the first level
                    state["patrol_next"] = _patrol_next(routine.patrol_wait, time.time())
            state["routine_done"] = True
            while True:
                if not request.repeat and results:  # a retry after an error must not replay the one level
                    return Report(results)
                _claim_patrol(Routine(device, ocr, nav, request.ads), state)  # first: its quick patrols spend energy
                if request.chaos:  # its own node map and energy
                    try:
                        if not nav.start_chaos():
                            break
                    except ChaosUnavailable as e:
                        log.warning("%s: playing the levels of the current world instead", e)
                        request = state["request"] = replace(request, world=None)
                        continue
                    results.append(Player(device, ocr, request.build, catalog, request.ads).play_level())
                    nav.go_to_lobby()
                    log.info("Portal del Caos node finished: %s (run %d)", results[-1].value, len(results))
                    continue
                if request.repeat and _energy(nav) < config.MIN_RUN_ENERGY:
                    if nav.claim_free_energy() < config.MIN_RUN_ENERGY:
                        break
                try:
                    _start_level(nav, request)
                except EliteUnavailable as e:
                    if not request.alternate:
                        raise
                    log.warning("%s: playing normal levels only", e)
                    request = state["request"] = replace(state["other"], alternate=False)
                    continue
                except StarsUnavailable as e:  # no star list or no beaten level on this account (yet)
                    log.warning("%s: playing the last unlocked level instead", e)
                    # remembered in the request: no more star list attempts
                    request = state["request"] = replace(request, level=None, last_beaten=False, pending_stars=False)
                    nav.start_latest(request.mode)
                results.append(Player(device, ocr, request.build, catalog, request.ads).play_level())
                # "Last unlocked" is read from the lobby on every start: a win moves on to the newly unlocked level.
                if request.alternate:  # the other mode next; each mode keeps its own request (star fallback)
                    state["other"], request = request, state["other"]
                    state["request"] = request
                nav.go_to_lobby()
                log.info("Level finished: %s (run %d)", results[-1].value, len(results))
                if not request.repeat:
                    return Report(results)
            if not request.loop:
                break
            log.info("Cycle %d finished (%d runs so far), waiting for energy", cycle, len(results))
            _wait_for_energy(nav, device, request.chaos)
            state.update(routine_done=False, parts=[], part_tries={}, dead_lobby=False)
        if not results and not request.full:
            raise NoEnergyError("Not enough energy to start a run, and no free energy to claim")
        return Report(results, repeat=True, parts=state["parts"])

    def run(request: RunRequest) -> Report:
        """attempt() until it finishes. On an error the emulator is closed and the next attempt starts
        it again (frozen emulator or game, crash, stuck screen). The same error more than
        MAX_SAME_ERROR times in a row (no level or routine part finished in between) stops the bot with that error."""
        if stop is not None:
            stop.clear()
        state = {"request": request, "results": [], "parts": [], "routine_done": False}
        if request.alternate:
            state["other"] = replace(request, mode=Mode.ELITE if request.mode is Mode.NORMAL else Mode.NORMAL)
        errors: dict[str, int] = {}
        progress = 0
        while True:
            try:
                return attempt(state)
            except Stopped:
                raise
            except Exception as e:
                if dry_run or isinstance(e, (NoEnergyError, LevelUnavailable)) or (
                        isinstance(e, EmulatorError) and e.key in PERMANENT_ERRORS):
                    raise
                done = len(state["results"]) + len(state["parts"]) + state.get("resumed", 0)
                if done > progress:  # a level or routine part finished since the last error: start counting again
                    errors.clear()
                    progress = done
                key = _error_key(e)
                errors[key] = errors.get(key, 0) + 1
                if errors[key] > config.MAX_SAME_ERROR:
                    log.error("Same error %d times, giving up: %s", errors[key], e)
                    raise
                log.error("Error: %s. Restarting MuMu Player and trying again (%d/%d)",
                          e, errors[key], config.MAX_SAME_ERROR)
                Emulator(request.mumu_folder, stop).shutdown()

    return run


def _log_to_file(level: int) -> None:
    """Also keep the log in debug/bot.log (rotated), to see afterwards why a run stopped or restarted."""
    from logging.handlers import RotatingFileHandler
    try:
        Path("debug").mkdir(exist_ok=True)
        handler = RotatingFileHandler(Path("debug") / "bot.log", maxBytes=LOG_FILE_BYTES, backupCount=2, encoding="utf-8")
    except OSError as e:  # a read-only folder: the window still shows the log
        log.warning("No log file: %s", e)
        return
    handler.setLevel(level)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-5s %(name)s: %(message)s"))
    logging.getLogger().addHandler(handler)


def main() -> int:
    parser = argparse.ArgumentParser(prog="roguebot")
    parser.add_argument("--dry-run", action="store_true",
                        help="navigate to the level but do not start it (no energy spent)")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)-5s %(name)s: %(message)s", datefmt="%H:%M:%S")
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    _log_to_file(logging.DEBUG if args.verbose else logging.INFO)

    try:
        from roguebot.ui import App
    except ImportError:
        log.error("tkinter is missing. Re-run the Python installer -> Modify -> tick 'tcl/tk and IDLE'.")
        return 1

    if getattr(sys, "frozen", False):
        settings.seed_data(settings.DATA_DIR, Path(sys._MEIPASS) / "data" / "skills.json")
    stop = threading.Event()
    App(make_runner(args.dry_run, stop), stop=stop.set).mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
