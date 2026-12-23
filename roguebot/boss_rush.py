"""Boss Rush entry and ticket-only fight loop."""

import logging
import time

import cv2

from roguebot import config, labels as L, settings
from roguebot import boss_rush_screens as screens
from roguebot.mode_picker import ModeSkillPicker
from roguebot.device import frame_changed
from roguebot.play import capture_once
from roguebot.report import Report
from roguebot.screens import LevelScreen

log = logging.getLogger(__name__)
SCREEN_TIMEOUT = 20


class _ScreenTimeout(Exception):
    pass


def run(device, ocr, build, catalog, dry_run=False, *, clock=time.monotonic) -> Report:
    """Only send input at a recognized screen in the current Boss Rush phase."""
    results = []
    last_reading = None
    stage = None
    img, texts = None, []

    def wait_for(phase, recognize, timeout=SCREEN_TIMEOUT):
        nonlocal img, texts
        deadline = clock() + timeout
        while clock() < deadline:
            img = device.screenshot()
            texts = ocr.read(img)
            match = recognize(img, texts)
            if match is not None:
                return match
            device.wait(config.POLL_INTERVAL)
        raise _ScreenTimeout(phase)

    def tap(point):
        device.tap(*point, settle=0)
        device.wait(config.UI_SETTLE)

    def report(status):
        return Report(results, boss_rush_status=status, boss_rush_stage=stage)

    def start_screen(frame, words):
        menu = screens.pre_fight(frame, words, ocr)
        if menu:
            return "pre-fight", menu
        tile = screens.hub_entry(frame, words)
        if tile:
            return "hub", tile
        entry = screens.lobby_entry(frame, words)
        if entry:
            return "lobby", entry
        return None

    def ready_menu(frame, words):
        nonlocal stage, last_reading
        menu = screens.pre_fight(frame, words, ocr)
        if not menu:
            return None
        if previous is not None and menu.tickets != 0:
            if (won and menu.stage <= previous) or (not won and menu.stage != previous):
                return None
        stage = menu.stage
        reading = (stage, menu.hp, menu.tickets)
        if reading != last_reading:
            log.info("Boss Rush: Stage %d/%d, Remaining HP %s, tickets %s", stage,
                     screens.FINAL_STAGE, f"{menu.hp}%" if menu.hp is not None else "unreadable",
                     menu.tickets if menu.tickets is not None else "unreadable")
            last_reading = reading
        if menu.tickets == 0 or (menu.tickets is not None and menu.challenge):
            return menu
        return None

    L.set_language(None)
    try:
        previous, won = None, False
        phase, target = wait_for("Adventure lobby, Boss Challenge hub or Boss Rush pre-fight", start_screen)
        if phase == "lobby":
            L.set_language(L.detect_language(texts))
        if phase == "pre-fight":
            stage = target.stage
        if dry_run:
            return report("dry_run")
        if phase == "lobby":
            tap(target)
            target = wait_for("Boss Rush tile on Boss Challenge hub", screens.hub_entry)
        if phase in ("lobby", "hub"):
            tap(target)

        saved_combat = set()

        while True:
            menu = wait_for("ready pre-fight screen" if previous is None else
                            ("stage advancement after victory" if won else "same stage after defeat"), ready_menu)
            if menu.tickets == 0:
                return report("no_tickets")
            # The count and the button both come from the frame wait_for just accepted.
            if menu.tickets is None or menu.tickets < 1 or menu.challenge is None:
                raise _ScreenTimeout("a current positive ticket count and an enabled Challenge")

            tap(menu.challenge.center)
            picker = ModeSkillPicker(build, catalog)
            pending = None

            def picker_step(frame, words):
                parsed = screens.picker(frame, words)
                if parsed is not None:
                    choice, controls = parsed
                    if choice.chosen == step - 1:
                        return picker.read(words, choice, reroll_from=controls)
                return None

            for step in range(1, screens.SKILL_PICKS + 1):
                offer = wait_for(f"skill pick {step} of {screens.SKILL_PICKS}", picker_step)
                if pending is not None:
                    picker.acknowledge(pending)

                action = picker.action(offer)
                if action and action.kind == "reroll":
                    log.info("Boss Rush: rerolling skill offer at pick %d", step)
                    tap(action.target.center)

                    def refreshed(frame, words):
                        candidate = picker_step(frame, words)
                        return candidate if candidate and candidate.refreshed_from(offer) else None

                    offer = wait_for(f"refreshed offer at skill pick {step}", refreshed)
                    action = picker.action(offer)

                if not action or action.kind != "pick":
                    raise _ScreenTimeout(f"a readable eligible card at skill pick {step}")
                pending = action.skill
                log.info("Boss Rush: selecting skill %d of %d: %s", step, screens.SKILL_PICKS,
                         pending.name if pending.name != "?" else f"unreadable {pending.rarity} card")
                tap(action.target)

            def note_missed_skip(frame, words):
                decision = screens.read_combat_skip(frame, words)
                if decision.button or not decision.reason:
                    return decision
                kind = None
                if screens.battle(words) and "first combat frame" not in saved_combat:
                    kind = "first combat frame"
                    saved_combat.add("first combat frame")
                    if decision.visible:
                        saved_combat.add("visible Skip rejected")
                elif decision.visible and "visible Skip rejected" not in saved_combat:
                    kind = "visible Skip rejected"
                    saved_combat.add("visible Skip rejected")
                if kind:
                    log.info("Boss Rush: Skip withheld on stage %s (%s)", stage, decision.reason)
                    _save_combat(kind, frame, words, decision.reason, stage, decision.visible)
                return decision

            def combat_started(frame, words):
                outcome = screens.fight_result(words, stage)
                if outcome:
                    return outcome
                if screens.battle(words):
                    return True
                note_missed_skip(frame, words)
                return None

            # Each next numbered picker confirms the previous card. The final card
            # requires positive evidence of combat or a result from a fast fight.
            result = wait_for("combat after skill pick 3", combat_started)
            picker.acknowledge(pending)
            if result is True:
                skipped = False

                def combat_result(frame, words):
                    nonlocal skipped
                    outcome = screens.fight_result(words, stage)
                    if outcome is None and not skipped:
                        decision = note_missed_skip(frame, words)
                        if decision.button:
                            log.info("Boss Rush: skipping recognized combat")
                            skipped = True
                            tap(decision.button.center)
                    return outcome

                # Include the frame that first established combat so a brief Skip
                # control is actionable without waiting for another capture.
                result = combat_result(img, texts)
                if result is None:
                    result = wait_for("combat result after skill selection", combat_result, config.MODE_FIGHT_TIMEOUT)
            result_frame = img
            won, previous = result.victory, stage
            tap(result.button.center)
            results.append(LevelScreen.VICTORY if won else LevelScreen.DEFEAT)
            log.info("Boss Rush finished: %s (run %d)", "victory" if won else "defeat", len(results))
            if won and stage == screens.FINAL_STAGE:
                def result_closed(frame, words):
                    if not screens.fight_result(words, stage) and _changed(result_frame, frame):
                        return True
                    return None

                # With a final victory verified, even an unfamiliar finish screen can follow OK.
                wait_for("final victory popup to close", result_closed)
                return report("complete")
    except _ScreenTimeout as exc:
        folder = settings.debug_dir() / "boss_rush"
        detail = f"Boss Rush unknown screen while waiting for {exc}. Last known stage: {stage or 'unknown'}."
        log.warning("%s Diagnostics: %s", detail, folder)
        try:
            ocr_lines = [f"{t.text} @ {t.center}" for t in texts]
            capture_once(folder, f"stage-{stage or 'unknown'}-{exc}", img,
                         "\n".join([detail, *ocr_lines]), set(), sync=True)
        except (OSError, cv2.error):
            log.exception("Boss Rush: could not save diagnostics")
        return report("unknown")


def _save_combat(kind, frame, words, reason, stage, visible):
    """One screenshot and OCR dump for a missed Skip. The caller bounds this to two saves."""
    folder = settings.debug_dir() / "boss_rush"
    lines = [
        f"Boss Rush combat diagnostic: {kind}.",
        f"Stage: {stage if stage is not None else 'unknown'}.",
        f"Skip withheld: {reason}.",
    ]
    if visible:
        lines.append("Visible Skip rejected by the existing guard.")
    lines.extend(f"{t.text} @ {t.center}" for t in words)
    try:
        capture_once(folder, kind, frame, "\n".join(lines), set(), sync=True)
    except (OSError, cv2.error):
        log.exception("Boss Rush: could not save combat diagnostics")


def _changed(before, after):
    def thumbnail(img):
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        return cv2.resize(gray, config.FREEZE_THUMB, interpolation=cv2.INTER_AREA)

    return frame_changed(thumbnail(before), thumbnail(after))
