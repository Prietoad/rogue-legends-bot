"""Pure logic that needs no screenshots."""

import sys
from pathlib import Path

import pytest

from roguebot import config, labels
from roguebot.device import Device, DeviceError, Frozen, device_scale, focused_package
from roguebot.navigation import NavigationError, Navigator
from roguebot.play import Player
from roguebot.screens import Card, LevelScreen, Mode
from roguebot.request import RunRequest, build_request
from roguebot.vision import Text


def card(number: int, header_y: int) -> Card:
    return Card(number, Text(f"{number}. Level", 40, header_y - 25, 600, header_y + 25), None)


def test_scroll_delta_towards_lower_level():
    # Cards 11-13 visible, target 2 is 9+ cards above: scroll up, capped at MAX_DRAG.
    assert Navigator._scroll_delta([card(11, 700), card(12, 1267)], 2) == -1100


def test_scroll_delta_small_adjustment():
    # Target header just below the aim point: small downward scroll, at least MIN_DRAG.
    assert Navigator._scroll_delta([card(7, 750)], 7) == 150


def test_scroll_delta_one_card_down():
    assert Navigator._scroll_delta([card(5, 700)], 6) == 567


def test_build_request_latest_ignores_level():
    assert build_request("elite", "latest", "") == RunRequest(Mode.ELITE, None, repeat=True)


def test_build_request_stars():
    assert build_request("normal", "stars", " 7 ") == RunRequest(Mode.NORMAL, 7, repeat=True)


@pytest.mark.parametrize("level", ["", "abc", "0", "-3"])
def test_build_request_rejects_bad_level(level):
    with pytest.raises(ValueError):
        build_request("normal", "stars", level)


@pytest.mark.parametrize("w, h, scale", [(1440, 2560, 1.0), (1080, 1920, 0.75), (720, 1280, 0.5)])
def test_device_scale(w, h, scale):
    assert device_scale(w, h) == scale


@pytest.mark.parametrize("w, h", [(1080, 2400), (1600, 900)])
def test_device_scale_rejects_other_aspect_ratios(w, h):
    with pytest.raises(DeviceError):
        device_scale(w, h)


class _Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def _watched_device(monkeypatch) -> tuple[Device, _Clock]:
    """A Device without adb: only its freeze watchdog."""
    clock = _Clock()
    monkeypatch.setattr("roguebot.device.time.monotonic", clock)
    device = Device.__new__(Device)
    device._thumb, device._active = None, clock()
    return device, clock


def _frame(value: int):
    import numpy as np
    return np.full((2560, 1440, 3), value, np.uint8)


def test_freeze_watchdog_raises_on_the_same_frame_with_no_input(monkeypatch):
    device, clock = _watched_device(monkeypatch)
    device._watch(_frame(50))
    clock.t += config.FREEZE_TIMEOUT - 1
    device._watch(_frame(50))
    clock.t += 2
    with pytest.raises(Frozen):
        device._watch(_frame(50))


def test_freeze_watchdog_screen_changes_and_input_keep_it_alive(monkeypatch):
    device, clock = _watched_device(monkeypatch)
    for i in range(5):  # auto-play: no input, but the screen moves
        clock.t += config.FREEZE_TIMEOUT - 1
        device._watch(_frame(50 + 10 * (i % 2)))
    clock.t += config.FREEZE_TIMEOUT - 1
    device._touch()  # a tap
    clock.t += config.FREEZE_TIMEOUT - 1
    device._watch(_frame(50))


def test_freeze_watchdog_ignores_sparkles():
    import cv2
    from roguebot.device import frame_changed
    thumb = lambda n: cv2.resize(cv2.cvtColor(cv2.imread(str(Path(__file__).parent / "fixtures" / n)), cv2.COLOR_BGR2GRAY),
                                 config.FREEZE_THUMB, interpolation=cv2.INTER_AREA)
    # Two frames of the revive countdown differ; the same frame does not.
    assert frame_changed(thumb("level_revive.png"), thumb("level_revive_last_second.png"))
    assert not frame_changed(thumb("level_revive.png"), thumb("level_revive.png"))


@pytest.mark.parametrize("dump, package", [
    ("  mCurrentFocus=Window{450bd u0 app.lawnchair/app.lawnchair.LawnchairLauncher}\n"
     "  mFocusedApp=ActivityRecord{c2e9e40 u0 app.lawnchair/.LawnchairLauncher t2}", "app.lawnchair"),
    ("  mCurrentFocus=null\n  mFocusedApp=ActivityRecord{c2 u0 com.pockethaven.roguelegend/com.unity3d.A t9}",
     "com.pockethaven.roguelegend"),
    ("  mCurrentFocus=null\n  mFocusedApp=null", ""),
])
def test_focused_package(dump, package):
    assert focused_package(dump) == package


def test_overlay_packages_finds_the_mumu_store_ad_only():
    from roguebot.device import overlay_packages
    dump = (Path(__file__).parent / "fixtures" / "dumpsys_windows_mumu_store_overlay.txt").read_text()
    # Hidden system overlays and the game itself are never listed.
    assert overlay_packages(dump) == ["com.mumu.store"]
    assert overlay_packages(dump.replace("mViewVisibility=0x0 mHaveFrame=true mObscured=false\n    mHasSurface=true isReadyForDisplay()=true mWindowRemovalAllowed=false\n  Window #5",
                                         "mViewVisibility=0x8 mHaveFrame=true mObscured=false\n    mHasSurface=false isReadyForDisplay()=false mWindowRemovalAllowed=false\n  Window #5")) == []


def test_screenshot_force_stops_an_overlay_ad_and_takes_a_new_frame(monkeypatch):
    import cv2
    import numpy as np
    dump = (Path(__file__).parent / "fixtures" / "dumpsys_windows_mumu_store_overlay.txt").read_text()
    png = cv2.imencode(".png", np.zeros((2560, 1440, 3), np.uint8))[1].tobytes()
    calls = []

    class Adb:
        def shell(self, cmd, encoding="utf-8", timeout=None):
            calls.append(cmd)
            if cmd == ["dumpsys", "window", "windows"]:
                return dump if not any(c[:2] == ["am", "force-stop"] for c in calls) else ""
            return png if cmd == "screencap -p" else ""

    monkeypatch.setattr("roguebot.device.time.sleep", lambda s: None)
    device = Device.__new__(Device)
    device._d, device._stop, device._scale = Adb(), None, 1
    device._thumb, device._active, device._overlay_check = None, 0.0, 0.0
    device.screenshot()
    assert ["am", "force-stop", "com.mumu.store"] in calls
    assert calls.count("screencap -p") == 2  # the frame with the ad is dropped
    device.screenshot()  # checked again only after OVERLAY_CHECK_INTERVAL
    assert calls.count(["dumpsys", "window", "windows"]) == 1


class FakeDevice:
    def __init__(self):
        self.taps = []

    def tap(self, x, y, settle=0):
        self.taps.append((x, y))


def speed_texts(speed):
    return [Text(f"» x{speed}", 80, 2410, 230, 2460)]


def _reset_speed_cycle(player):
    """What a new level does. x4, once seen, is kept."""
    player._speed_locked = False
    player._speed_cycle = []
    player._speed_pending = None
    player._speed_steps = 0


def test_speed_cycles_until_it_reads_x4():
    device = FakeDevice()
    player = Player(device, ocr=None)
    assert player._ensure_double_speed(speed_texts(1)) is True
    assert player._ensure_double_speed(speed_texts(2)) is True
    assert player._ensure_double_speed(speed_texts(4)) is False
    assert player._x4_available
    assert device.taps == [config.SPEED_BUTTON, config.SPEED_BUTTON]
    _reset_speed_cycle(player)
    assert player._ensure_double_speed(speed_texts(2)) is True  # x4 was seen; x2 is not the stop
    assert player._ensure_double_speed(speed_texts(4)) is False


def test_speed_settles_on_the_highest_label_when_x4_never_appears():
    device = FakeDevice()
    player = Player(device, ocr=None)
    assert player._ensure_double_speed(speed_texts(1)) is True
    assert player._ensure_double_speed(speed_texts(2)) is True
    assert player._ensure_double_speed(speed_texts(1)) is True  # the cycle came back; 1 is not the best
    assert player._ensure_double_speed(speed_texts(2)) is False
    assert not player._x4_available
    assert len(device.taps) == 3


def test_speed_locked_only_when_the_label_does_not_change():
    device = FakeDevice()
    player = Player(device, ocr=None)
    player._ensure_double_speed(speed_texts(1))
    assert player._ensure_double_speed(speed_texts(1)) is False  # the tap did nothing
    assert player._speed_locked
    assert player._ensure_double_speed(speed_texts(1)) is False
    assert device.taps == [config.SPEED_BUTTON]
    _reset_speed_cycle(player)  # next level tries again; a missing badge is not "not unlocked"
    assert player._ensure_double_speed(speed_texts(1)) is True
    assert len(device.taps) == 2


def test_speed_absent_does_nothing():
    device = FakeDevice()
    assert Player(device, ocr=None)._ensure_double_speed([]) is False
    assert device.taps == []


def test_build_request_always_plays_until_out_of_energy():
    assert build_request("elite", "stars", "3") == RunRequest(Mode.ELITE, 3, True)
    assert build_request("normal", "latest", "").repeat is True


@pytest.mark.parametrize("s, value", [("534,8k", 534800), ("3,4m", 3400000), ("339k", 339000), ("1045", 1045),
                                      ("62,9b", 62900000000), ("70.7K", 70700), ("Win:", None), ("x1", None),
                                      ("1,23b", 1230000000), ("261,5m", 261500000), ("9,8 m", 9800000), ("'mε", None)])
def test_parse_power(s, value):
    from roguebot.mode_screens import parse_power
    assert parse_power(s) == value


def test_pick_opponent_closest_not_stronger():
    from roguebot.mode_screens import Opponent, pick_opponent
    opponents = [Opponent(p, None) for p in (600, 100, 499, 500, 501)]
    assert pick_opponent(500, opponents).power == 500
    assert pick_opponent(50, opponents) is None  # all stronger: caller refreshes (if free) or takes the weakest


def test_routine_selection_migrates_old_settings_and_preserves_empty(tmp_path):
    from roguebot import settings
    from roguebot.request import ROUTINE_PARTS, selected_routine_parts

    path = tmp_path / "settings.json"
    settings.save({"full": True}, path)
    assert selected_routine_parts(settings.load(path).get("routine_parts")) == ROUTINE_PARTS
    assert selected_routine_parts("tower") == ROUTINE_PARTS
    settings.save({"routine_parts": ["dive", "unknown", "tower", "dive", {"bad": 1}]}, path)
    assert selected_routine_parts(settings.load(path)["routine_parts"]) == ("tower", "dive")
    settings.save({"routine_parts": []}, path)
    assert selected_routine_parts(settings.load(path)["routine_parts"]) == ()
    assert settings.load(path)["full"] is True


def test_build_request_full_routine():
    request = build_request("normal", "latest", "", full=True)
    assert request.full and request.repeat and not request.loop


def test_skill_choice_prefers_highest_rarity():
    from roguebot import labels
    from roguebot.mode_screens import parse_skill_choice
    from roguebot.vision import Text
    labels.set_language("en")
    try:
        texts = [Text("Select a Skill to learn!", 400, 560, 1040, 600),
                 Text("Common", 280, 740, 360, 770), Text("Epic", 280, 1050, 360, 1080),
                 Text("Mythic", 280, 1360, 360, 1390), Text("Epic", 280, 1660, 360, 1690),
                 Text("Learn Skills (0/2)", 700, 2130, 1080, 2170)]
        choice = parse_skill_choice(texts)
    finally:
        labels.set_language(None)
    assert [y for _, y in choice.cards] == [1465, 1155, 1765, 845]  # mythic, epic (top first), epic, common
    assert (choice.chosen, choice.needed) == (0, 2)


def test_device_raises_stopped_once_stop_is_set():
    import threading
    from roguebot.device import Device, Stopped
    d = Device.__new__(Device)  # no emulator: only the stop check is exercised
    d._stop = threading.Event()
    d._check_stop()
    d._stop.set()
    with pytest.raises(Stopped):
        d.tap(10, 10)
    with pytest.raises(Stopped):
        d.screenshot()


class _TapLog:
    def __init__(self):
        self.taps = []

    def tap(self, x, y, settle=0):
        self.taps.append((x, y))

    def foreground_package(self):
        return config.PACKAGE


def _start_with_frames(monkeypatch, frames):
    import numpy as np
    from roguebot import navigation
    monkeypatch.setattr(navigation, "START_RETAP_AFTER", 0)
    monkeypatch.setattr(navigation.time, "sleep", lambda s: None)
    nav = Navigator(_TapLog(), None)
    frames = iter(frames)
    black = np.zeros((2560, 1440, 3), np.uint8)
    nav._capture = lambda: (black, next(frames))
    return nav


START = Text("INICIO", 600, 2060, 716, 2120)
LOBBY = [START, Text("Patrulla", 650, 1900, 790, 1945)]
LOADING = [Text("Cargando...", 600, 1260, 840, 1320)]
IN_LEVEL = [Text("Toca para continuar", 500, 2320, 940, 2370)]


def test_start_tap_is_repeated_when_it_did_not_register(monkeypatch):
    nav = _start_with_frames(monkeypatch, [LOBBY, LOADING, IN_LEVEL])
    nav._press_start(START, Mode.NORMAL)
    assert nav.device.taps == [START.center, START.center]  # first tap + one retap; loading = registered


def test_start_tap_is_retried_at_most_twice(monkeypatch):
    from roguebot import navigation
    nav = _start_with_frames(monkeypatch, [LOBBY] * 5 + [IN_LEVEL])
    nav._press_start(START, Mode.NORMAL)
    assert len(nav.device.taps) == 1 + navigation.START_RETAPS


def test_jittering_taps_count_as_repeats():
    from roguebot.play import _same_tap
    from roguebot.screens import LevelScreen
    event = LevelScreen.EVENT
    assert _same_tap((event, (76, 1991)), (event, (78, 1990)))  # OCR jitter: still the same tap
    assert not _same_tap((event, (76, 1991)), (event, (500, 1991)))  # another option
    assert not _same_tap((event, (76, 1991)), (LevelScreen.SHOP, (76, 1991)))
    assert not _same_tap((event, (76, 1991)), None)


def test_energy_claim_closes_a_late_promo_and_reopens_the_energy_popup(monkeypatch, tmp_path):
    import numpy as np
    from roguebot import labels, navigation
    monkeypatch.setattr(navigation.time, "sleep", lambda s: None)
    monkeypatch.setattr(navigation, "DEBUG_DIR", tmp_path)
    labels.set_language("es")
    promo = [Text("Oferta limitada!", 600, 850, 840, 890), Text("Toca en cualquier lugar para cerrar", 440, 2440, 1000, 2480)]
    lobby = [Text("Patrulla", 650, 1900, 790, 1945), Text("APAGADO", 880, 2060, 990, 2095),
             Text("INICIO", 600, 2070, 716, 2115), Text("de Estrellas", 840, 1910, 960, 1945), Text("3/32", 820, 70, 890, 100)]
    popup = [Text("Comprar", 660, 745, 780, 785), Text("Intentos Restantes Hoy:", 330, 1255, 650, 1290),
             Text("0", 480, 1295, 500, 1330)]
    frames = iter([lobby, promo, lobby, popup, lobby])
    black = np.zeros((2560, 1440, 3), np.uint8)
    nav = Navigator(_TapLog(), None)
    nav._capture = lambda: (black, next(frames))
    try:
        assert nav.claim_free_energy() == 3
    finally:
        labels.set_language(None)
    energy_icon, close_text = config.ENERGY_ICON, (720, 2460)
    assert nav.device.taps == [energy_icon, close_text, energy_icon, config.ENERGY_POPUP_CLOSE]


def test_star_challenge_button_requires_the_row_above_start():
    """Bare "Challenge" is Wish Challenge / a Boss Rush banner. Star Challenge is the split
    "Star" + "Challenge" label just above Start, or the full "Desafío de Estrellas" phrase."""
    from roguebot.screens import star_challenge_button
    labels.set_language("en")
    start = Text("START", 524, 2046, 794, 2138)          # center (659, 2092)
    challenge = Text("Challenge", 813, 1900, 990, 1950)  # center (901, 1925), just above Start
    star = Text("i-Star", 821, 1856, 945, 1906)          # the line above "Challenge"
    boss = Text("Boss Rush", 1100, 980, 1380, 1060)
    banner = Text("Challenge", 560, 1180, 860, 1240)     # featured event, not this row
    wish = Text("Wish Challenge", 1180, 1400, 1420, 1460)
    try:
        texts = [Text("Patrol", 659, 1903, 775, 1943), start, star, challenge, boss, banner, wish]
        assert star_challenge_button(texts, start) is challenge
        assert star_challenge_button([start, challenge], start) is None  # "Start" contains "star" but sits below the row
        assert star_challenge_button([start, banner, boss, wish], start) is None  # no Star line in the row
        assert star_challenge_button([start, Text("Boss Rush", 813, 1900, 990, 1950)], start) is None
        one_box = Text("Star Challenge", 813, 1900, 990, 1950)
        assert star_challenge_button([start, one_box, banner], start) is one_box
    finally:
        labels.set_language(None)
    labels.set_language("es")
    inicio = Text("INICIO", 531, 2047, 785, 2135)
    estrellas = Text("de Estrellas", 813, 1912, 988, 1943)
    try:
        assert star_challenge_button([inicio, estrellas, Text("Boss Rush", 1100, 980, 1380, 1060)], inicio) is estrellas
    finally:
        labels.set_language(None)


def test_go_to_lobby_closes_quick_patrol_before_the_patrol_menu(monkeypatch):
    """The sheet's ✕ first. The Patrol menu's ✕ is still visible under it and does not close the sheet."""
    import numpy as np
    from roguebot import navigation
    monkeypatch.setattr(navigation.time, "sleep", lambda s: None)
    monkeypatch.setattr(navigation, "close_button", lambda img: (720, 2021))  # the menu ✕ (the one a score tie can pick)
    monkeypatch.setattr(navigation, "quick_patrol_close", lambda img, texts: (720, 1810) if any(
        "immediately" in t.norm for t in texts) else None)
    quick = [Text("Quick Patrol", 538, 716, 903, 793),
             Text("Immediately claim 2h's worth of rewards:", 275, 916, 1166, 970)]
    patrol = [Text("Patrol", 623, 414, 815, 482), Text("Patrol time: 01:28", 561, 1020, 961, 1072),
              Text("Quick Patrol", 315, 1740, 677, 1814), Text("Claim", 855, 1739, 1033, 1811)]
    lobby = [Text("Patrol", 659, 1903, 775, 1943), Text("OFF", 880, 2060, 990, 2095),
             Text("START", 524, 2046, 794, 2139), Text("Star", 850, 1856, 960, 1906),
             Text("Challenge", 813, 1900, 990, 1950)]
    frames = iter([quick, patrol, lobby])
    nav = Navigator(_TapLog(), None)
    nav._capture = lambda: (np.zeros((2560, 1440, 3), np.uint8), next(frames))
    labels.set_language("en")
    try:
        nav.go_to_lobby()
    finally:
        labels.set_language(None)
    assert nav.device.taps == [(720, 1810), (720, 2021)]


def test_go_to_lobby_does_not_tap_the_patrol_close_while_quick_patrol_is_open(monkeypatch):
    import numpy as np
    from roguebot import navigation
    monkeypatch.setattr(navigation.time, "sleep", lambda s: None)
    monkeypatch.setattr(navigation, "close_button", lambda img: (720, 2021))
    monkeypatch.setattr(navigation, "quick_patrol_close", lambda img, texts: None)  # sheet ✕ not lit yet
    quick = [Text("Quick Patrol", 538, 716, 903, 793),
             Text("Immediately claim 2h's worth of rewards:", 275, 916, 1166, 970)]
    patrol = [Text("Patrol", 623, 414, 815, 482), Text("Quick Patrol", 315, 1740, 677, 1814),
              Text("Claim", 855, 1739, 1033, 1811)]
    lobby = [Text("Patrol", 659, 1903, 775, 1943), Text("OFF", 880, 2060, 990, 2095),
             Text("START", 524, 2046, 794, 2139)]
    frames = iter([quick, quick, patrol, lobby])
    nav = Navigator(_TapLog(), None)
    nav._capture = lambda: (np.zeros((2560, 1440, 3), np.uint8), next(frames))
    labels.set_language("en")
    try:
        nav.go_to_lobby()
    finally:
        labels.set_language(None)
    assert nav.device.taps == [(720, 2021)]  # only once Quick Patrol's title is gone


def test_go_to_lobby_prefers_the_back_arrow_over_the_footer(monkeypatch):
    """On mode screens the footer tab spot is their Challenge button: never tap it while a back arrow shows."""
    import numpy as np
    from roguebot import navigation
    monkeypatch.setattr(navigation.time, "sleep", lambda s: None)
    monkeypatch.setattr(navigation, "footer_visible", lambda img: True)  # e.g. a transition frame
    monkeypatch.setattr(navigation, "back_arrow", lambda img: (120, 2447))
    monkeypatch.setattr(navigation, "close_button", lambda img: None)
    lobby = [Text("Patrulla", 650, 1900, 790, 1945), Text("APAGADO", 880, 2060, 990, 2095),
             Text("INICIO", 600, 2070, 716, 2115), Text("de Estrellas", 840, 1910, 960, 1945)]
    tower = [Text("Tower of Heroes 16", 560, 245, 880, 290), Text("Challenge", 620, 2395, 820, 2440)]
    frames = iter([tower, lobby])
    nav = Navigator(_TapLog(), None)
    nav._capture = lambda: (np.zeros((2560, 1440, 3), np.uint8), next(frames))
    nav.go_to_lobby()
    assert nav.device.taps == [(120, 2447)]


def test_detect_language_retries_when_the_game_leaves_the_lobby(monkeypatch):
    """After the daily reset the game once opened the Fishing event right after the lobby showed."""
    import numpy as np
    from roguebot import labels, navigation
    monkeypatch.setattr(navigation.time, "sleep", lambda s: None)
    monkeypatch.setattr(navigation, "back_arrow", lambda img: (120, 2447))
    monkeypatch.setattr(navigation, "close_button", lambda img: None)
    lobby = [Text("Patrulla", 650, 1900, 790, 1945), Text("APAGADO", 880, 2060, 990, 2095),
             Text("INICIO", 600, 2070, 716, 2115), Text("de Estrellas", 840, 1910, 960, 1945)]
    event = [Text("Evento de Pesca", 60, 60, 370, 100), Text("Viaje de Pesca", 540, 1660, 900, 1710)]
    frames = iter([lobby, event, event, lobby, lobby])
    nav = Navigator(_TapLog(), None)
    nav._capture = lambda: (np.zeros((2560, 1440, 3), np.uint8), next(frames))
    try:
        assert nav.detect_language() == "es"
    finally:
        labels.set_language(None)
    assert nav.device.taps == [(120, 2447)]  # left the event through its back arrow


def test_build_request_keep_running_and_full_routine_are_independent():
    request = build_request("normal", "latest", "", loop=True)
    assert request.loop and not request.full and request.repeat  # keep running levels only
    assert build_request("normal", "latest", "", loop=True, full=True).full


def test_build_request_last_beaten_ignores_level():
    request = build_request("elite", "beaten", "")
    assert request == RunRequest(Mode.ELITE, None, repeat=True, last_beaten=True)
    assert not build_request("normal", "latest", "").last_beaten
    assert not build_request("normal", "stars", "4").last_beaten


def _lobby_nav(monkeypatch, title):
    import numpy as np
    from roguebot import labels, navigation
    monkeypatch.setattr(navigation.time, "sleep", lambda s: None)
    labels.set_language("es")
    lobby = [Text("Patrulla", 650, 1900, 790, 1945), Text("APAGADO", 880, 2060, 990, 2095),
             Text("INICIO", 600, 2070, 716, 2115), Text("de Estrellas", 840, 1910, 960, 1945),
             Text(title, 480, 560, 960, 600)]
    nav = Navigator(_TapLog(), None)
    nav._capture = lambda: (np.zeros((2560, 1440, 3), np.uint8), lobby)
    nav.device.screenshot = lambda: np.zeros((2560, 1440, 3), np.uint8)
    return nav


def test_last_beaten_is_the_level_before_the_lobby_level(monkeypatch):
    nav = _lobby_nav(monkeypatch, "13. Bosque Embrujado II")
    started = []
    monkeypatch.setattr(nav, "start_star_challenge", lambda mode, level: started.append((mode, level)))
    try:
        assert nav.start_last_beaten(Mode.NORMAL) == 12
    finally:
        labels.set_language(None)
    assert started == [(Mode.NORMAL, 12)]


def test_last_beaten_fails_on_level_one(monkeypatch, tmp_path):
    from roguebot import navigation
    monkeypatch.setattr(navigation, "DEBUG_DIR", tmp_path)
    nav = _lobby_nav(monkeypatch, "1. Bosque")
    try:
        with pytest.raises(navigation.LevelUnavailable, match="No beaten"):
            nav.start_last_beaten(Mode.NORMAL)
    finally:
        labels.set_language(None)


def test_go_to_lobby_closes_a_long_popup_chain(monkeypatch):
    """Unlocking a new chapter chained 6+ popups (album, events...) after the victory."""
    import numpy as np
    from roguebot import navigation
    monkeypatch.setattr(navigation.time, "sleep", lambda s: None)
    monkeypatch.setattr(navigation, "close_button", lambda img: None)
    lobby = [Text("Patrulla", 650, 1900, 790, 1945), Text("APAGADO", 880, 2060, 990, 2095),
             Text("INICIO", 600, 2070, 716, 2115), Text("de Estrellas", 840, 1910, 960, 1945)]
    popup = lobby + [Text("Toca en cualquier lugar para cerrar", 440, 2340, 1000, 2380)]
    frames = iter([popup] * 10 + [lobby])
    nav = Navigator(_TapLog(), None)
    nav._capture = lambda: (np.zeros((2560, 1440, 3), np.uint8), next(frames))
    nav.go_to_lobby()
    assert len(nav.device.taps) == 10



def test_go_to_lobby_follows_the_tutorial_hand(monkeypatch):
    """A forced tutorial hand (new Album button) made every routine tap do nothing for a whole run."""
    import numpy as np
    from roguebot import navigation
    monkeypatch.setattr(navigation.time, "sleep", lambda s: None)
    monkeypatch.setattr(navigation, "close_button", lambda img: None)
    hands = iter([(1377, 285), None, None])
    monkeypatch.setattr(navigation, "tutorial_hand", lambda img: next(hands))
    monkeypatch.setattr(navigation, "back_arrow", lambda img: (120, 2447))
    lobby = [Text("Patrulla", 650, 1900, 790, 1945), Text("APAGADO", 880, 2060, 990, 2095),
             Text("INICIO", 600, 2070, 716, 2115), Text("de Estrellas", 840, 1910, 960, 1945)]
    album = [Text("Completa todos los conjuntos para elegir:", 400, 530, 1040, 575)]
    frames = iter([lobby, album, lobby])
    nav = Navigator(_TapLog(), None)
    nav._capture = lambda: (np.zeros((2560, 1440, 3), np.uint8), next(frames))
    nav.go_to_lobby()
    assert nav.device.taps == [(1377, 285), (120, 2447)]  # the hand's button, then back out of the album


def test_energy_claim_rereads_while_videos_are_left_without_a_button(monkeypatch, tmp_path):
    """Live: after one video the bot stopped ("No free energy left") with video chances still left."""
    import numpy as np
    from roguebot import navigation
    from roguebot.screens import EnergyOffers
    monkeypatch.setattr(navigation.time, "sleep", lambda s: None)
    monkeypatch.setattr(navigation, "DEBUG_DIR", tmp_path)
    offers = iter([EnergyOffers(None, None, 2), EnergyOffers(None, (480, 1450), 2), EnergyOffers(None, None, 0)])
    monkeypatch.setattr(navigation, "parse_energy_popup", lambda img, texts: next(offers))
    lobby = [Text("Patrulla", 650, 1900, 790, 1945), Text("APAGADO", 880, 2060, 990, 2095),
             Text("INICIO", 600, 2070, 716, 2115), Text("de Estrellas", 840, 1910, 960, 1945), Text("20/32", 820, 70, 890, 100)]
    nav = Navigator(_TapLog(), None, ads=True)
    nav._capture = lambda: (np.zeros((2560, 1440, 3), np.uint8), lobby)
    labels.set_language("es")
    try:
        assert nav.claim_free_energy() == 20
    finally:
        labels.set_language(None)
    assert nav.device.taps == [config.ENERGY_ICON, (480, 1450), config.ENERGY_POPUP_CLOSE]  # waited, then the video
    assert len(list(tmp_path.glob("energy_cooldown_*.png"))) == 1


def test_energy_claim_gives_up_after_rereads(monkeypatch, tmp_path):
    import numpy as np
    from roguebot import navigation
    from roguebot.screens import EnergyOffers
    monkeypatch.setattr(navigation.time, "sleep", lambda s: None)
    monkeypatch.setattr(navigation, "DEBUG_DIR", tmp_path)
    monkeypatch.setattr(navigation, "parse_energy_popup", lambda img, texts: EnergyOffers(None, None, 2))
    lobby = [Text("Patrulla", 650, 1900, 790, 1945), Text("APAGADO", 880, 2060, 990, 2095),
             Text("INICIO", 600, 2070, 716, 2115), Text("de Estrellas", 840, 1910, 960, 1945), Text("3/32", 820, 70, 890, 100)]
    nav = Navigator(_TapLog(), None, ads=True)  # rereads wait for a video: only with ads
    nav._capture = lambda: (np.zeros((2560, 1440, 3), np.uint8), lobby)
    labels.set_language("es")
    try:
        assert nav.claim_free_energy() == 3
    finally:
        labels.set_language(None)
    assert nav.device.taps == [config.ENERGY_ICON, config.ENERGY_POPUP_CLOSE]
    assert len(list(tmp_path.glob("energy_none_*.png"))) == 1  # the popup is kept to diagnose missed videos


def _resume_nav(monkeypatch, frames):
    import numpy as np
    from roguebot import navigation
    monkeypatch.setattr(navigation.time, "sleep", lambda s: None)
    monkeypatch.setattr(navigation, "close_button", lambda img: None)
    monkeypatch.setattr(navigation, "DEBUG_DIR", __import__("pathlib").Path(__import__("tempfile").mkdtemp()))
    nav = Navigator(_TapLog(), None)
    frames = iter(frames)
    nav._capture = lambda: (np.zeros((2560, 1440, 3), np.uint8), next(frames))
    return nav


RESUME = [Text("Continue Adventure?", 520, 875, 920, 920), Text("You have an ongoing", 520, 1140, 920, 1190),
          Text("Abandon", 470, 1395, 630, 1440), Text("OK", 860, 1395, 920, 1440)]
EN_LOBBY = [Text("Patrol", 650, 1900, 790, 1945), Text("OFF", 900, 2060, 970, 2095),
            Text("START", 600, 2070, 716, 2115), Text("Challenge", 840, 1910, 960, 1945)]


@pytest.mark.parametrize("recovers", [True, False])
def test_star_navigation_after_dive_verifies_the_list_mode_before_search(monkeypatch, recovers):
    from roguebot import navigation

    star = Text("Star Challenge", 810, 1900, 970, 1945)
    normal = [*EN_LOBBY[:3], star]
    elite = [normal[0], Text("ON", 900, 2060, 970, 2095), Text("READY", 600, 2070, 716, 2115), star]
    title = Text("Star Challenge", 510, 180, 925, 240)
    rewards = Text("Rewards", 1240, 2440, 1410, 2490)
    wrong = [title, rewards, Text("53. Elysium (Elite) XIV", 48, 1128, 510, 1170),
             Text("READY", 640, 1530, 800, 1570), Text("54. Ancient Waterway (Elite) XIV", 48, 1500, 720, 1540)]
    target = _card(66, 3, 950)
    right = [title, rewards, target.header, Text("START", 640, 930, 800, 970)]
    modes = [Text("Dungeon Dive", 200, 700, 480, 750)]
    nav = _resume_nav(monkeypatch, [modes, elite, normal, wrong, wrong, normal, right if recovers else wrong])
    menu_back = (120, 2447)
    monkeypatch.setattr(navigation, "back_arrow", lambda img: menu_back)
    expected_taps = [menu_back, config.ELITE_TOGGLE, star.center, config.LIST_BACK, star.center]
    searches, starts = [], []

    def search(level):
        assert nav.device.taps == expected_taps
        searches.append(level)
        return target

    nav._scroll_to = search
    nav._press_start = lambda button, mode: starts.append((button, mode))
    labels.set_language("en")
    try:
        if recovers:
            nav.start_star_challenge(Mode.NORMAL, 66)
        else:
            with pytest.raises(navigation.LevelUnavailable, match="Expected normal Star Challenge list, observed elite"):
                nav.start_star_challenge(Mode.NORMAL, 66)
    finally:
        labels.set_language(None)
    assert nav.device.taps == expected_taps
    assert searches == ([66] if recovers else [])
    assert starts == ([(target.button, Mode.NORMAL)] if recovers else [])


def test_go_to_lobby_claims_english_daily_rewards_or_closes_it(monkeypatch):
    from roguebot import navigation
    popup = [Text("Daily Rewards", 420, 700, 1020, 760), Text("Claim Rewards", 500, 1100, 940, 1180),
             Text("Enter Code", 470, 1300, 970, 1380)]
    nav = _resume_nav(monkeypatch, [popup, popup, EN_LOBBY])
    monkeypatch.setattr(navigation, "close_button", lambda img: (720, 1600))
    labels.set_language("en")
    try:
        nav.go_to_lobby()
    finally:
        labels.set_language(None)
    assert (720, 1140) not in nav.device.taps  # Claim Rewards opens the browser; the daily part does that
    assert (720, 1340) not in nav.device.taps  # Enter Code
    assert (720, 1600) in nav.device.taps  # the ✕, so the lobby can be read


def test_go_to_lobby_resumes_an_interrupted_level(monkeypatch):
    nav = _resume_nav(monkeypatch, [RESUME, EN_LOBBY])
    played = []
    nav.resume_level = lambda: played.append("level")
    labels.set_language("en")
    try:
        nav.go_to_lobby()
    finally:
        labels.set_language(None)
    assert nav.device.taps == [(890, 1417)] and played == ["level"]  # OK (resume), never Abandon


def test_go_to_lobby_plays_out_a_level_left_on_screen(monkeypatch):
    nav = _resume_nav(monkeypatch, [[], EN_LOBBY])
    monkeypatch.setattr(Navigator, "_on_board", staticmethod(lambda img, texts: not texts))
    played = []
    nav.resume_level = lambda: played.append("level")
    labels.set_language("en")
    try:
        nav.go_to_lobby()
    finally:
        labels.set_language(None)
    assert played == ["level"] and nav.device.taps == []


def test_go_to_lobby_without_a_player_stops_at_the_resume_prompt(monkeypatch):
    nav = _resume_nav(monkeypatch, [RESUME])
    labels.set_language("en")
    try:
        with pytest.raises(NavigationError, match="interrupted level"):
            nav.go_to_lobby()
    finally:
        labels.set_language(None)
    assert nav.device.taps == []


def test_star_list_waits_until_the_target_card_stops_moving(monkeypatch):
    """Live: the START tap landed while the list was still gliding, and the level never started."""
    import numpy as np
    from roguebot import navigation
    from roguebot.screens import Card
    monkeypatch.setattr(navigation.time, "sleep", lambda s: None)

    def card(y):
        return [Card(10, Text("10. Runelight Caverns", 100, y - 400, 460, y - 360), Text("START", 640, y - 20, 800, y + 20))]
    frames = iter([card(1700), card(1571), card(1571)])
    monkeypatch.setattr(navigation, "parse_star_list", lambda img, texts, ocr: next(frames))
    nav = Navigator(_TapLog(), None)
    nav._capture = lambda: (np.zeros((2560, 1440, 3), np.uint8), [])
    target = nav._scroll_to(10)
    assert target.button.center == (720, 1571)  # the settled position, not the first (moving) one


def test_go_to_lobby_stops_with_an_error_when_the_game_needs_an_update(monkeypatch):
    from roguebot.emulator import EmulatorError
    nav = _resume_nav(monkeypatch, [[Text("Nueva Actualización", 520, 900, 920, 950), Text("ACTUALIZAR", 600, 1360, 840, 1410)]])
    labels.set_language(None)  # before the language is known
    with pytest.raises(EmulatorError) as e:
        nav.go_to_lobby()
    assert e.value.key == "err_game_update" and nav.device.taps == []  # never taps ACTUALIZAR itself


def test_repeated_taps_need_time_too_before_giving_up(monkeypatch):
    """Taps are fast now: a slow screen change must not look stuck after 6 quick taps."""
    import numpy as np
    from roguebot import play
    from roguebot.screens import LevelScreen, LevelState
    clock = iter(range(0, 1000))
    monkeypatch.setattr(play.time, "monotonic", lambda: next(clock) * 0.2)  # 0.2 s per tick
    monkeypatch.setattr(play.time, "sleep", lambda s: None)
    states = iter([LevelState(LevelScreen.CONTINUE, (720, 2380))] * 9 + [LevelState(LevelScreen.VICTORY, (720, 2300))])
    monkeypatch.setattr(play, "classify_level_screen", lambda img, texts, *args, **kwargs: next(states))

    class Dev:
        taps = []

        def screenshot(self):
            return np.zeros((10, 10, 3), np.uint8)

        def tap(self, x, y, settle=0):
            Dev.taps.append((x, y))

    class NoOcr:
        def read(self, img):
            return []
    player = play.Player(Dev(), NoOcr())
    assert player.play_level() is LevelScreen.VICTORY  # 9 quick repeats (< 10 s): not stuck


def test_elite_cost_waits_for_the_new_cost_before_pressing_again(monkeypatch):
    """A stale frame (still x5) right after "+" must not lead to a second "+" (15 instead of 10)."""
    import numpy as np
    from roguebot import navigation
    monkeypatch.setattr(navigation.time, "sleep", lambda s: None)

    def dialog(cost):
        return [Text("Modo Élite", 560, 600, 880, 650), Text("INICIO", 600, 1880, 840, 1930),
                Text(f"x{cost}", 690, 1960, 750, 2000), Text("12/32", 820, 70, 890, 100)]
    frames = iter([dialog(5), dialog(5), dialog(10)])  # first read, stale frame after "+", updated
    nav = Navigator(_TapLog(), None, elite_cost=15)  # the old "always the max" target, with energy 12 -> 10
    nav._capture = lambda: (np.zeros((2560, 1440, 3), np.uint8), next(frames))
    labels.set_language("es")
    try:
        nav._set_elite_cost()
    finally:
        labels.set_language(None)
    assert nav.device.taps == [config.ELITE_COST_PLUS]  # one "+" only: 5 -> 10 (energy 12)


def test_build_request_pending_stars():
    r = build_request("normal", "pending", "", mumu_folder="C:/MuMu")
    assert r.pending_stars and r.last_beaten and r.level is None and r.mumu_folder == "C:/MuMu"
    assert not build_request("normal", "beaten", "").pending_stars
    assert build_request("normal", "stars", "4", loop=True, mumu_folder="X").mumu_folder == "X"


def _star_nav(monkeypatch, pages):
    import numpy as np
    from roguebot import navigation
    monkeypatch.setattr(navigation.time, "sleep", lambda s: None)
    pages = iter(pages)
    monkeypatch.setattr(navigation, "parse_star_list", lambda img, texts, ocr: next(pages))
    nav = Navigator(_TapLog(), None)
    nav._capture = lambda: (np.zeros((2560, 1440, 3), np.uint8), [])
    nav._open_star_list = lambda mode: None
    nav.drags, nav.started = [], []
    nav._drag_list = lambda delta: nav.drags.append(delta)
    nav._press_start = lambda button, mode: nav.started.append(button.center)
    return nav


def _card(n, stars, y, known=True):
    from roguebot.screens import Card
    return Card(n, Text(f"{n}. Level", 100, y - 400, 460, y - 360), Text("INICIO", 640, y - 20, 800, y + 20),
                stars, known)


def test_pending_stars_plays_the_clipped_card_above_a_complete_last_beaten(monkeypatch):
    """Level 50 (last beaten) has 3 stars. Level 49 is cut off at the top and still misses one.
    The scan must start 49, not scroll away and fall through to 50."""
    from roguebot import navigation
    from roguebot.screens import Mode
    page = [_card(50, 3, 1400)]
    nav = _star_nav(monkeypatch, [page, page])
    clip = _card(49, 2, 520)
    monkeypatch.setattr(navigation, "clipped_star_card", lambda img, texts, cards: clip)
    assert nav.start_pending_stars(Mode.NORMAL) == 49
    assert nav.started == [clip.button.center]
    assert nav.drags == []


def test_pending_stars_plays_a_level_missing_stars(monkeypatch):
    from roguebot.screens import Mode
    page = [_card(12, 2, 1080), _card(13, 3, 1650)]
    nav = _star_nav(monkeypatch, [page, page])  # seen twice in place, like a settled scroll-to
    assert nav.start_pending_stars(Mode.NORMAL) == 12
    assert nav.started == [(720, 1080)] and nav.drags == []


def test_missing_stars_scrolls_past_the_opened_last_beaten_card(monkeypatch):
    """The list opens on level 50 with 3 stars. Level 49, above it, misses one.
    The hunt must scroll. It must not start 50."""
    from roguebot.screens import Card, Mode
    locked = _card(51, 3, 1967)
    locked = Card(locked.number, locked.header, None, 3, True)  # not yet beaten: no Start
    opened = [_card(50, 3, 1400), locked]
    found = [_card(49, 2, 1080), _card(50, 3, 1650)]
    nav = _star_nav(monkeypatch, [opened, found, found])
    assert nav.start_pending_stars(Mode.NORMAL) == 49
    assert nav.drags and all(d < 0 for d in nav.drags)
    assert nav.started == [found[0].button.center]


def test_missing_stars_does_not_treat_an_unread_star_row_as_a_miss(monkeypatch):
    """A header whose stars were not read used to count as 0/3, so the opened last
    beaten level was started and the list never scrolled."""
    from roguebot.screens import Mode
    unread = [_card(50, 0, 1400, known=False)]
    found = [_card(49, 1, 1080)]
    nav = _star_nav(monkeypatch, [unread, found, found])
    assert nav.start_pending_stars(Mode.NORMAL) == 49
    assert nav.drags  # scrolled away from the unreadable 50
    assert nav.started == [found[0].button.center]


def test_missing_stars_keeps_scrolling_until_an_incomplete_card_or_level_1(monkeypatch):
    """Several full pages of 3-star cards, then one miss. Every page before it is scrolled."""
    from roguebot.screens import Mode
    pages = [[_card(50 - i, 3, 1080), _card(51 - i, 3, 1650)] for i in range(4)]
    hit = [_card(40, 2, 1080), _card(41, 3, 1650)]
    nav = _star_nav(monkeypatch, pages + [hit, hit])
    assert nav.start_pending_stars(Mode.NORMAL) == 40
    assert len(nav.drags) == 4
    assert all(d == -min(config.CARD_PITCH, config.MAX_DRAG) for d in nav.drags)


def test_pending_stars_scrolls_up_then_gives_up_at_level_1(monkeypatch):
    from roguebot.screens import Mode
    nav = _star_nav(monkeypatch, [[_card(12, 3, 1080), _card(13, 3, 1650)], [_card(1, 3, 600), _card(2, 3, 1170)]])
    assert nav.start_pending_stars(Mode.NORMAL) is None
    assert nav.started == [] and len(nav.drags) == 1 and nav.drags[0] < 0  # dragged towards lower levels


def _level_page(start, y0=700):
    return [_card(start + i, 3, y0 + i * config.CARD_PITCH) for i in range(3)]


def test_scroll_to_keeps_going_until_a_far_level_is_visible(monkeypatch):
    """The list opens near the end. A target many cards above used to die after 15 short scrolls."""
    pages = [_level_page(50 - 2 * i) for i in range(22)]  # 50, 48, ... then 8, and one settled frame
    pages.append(_level_page(8))
    nav = _star_nav(monkeypatch, pages)
    card = nav._scroll_to(8)
    assert card.number == 8
    assert len(nav.drags) > 15  # the old limit, which stopped the cycle with the level still off screen


def test_scroll_to_retries_a_drag_that_does_not_move_then_stops(monkeypatch):
    """Stuck at the top of the list (target is not above the page): that really is the end."""
    from roguebot.navigation import SCROLL_STUCK_TRIES, LevelUnavailable
    stuck = [_card(1, 3, 600), _card(2, 3, 1170)]
    nav = _star_nav(monkeypatch, [stuck] * 6)
    with pytest.raises(LevelUnavailable, match="not found"):
        nav._scroll_to(8)
    assert len(nav.drags) == SCROLL_STUCK_TRIES


def test_scroll_to_does_not_end_while_the_target_is_still_above_the_page(monkeypatch):
    """Same frame at the high end is not "list ends at Y" when the target is still further up."""
    from roguebot.navigation import MAX_SCROLLS, NavigationError
    stuck = [_card(40, 3, 1080), _card(41, 3, 1650)]
    nav = _star_nav(monkeypatch, [stuck] * (MAX_SCROLLS + 2))
    with pytest.raises(NavigationError, match="not reached"):
        nav._scroll_to(8)
    assert len(nav.drags) == MAX_SCROLLS
    assert all(delta == -config.MAX_DRAG for delta in nav.drags)


def test_scroll_to_retries_once_when_the_list_does_not_move(monkeypatch):
    high = [_card(40, 3, 1080), _card(41, 3, 1650)]
    target = [_card(8, 3, 1080)]
    nav = _star_nav(monkeypatch, [high, high, target, target])
    assert nav._scroll_to(8).number == 8
    assert len(nav.drags) == 2  # the drag that did nothing is tried again, then the card is there


def test_pending_stars_retries_a_scroll_that_does_not_move(monkeypatch):
    from roguebot.screens import Mode
    high = [_card(12, 3, 1080), _card(13, 3, 1650)]
    low = [_card(4, 1, 1080), _card(5, 3, 1650)]
    nav = _star_nav(monkeypatch, [high, high, low, low])
    assert nav.start_pending_stars(Mode.NORMAL) == 4
    step = -min(config.CARD_PITCH, config.MAX_DRAG)
    assert nav.drags == [step, step]


def test_missing_stars_does_not_start_on_one_zero_read(monkeypatch):
    """A single 0/3 (the cream-body misread) must not start the level, even after it settles once."""
    from roguebot.screens import Mode
    zero = [_card(51, 0, 1400)]
    done = [_card(1, 3, 600)]
    nav = _star_nav(monkeypatch, [zero, zero, done])
    assert nav.start_pending_stars(Mode.NORMAL) is None
    assert nav.started == []


def test_missing_stars_starts_a_zero_only_after_three_agreeing_reads(monkeypatch):
    from roguebot.screens import Mode
    zero = [_card(51, 0, 1400)]
    nav = _star_nav(monkeypatch, [zero, zero, zero])
    assert nav.start_pending_stars(Mode.NORMAL) == 51
    assert nav.started == [zero[0].button.center]


def test_missing_stars_drops_a_zero_that_rereads_as_three(monkeypatch):
    """The log line is the first sighting. The fresh screenshot says 3/3, so the level is not started."""
    from roguebot.screens import Mode
    bad = [_card(51, 0, 1400)]
    good = [_card(51, 3, 1400)]
    done = [_card(1, 3, 600)]
    nav = _star_nav(monkeypatch, [bad, good, done])
    assert nav.start_pending_stars(Mode.NORMAL) is None
    assert nav.started == []
    assert nav.drags  # scrolled on, it did not tap level 51


def test_pause_blocks_until_resume_and_stop_still_ends_the_run():
    import threading
    import time
    from roguebot.device import Stopped, wait_while_paused
    pause, stop = threading.Event(), threading.Event()
    pause.set()

    def resume():
        time.sleep(0.35)
        pause.clear()
    threading.Thread(target=resume).start()
    t0 = time.monotonic()
    assert wait_while_paused(pause, stop) is True
    assert time.monotonic() - t0 >= 0.3
    assert wait_while_paused(pause, stop) is False  # already resumed: not a wait

    pause.set()

    def stopper():
        time.sleep(0.2)
        stop.set()
    threading.Thread(target=stopper).start()
    with pytest.raises(Stopped):
        wait_while_paused(pause, stop)


def test_version():
    import roguebot
    assert roguebot.__version__ == "2.0.11"


def test_next_farm_level_advances_on_a_win_and_falls_back_on_a_loss():
    from roguebot.__main__ import next_farm_level
    assert next_farm_level(79, won=True, lobby_level=80, replaying=None) is None  # new unlock, lobby start
    assert next_farm_level(80, won=False, lobby_level=80, replaying=None) == 79  # fail 80 → run 79
    assert next_farm_level(38, won=False, lobby_level=80, replaying=None) == 79  # stale low read
    assert next_farm_level(79, won=False, lobby_level=80, replaying=79) == 79  # already on the fallback
    assert next_farm_level(79, won=True, lobby_level=80, replaying=79) is None  # win the fallback, try 80
    assert next_farm_level(1, won=False, lobby_level=1, replaying=None) is None


def test_refresh_keeps_coins_for_a_wanted_skill():
    from roguebot.play import refresh_leaves_a_buy
    assert refresh_leaves_a_buy(55, 10, [48]) is False  # 45 left cannot buy the 48 already affordable
    assert refresh_leaves_a_buy(100, 10, [95]) is False  # 90 left cannot buy the 95
    assert refresh_leaves_a_buy(120, 10, [95]) is True  # 110 still buys it (the caller buys first anyway)
    assert refresh_leaves_a_buy(100, 10, [190]) is True  # 190 is not affordable; 90 can buy a cheap roll
    assert refresh_leaves_a_buy(50, 10, []) is False  # 40 left is under the cheap-skill floor
    assert refresh_leaves_a_buy(100, 10, []) is True
    assert refresh_leaves_a_buy(20, 0, []) is True  # free refresh


def test_elite_spend_uses_the_chosen_tier_or_the_next_lower_one():
    from roguebot.navigation import elite_spend
    assert elite_spend(5, 30) == 5  # default: more runs, not the max
    assert elite_spend(15, 30) == 15
    assert elite_spend(15, 12) == 10  # cannot pay 15
    assert elite_spend(10, 7) == 5
    assert elite_spend(5, 4) is None
    assert elite_spend(99, 12) == 5  # unknown choice falls back to the default tier


def test_lobby_level_title_ignores_a_side_column_number():
    from roguebot.screens import lobby_level_title
    start = Text("INICIO", 600, 2080, 840, 2160)
    side = Text("38. Evento", 20, 700, 220, 760)  # center x ~120, outside the title column
    title = Text("76. Bosque", 480, 780, 980, 860)
    assert lobby_level_title([side, title, start], start) == "76. Bosque"


def test_wise_monk_spins_twice_and_does_not_leave_for_hp(monkeypatch):
    from roguebot import play
    clock = [0.0]
    monkeypatch.setattr(play.time, "monotonic", lambda: clock[0])
    player = play.Player(None, None)
    labels.set_language("es")
    banner = Text("Monje Sabio", 400, 180, 900, 240)
    spin = [banner, Text("GIRAR", 600, 2240, 840, 2320), Text("39% de HP", 200, 80, 400, 120)]
    gone = [banner, Text("39% de HP", 200, 80, 400, 120)]
    leave = [banner, Text("Salir", 600, 2240, 840, 2320), Text("39% de HP", 200, 80, 400, 120)]
    assert player._monk_tap(spin) == (720, 2280)
    clock[0] = 0.4
    assert player._monk_tap(gone) is None  # the wheel is spinning; the claim has not been seen
    assert player._monk_spins == 0  # the button leaving does not count the spin, and HP does not end it
    assert player._monk_tap(leave) is None  # not two claims yet
    clock[0] = 0.4 + config.MONK_LEAVE_WAIT
    assert player._monk_tap(leave) == (720, 2280)  # the button never came back
    labels.set_language(None)


def test_wise_monk_does_not_count_a_spin_until_its_reward_is_claimed(monkeypatch):
    """The button still being there is a missed tap, not a finished spin.

    The hang logged 'spin 1/2 done' and 'spin 2/2' in the same breath, with no claim
    between them, then sat on the wheel: both spins were already counted, so the
    handler returned no tap while Leave was not up.
    """
    from roguebot import play
    clock = [0.0]
    monkeypatch.setattr(play.time, "monotonic", lambda: clock[0])
    player = play.Player(None, None)
    banner = Text("Wise Monk", 400, 180, 900, 240)
    spin = [banner, Text("SPIN", 600, 2240, 840, 2320)]
    claim = [banner, Text("You Received", 400, 900, 1040, 980),
             Text("Tap anywhere to claim", 360, 2400, 1080, 2460)]
    leave = [banner, Text("Leave", 600, 2240, 840, 2320)]
    labels.set_language("en")
    try:
        assert player._monk_tap(spin) == (720, 2280)
        clock[0] = config.MONK_SPIN_SETTLE
        assert player._monk_tap(spin) == (720, 2280)  # same spin again; it was not claimed
        assert player._monk_spins == 0
        clock[0] = config.MONK_SPIN_SETTLE * 2
        assert player._monk_tap(spin) is None  # already retried once; still waiting for the reward
        assert player._monk_spins == 0
        assert player._monk_tap(claim) == (720, 2430) and player._monk_spins == 1
        assert player._monk_tap(spin) == (720, 2280)  # spin 2 starts only after that claim
        assert player._monk_tap(claim) == (720, 2430) and player._monk_spins == 2
        assert player._monk_tap(leave) == (720, 2280)
    finally:
        labels.set_language(None)


def test_wise_monk_claims_the_reward_after_each_spin(monkeypatch):
    """Each spin ends on "Tap anywhere to claim". Dismiss it, spin again, dismiss, then leave."""
    from roguebot import play
    clock = [0.0]
    monkeypatch.setattr(play.time, "monotonic", lambda: clock[0])
    player = play.Player(None, None)
    labels.set_language("en")
    banner = Text("Wise Monk", 400, 180, 900, 240)
    spin = [banner, Text("SPIN", 600, 2240, 840, 2320)]
    claim = [banner, Text("You Received", 400, 900, 1040, 980),
             Text("Tap anywhere to claim", 360, 2400, 1080, 2460)]
    leave = [banner, Text("Leave", 600, 2240, 840, 2320)]
    try:
        assert player._monk_tap(spin) == (720, 2280)
        assert player._monk_tap(claim) == (720, 2430) and player._monk_spins == 1
        assert player._monk_tap(spin) == (720, 2280)
        assert player._monk_tap(claim) == (720, 2430) and player._monk_spins == 2
        assert player._monk_tap(leave) == (720, 2280)
    finally:
        labels.set_language(None)


def test_wise_monk_claim_without_the_footer_text_taps_the_center(monkeypatch):
    from roguebot import play
    player = play.Player(None, None)
    labels.set_language("en")
    banner = Text("Wise Monk", 400, 180, 900, 240)
    try:
        player._monk_armed = 0.0
        got = player._monk_tap([banner, Text("You Received", 400, 900, 1040, 980)])
        assert got == (config.SCREEN_SIZE[0] // 2, config.SCREEN_SIZE[1] // 2)
        assert player._monk_spins == 1
    finally:
        labels.set_language(None)


def test_wise_monk_ignores_a_spin_label_in_the_gap_above_the_button(monkeypatch):
    """Live hangs tapped (720, 2081) — 200px above the SPIN button at (720, 2281) — then
    counted that miss as spin 1. The gap reading is not the button; the lower one is."""
    from roguebot import play
    from roguebot.screens import classify_level_screen, monk_spin_button
    import numpy as np
    player = play.Player(None, None)
    banner = Text("Wise Monk", 513, 158, 933, 250)
    high = Text("SPIN", 640, 2041, 800, 2121)  # center (720, 2081), the logged miss
    low = Text("SPIN", 592, 2223, 848, 2339)  # center (720, 2281), the real button
    labels.set_language("en")
    try:
        assert high.center == (720, 2081) and low.center == (720, 2281)
        assert monk_spin_button([banner, high]) is None
        assert monk_spin_button([banner, high, low]) is low
        assert player._monk_tap([banner, high]) is None
        assert player._monk_spins == 0
        assert player._monk_tap([banner, high, low]) == (720, 2281)
        img = np.zeros((config.SCREEN_SIZE[1], config.SCREEN_SIZE[0], 3), np.uint8)
        assert classify_level_screen(img, [banner, high]).tap is None
        assert classify_level_screen(img, [banner, high, low]).tap == (720, 2281)
    finally:
        labels.set_language(None)


def _monk_level(monkeypatch, frames, clock_step=0.0):
    """Play a level whose OCR frames are `frames`. The clock jumps `clock_step` seconds per screenshot."""
    import numpy as np
    from roguebot import play
    clock = [0.0]
    monkeypatch.setattr(play.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(play.time, "sleep", lambda s: None)
    pending = iter(frames)

    class Dev:
        taps = []

        def screenshot(self):
            clock[0] += clock_step
            return np.zeros((config.SCREEN_SIZE[1], config.SCREEN_SIZE[0], 3), np.uint8)

        def tap(self, x, y, settle=0):
            self.taps.append((x, y))

        def hold(self, x, y, seconds, settle=0):
            self.taps.append(("hold", x, y))

    class Read:
        def read(self, img):
            return next(pending)

    device = Dev()
    labels.set_language("en")
    try:
        result = play.Player(device, Read()).play_level()
    finally:
        labels.set_language(None)
    return result, device.taps


def test_wise_monk_level_claims_both_spins_before_leaving(monkeypatch):
    banner = Text("Wise Monk", 400, 180, 900, 240)
    spin = [banner, Text("SPIN", 600, 2240, 840, 2320)]
    claim = [banner, Text("Tap anywhere to claim", 360, 2400, 1080, 2460)]
    leave = [banner, Text("Leave", 600, 2240, 840, 2320)]
    victory = [Text("VICTORY!", 560, 900, 880, 980), Text("Continue", 600, 2180, 840, 2260)]
    result, taps = _monk_level(monkeypatch, [spin, claim, spin, claim, leave, victory], clock_step=2.0)
    assert result is LevelScreen.VICTORY
    assert taps == [(720, 2280), (720, 2430), (720, 2280), (720, 2430), (720, 2280), (720, 2220)]


def test_wise_monk_level_does_not_treat_a_high_spin_read_as_the_first_spin(monkeypatch):
    """The logged hang: spin 1 at (720, 2081), immediately 'done' with no claim, spin 2 at
    (720, 2281), one claim, then silence. The gap tap must not happen, and spin 2 waits
    for the first reward."""
    banner = Text("Wise Monk", 400, 180, 900, 240)
    high = Text("SPIN", 640, 2041, 800, 2121)
    low = Text("SPIN", 592, 2223, 848, 2339)
    claim = [banner, Text("Tap anywhere to claim", 360, 2400, 1080, 2460)]
    leave = [banner, Text("Leave", 600, 2240, 840, 2320)]
    victory = [Text("VICTORY!", 560, 900, 880, 980), Text("Continue", 600, 2180, 840, 2260)]
    frames = [[banner, high], [banner, low], [banner, low], claim, [banner, low], claim, leave, victory]
    result, taps = _monk_level(monkeypatch, frames, clock_step=2.0)
    assert result is LevelScreen.VICTORY
    assert (720, 2081) not in taps
    assert taps == [(720, 2281), (720, 2281), (720, 2430), (720, 2281), (720, 2430), (720, 2280), (720, 2220)]


def test_wise_monk_wait_times_out_and_the_level_loop_stops(monkeypatch, tmp_path, caplog):
    """Banner only, forever: the handler used to return no tap on a known Monk screen, so the
    unknown-screen guard never ran and the freeze watchdog stayed quiet while the pond animated.
    """
    import logging
    from roguebot import play
    caplog.set_level(logging.WARNING, logger="roguebot.play")
    monkeypatch.setattr(play, "DEBUG_DIR", tmp_path)
    banner = [Text("Wise Monk", 400, 180, 900, 240)]
    with pytest.raises(play.PlayError, match="unknown screen"):
        _monk_level(monkeypatch, [banner] * 30, clock_step=2.0)
    saved = list(tmp_path.glob("monk_*.png"))
    assert saved, "a timed-out Monk wait must save a debug screenshot"
    assert "timed out" in caplog.text


def test_wise_monk_timeout_returns_to_the_level_loop(monkeypatch, tmp_path):
    """After the give-up, a later screen (the level moved on) is still played."""
    from roguebot import play
    monkeypatch.setattr(play, "DEBUG_DIR", tmp_path)
    banner = [Text("Wise Monk", 400, 180, 900, 240)]
    victory = [Text("VICTORY!", 560, 900, 880, 980), Text("Continue", 600, 2180, 840, 2260)]
    result, taps = _monk_level(monkeypatch, [banner] * 12 + [victory], clock_step=2.0)
    assert result is LevelScreen.VICTORY
    assert taps == [(720, 2220)]
    assert list(tmp_path.glob("monk_*.png"))


def test_wise_monk_spanish_claim_is_tapped(monkeypatch):
    from roguebot import play
    player = play.Player(None, None)
    labels.set_language("es")
    banner = Text("Monje Sabio", 400, 180, 900, 240)
    claim = [banner, Text("Toca en cualquier lugar para reclamar", 300, 2400, 1140, 2460)]
    try:
        player._monk_armed = 0.0
        assert player._monk_tap(claim) == (720, 2430)
    finally:
        labels.set_language(None)


def test_data_dir_is_next_to_the_exe_when_frozen(monkeypatch, tmp_path):
    from roguebot import settings
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "RogueLegendBot.exe"))
    assert settings.data_dir() == tmp_path / "data"


def test_data_dir_is_the_repo_data_folder_from_source():
    from roguebot import settings
    assert settings.data_dir() == Path(settings.__file__).parent.parent / "data"


def test_seed_data_copies_skills_once(tmp_path):
    from roguebot import settings
    bundled = tmp_path / "bundled.json"
    bundled.write_text('{"a": 1}', encoding="utf-8")
    target = tmp_path / "data"
    settings.seed_data(target, bundled)
    assert (target / "skills.json").read_text(encoding="utf-8") == '{"a": 1}'
    (target / "skills.json").write_text('{"edited": 1}', encoding="utf-8")
    settings.seed_data(target, bundled)
    assert (target / "skills.json").read_text(encoding="utf-8") == '{"edited": 1}'


def _play(monkeypatch, kinds, texts=()):
    """Run Player.play_level over a list of screen states (OCR reads `texts`); returns the device's (action, point) log."""
    import numpy as np
    from roguebot import play
    from roguebot.screens import LevelState
    monkeypatch.setattr(play.time, "sleep", lambda s: None)
    states = iter(LevelState(k, t) for k, t in kinds)
    monkeypatch.setattr(play, "classify_level_screen", lambda img, texts, *args, **kwargs: next(states))

    class Dev:
        actions = []

        def screenshot(self):
            return np.zeros((10, 10, 3), np.uint8)

        def tap(self, x, y, settle=0):
            Dev.actions.append(("tap", (x, y)))

        def hold(self, x, y, seconds, settle=0):
            Dev.actions.append(("hold", (x, y)))

    class NoOcr:
        def read(self, img):
            return list(texts)
    play.Player(Dev(), NoOcr()).play_level()
    return Dev.actions


def test_campfire_rereads_then_taps_the_upgrade_side_not_the_heart(monkeypatch):
    """HP is full and only the heal label is on the first frames. Do not tap it."""
    import numpy as np
    from roguebot import play
    from roguebot.screens import LevelScreen
    monkeypatch.setattr(play.config, "CAMPFIRE_REREADS", 1)
    monkeypatch.setattr(play.config, "POLL_INTERVAL", 0)
    monkeypatch.setattr(play.time, "sleep", lambda s: None)
    heal = Text("Descansar", 400, 1760, 620, 1820)
    camp = [Text("Un momento de descanso", 500, 1360, 940, 1440),
            Text("150k/200k", 420, 58, 663, 100), heal,
            Text("Restaura", 400, 2240, 620, 2300), Text("30% de HP", 400, 2300, 620, 2360)]
    victory = [Text("VICTORY!", 560, 900, 880, 980), Text("Continue", 600, 2100, 840, 2160)]
    frames = iter([camp, camp, victory])

    class Dev:
        taps = []

        def screenshot(self):
            return np.zeros((2560, 1440, 3), np.uint8)

        def tap(self, x, y, settle=0):
            Dev.taps.append((x, y))

        def hold(self, x, y, seconds, settle=0):
            Dev.taps.append(("hold", x, y))

    class Read:
        def read(self, img):
            return next(frames)

    play.Player(Dev(), Read()).play_level()
    assert Dev.taps[0][0] != heal.center[0]
    assert Dev.taps[0] == (config.SCREEN_SIZE[0] - heal.center[0],
                           heal.center[1] + config.EVENT_ICON_BELOW_LABEL)


def test_red_dice_is_held_for_auto_play_then_left_alone(monkeypatch):
    from roguebot.screens import LevelScreen as S
    dice = config.DICE_BUTTON
    actions = _play(monkeypatch, [(S.BOARD_READY, dice), (S.AUTO_PLAY, None), (S.AUTO_PLAY, None),
                                  (S.SKILL_PICK, (720, 1052)), (S.AUTO_PLAY, None), (S.VICTORY, (720, 2220))])
    assert actions == [("hold", dice), ("tap", (720, 1052)), ("tap", (720, 2220))]


def test_auto_play_stopping_mid_level_is_turned_on_again(monkeypatch):
    from roguebot.screens import LevelScreen as S
    dice = config.DICE_BUTTON
    actions = _play(monkeypatch, [(S.BOARD_READY, dice), (S.AUTO_PLAY, None), (S.BOARD_READY, dice),
                                  (S.AUTO_PLAY, None), (S.VICTORY, (720, 2220))])
    assert actions == [("hold", dice), ("hold", dice), ("tap", (720, 2220))]


def test_without_auto_play_the_dice_is_tapped(monkeypatch):
    """Holding brought the red dice back (no auto-play on this game version): roll by taps from then on."""
    from roguebot.screens import LevelScreen as S
    dice = config.DICE_BUTTON
    actions = _play(monkeypatch, [(S.BOARD_READY, dice), (S.BOARD_READY, dice), (S.FIGHT, None),
                                  (S.BOARD_READY, dice), (S.VICTORY, (720, 2220))])
    assert actions == [("hold", dice), ("tap", dice), ("tap", dice), ("tap", (720, 2220))]


def test_a_missed_hold_is_retried_once_auto_play_worked_in_the_level(monkeypatch):
    """Seen live 2026-10-16: auto-play stopped after a shop, one hold brought the red dice back and the bot
    tapped for the rest of the level. Auto-play exists there: hold again, up to AUTO_PLAY_RETRIES misses."""
    from roguebot.screens import LevelScreen as S
    dice = config.DICE_BUTTON
    misses = [(S.BOARD_READY, dice)] * config.AUTO_PLAY_RETRIES
    actions = _play(monkeypatch, [(S.BOARD_READY, dice), (S.AUTO_PLAY, None), (S.BOARD_READY, dice),
                                  (S.AUTO_PLAY, None), *misses, (S.BOARD_READY, dice), (S.VICTORY, (720, 2220))])
    holds = 2 + config.AUTO_PLAY_RETRIES  # the misses reset when auto-play shows again
    assert actions == [("hold", dice)] * holds + [("tap", dice), ("tap", (720, 2220))]


def test_without_ads_x2_rewards_is_skipped_and_revive_waits(monkeypatch):
    from roguebot.screens import LevelScreen as S
    actions = _play(monkeypatch, [(S.REVIVE, (990, 1455)), (S.REVIVE, (990, 1455)), (S.DOUBLE_REWARD, (1150, 2220)),
                                  (S.VICTORY, (720, 2220))])
    assert actions == [("tap", (720, 2220))]  # no revive video, no x2 video: just Continue


def test_watch_ads_is_off_by_default():
    assert RunRequest(Mode.NORMAL, None).ads is False
    assert build_request("normal", "latest", "1").ads is False
    assert build_request("normal", "latest", "1", ads=True).ads is True


def _lobby_texts(*extra):
    return [Text("Patrulla", 650, 1900, 790, 1945), Text("INICIO", 600, 2070, 716, 2115),
            Text("20/32", 820, 70, 890, 100), *extra]


def test_lobby_without_elite_or_star_challenge_is_still_the_lobby():
    """Other accounts may not have unlocked elite mode or Desafío de Estrellas yet."""
    from roguebot.screens import parse_lobby
    labels.set_language("es")
    try:
        lobby = parse_lobby(_lobby_texts())
    finally:
        labels.set_language(None)
    assert lobby.mode is Mode.NORMAL and not lobby.has_elite and lobby.stars_button is None and lobby.energy == 20


def _nav_on(texts):
    import numpy as np
    from roguebot import navigation
    nav = Navigator(_TapLog(), None)
    nav._capture = lambda: (np.zeros((2560, 1440, 3), np.uint8), texts)
    nav.device.screenshot = lambda: np.zeros((10, 10, 3), np.uint8)
    nav.saved = []
    nav._save = lambda img, name: nav.saved.append(name) or "debug/x.png"
    return nav, navigation


def test_missing_elite_or_star_challenge_raise_their_own_errors():
    nav, navigation = _nav_on(_lobby_texts())
    labels.set_language("es")
    try:
        with pytest.raises(navigation.EliteUnavailable):
            nav.start_latest(Mode.ELITE)
        with pytest.raises(navigation.StarsUnavailable):
            nav.start_star_challenge(Mode.NORMAL, 3)
    finally:
        labels.set_language(None)
    assert nav.device.taps == []  # never tapped the skull spot or a missing button


def test_lobby_is_read_again_before_a_button_counts_as_missing():
    """Review: one frame where OCR misses the stars button must not mean "not unlocked"."""
    from roguebot.screens import Lobby
    nav, navigation = _nav_on([])
    reads = iter([Lobby(Mode.NORMAL, None, None, None, 20), Lobby(Mode.NORMAL, None, None, Text("de Estrellas", 840, 1910, 960, 1945), 20)])
    nav.go_to_lobby = lambda: next(reads)
    assert nav._lobby_until(lambda lobby: lobby.stars_button is not None).stars_button is not None


def test_without_ads_a_revive_popup_that_stays_still_times_out(monkeypatch, tmp_path):
    """Review: waiting out the revive (no ads) must not wait forever if the popup never goes away."""
    from roguebot import play
    from roguebot.screens import LevelScreen as S
    clock = iter(range(1000))
    monkeypatch.setattr(play.time, "monotonic", lambda: next(clock) * 5.0)
    monkeypatch.setattr(play, "DEBUG_DIR", tmp_path)
    with pytest.raises(play.PlayError, match="unknown screen"):
        _play(monkeypatch, [(S.REVIVE, (990, 1455))] * 50)


def test_energy_videos_are_not_watched_without_ads(monkeypatch):
    import numpy as np
    from roguebot import navigation
    from roguebot.screens import EnergyOffers
    monkeypatch.setattr(navigation.time, "sleep", lambda s: None)
    monkeypatch.setattr(navigation, "parse_energy_popup", lambda img, texts: EnergyOffers(None, (480, 1450), 2))
    nav, _ = _nav_on(_lobby_texts(Text("APAGADO", 880, 2060, 990, 2095), Text("de Estrellas", 840, 1910, 960, 1945)))
    labels.set_language("es")
    try:
        assert nav.claim_free_energy() == 20
    finally:
        labels.set_language(None)
    assert nav.device.taps == [config.ENERGY_ICON, config.ENERGY_POPUP_CLOSE]  # the video button left alone
    assert nav.saved == []  # no "energy_none" screenshot for videos that are just switched off


def test_without_ads_the_level_end_continues_instead_of_doubling(monkeypatch):
    from roguebot.screens import LevelScreen as S
    labels.set_language("es")
    try:
        actions = _play(monkeypatch, [(S.DOUBLE_REWARD, (1150, 2220)), (S.VICTORY, (720, 2220))],
                        [Text("Continuar", 600, 2360, 840, 2400), Text("x2 Recompensas", 1000, 2200, 1300, 2240)])
    finally:
        labels.set_language(None)
    assert actions == [("tap", (720, 2380)), ("tap", (720, 2220))]  # Continuar, never the x2 ad button


class _OtherAppDevice(_TapLog):
    """The game is in front again after `backs` Back presses, `launches` launches or a tap on the ad."""
    def __init__(self, backs=None, launches=None, ad_tap=False):
        super().__init__()
        self.actions, self.backs, self.launches, self.ad_tap = [], backs, launches, ad_tap

    def _game(self):
        return (self.actions.count("back") == self.backs or self.actions.count("launch") == self.launches
                or (self.ad_tap and self.taps))

    def foreground_package(self):
        return config.PACKAGE if self._game() else "com.other.ad"

    def back(self, settle=0):
        self.actions.append("back")

    def launch(self, package, settle=0):
        assert package == config.PACKAGE
        self.actions.append("launch")


def _other_app_nav(monkeypatch, device):
    import numpy as np
    from roguebot import navigation
    monkeypatch.setattr(navigation.time, "sleep", lambda s: None)
    monkeypatch.setattr(navigation, "close_button", lambda img: None)
    monkeypatch.setattr(navigation, "back_arrow", lambda img: None)
    monkeypatch.setattr(navigation, "footer_visible", lambda img: False)
    lobby = [Text("Patrulla", 650, 1900, 790, 1945), Text("APAGADO", 880, 2060, 990, 2095),
             Text("INICIO", 600, 2070, 716, 2115), Text("de Estrellas", 840, 1910, 960, 1945)]
    ad = [Text("Install now", 600, 1500, 840, 1550)]
    frames = iter([ad, lobby])
    nav = Navigator(device, None)
    nav._capture = lambda: (np.zeros((2560, 1440, 3), np.uint8), next(frames))
    return nav


def test_go_to_lobby_leaves_another_app_with_back(monkeypatch):
    device = _OtherAppDevice(backs=1)
    _other_app_nav(monkeypatch, device).go_to_lobby()
    assert device.actions == ["back"] and device.taps == []


def test_go_to_lobby_brings_the_game_back_when_back_does_nothing(monkeypatch):
    device = _OtherAppDevice(launches=1)
    _other_app_nav(monkeypatch, device).go_to_lobby()
    assert device.actions == ["back"] * config.BROWSER_BACK_MAX + ["launch"] and device.taps == []


def test_go_to_lobby_taps_an_ad_that_only_closes_by_tapping_it(monkeypatch):
    device = _OtherAppDevice(ad_tap=True)
    _other_app_nav(monkeypatch, device).go_to_lobby()
    assert device.taps == [config.OTHER_APP_AD_TAP]
    assert device.actions == ["back"] * config.BROWSER_BACK_MAX + ["launch"]


def test_go_to_lobby_waits_on_an_unknown_game_screen(monkeypatch):
    device = _OtherAppDevice()
    device.foreground_package = lambda: config.PACKAGE
    _other_app_nav(monkeypatch, device).go_to_lobby()
    assert device.actions == [] and device.taps == []  # the game's own screen: never tap blindly


_UNKNOWN_POPUP = [Text("Gremio", 27, 2160, 154, 2196), Text("¡Gran Evento!", 500, 300, 940, 360),
                  Text("x800", 325, 588, 437, 634)]  # lobby labels dimmed under a popup nobody has seen yet


def _unknown_popup_nav(monkeypatch, tmp_path, popup, close_x=None):
    nav = _other_app_nav(monkeypatch, _OtherAppDevice())
    nav.device.foreground_package = lambda: config.PACKAGE
    from roguebot import navigation
    monkeypatch.setattr(navigation, "DEBUG_DIR", tmp_path)
    monkeypatch.setattr(navigation, "close_button_any_size", lambda img: close_x)
    lobby = [Text("Patrulla", 650, 1900, 790, 1945), Text("APAGADO", 880, 2060, 990, 2095),
             Text("INICIO", 600, 2070, 716, 2115), Text("de Estrellas", 840, 1910, 960, 1945)]
    frames = iter([popup] * config.UNKNOWN_POPUP_PATIENCE + [lobby])
    import numpy as np
    nav._capture = lambda: (np.zeros((2560, 1440, 3), np.uint8), next(frames))
    return nav


def test_go_to_lobby_taps_outside_an_unknown_popup(monkeypatch, tmp_path):
    nav = _unknown_popup_nav(monkeypatch, tmp_path, _UNKNOWN_POPUP)
    nav.go_to_lobby()
    assert nav.device.taps == [config.POPUP_OUTSIDE_TAP]  # once, after waiting UNKNOWN_POPUP_PATIENCE frames
    assert list(tmp_path.glob("popup_unknown_*.png"))  # saved, to add it as a known popup later


def test_go_to_lobby_prefers_an_unknown_popups_x_of_another_size(monkeypatch, tmp_path):
    nav = _unknown_popup_nav(monkeypatch, tmp_path, _UNKNOWN_POPUP, close_x=(1200, 300))
    nav.go_to_lobby()
    assert nav.device.taps == [(1200, 300)]


def test_go_to_lobby_never_taps_outside_onto_a_price(monkeypatch, tmp_path):
    nav = _unknown_popup_nav(monkeypatch, tmp_path, _UNKNOWN_POPUP + [Text("$4,99", 660, 2420, 780, 2480)])
    nav.go_to_lobby()
    assert nav.device.taps == []


def test_energy_claim_takes_the_reward_shown_over_the_popup_before_reading_it(monkeypatch, tmp_path):
    """Live 2026-10-15: the Daily Pack's "x15 / Toca en cualquier lugar para reclamar" banner covered the
    video button and its counter, and the bot stopped with 3 videos left (fixture energy_popup_pack_reward)."""
    import numpy as np
    from roguebot import navigation
    from roguebot.screens import EnergyOffers
    monkeypatch.setattr(navigation.time, "sleep", lambda s: None)
    monkeypatch.setattr(navigation, "DEBUG_DIR", tmp_path)
    offers = iter([EnergyOffers(Text("Gratis", 900, 1650, 1100, 1720), None, 3), EnergyOffers(None, (480, 1390), 3),
                   EnergyOffers(None, None, 0)])
    monkeypatch.setattr(navigation, "parse_energy_popup", lambda img, texts: next(offers))
    reward = [Text("Toca en cualquier lugar para reclamar", 320, 2300, 1120, 2345)]
    lobby = [Text("Patrulla", 650, 1900, 790, 1945), Text("APAGADO", 880, 2060, 990, 2095),
             Text("INICIO", 600, 2070, 716, 2115), Text("de Estrellas", 840, 1910, 960, 1945), Text("47/34", 820, 70, 890, 100)]
    frames = iter([lobby, lobby, reward, lobby, reward, lobby, lobby])  # lobby: the popup (offers are faked)
    nav = Navigator(_TapLog(), None, ads=True)
    nav._capture = lambda: (np.zeros((2560, 1440, 3), np.uint8), next(frames))
    labels.set_language("es")
    try:
        assert nav.claim_free_energy() == 47
    finally:
        labels.set_language(None)
    claim = (720, 2322)
    assert nav.device.taps == [config.ENERGY_ICON, (1000, 1685), claim, (480, 1390), claim, config.ENERGY_POPUP_CLOSE]


_BALLS = {100: (421, 1626), 70: (775, 1626), 40: (1129, 1626)}


def _fortune_visit(monkeypatch, orbs_per_frame, clock_step=1.0):
    """Fortune Teller frames with these orb counts (None = a won skill popup in between), then the board and VICTORY.
    Returns the taps."""
    from roguebot import play
    from roguebot.screens import FortuneTeller, LevelScreen as S
    frames = [(S.CONTINUE, (717, 2349)) if o is None else (S.FORTUNE_TELLER, config.FORTUNE_TELLER_BACK)
              for o in orbs_per_frame]
    tellers = iter(FortuneTeller(o, _BALLS) for o in orbs_per_frame if o is not None)
    monkeypatch.setattr(play, "parse_fortune_teller", lambda texts: next(tellers))
    clock = iter(range(1000))
    monkeypatch.setattr(play.time, "monotonic", lambda: next(clock) * clock_step)
    actions = _play(monkeypatch, [*frames, (S.AUTO_PLAY, None), (S.VICTORY, (720, 2220))])
    return [p for a, p in actions if a == "tap"][:-1]  # without the VICTORY tap


def test_fortune_teller_buys_the_40_ball_once_then_the_70_one_three_times(monkeypatch):
    """Seen live 2026-10-21: 5 orbs = 40% (x2) + 3 x 70% (x1). A won skill shows a "tap to claim" popup."""
    taps = _fortune_visit(monkeypatch, [5, 3, None, 2, 1, None, 0])
    assert taps == [_BALLS[40], _BALLS[70], (717, 2349), _BALLS[70], _BALLS[70], (717, 2349),
                    config.FORTUNE_TELLER_BACK]


def test_fortune_teller_leaves_when_the_orbs_run_out(monkeypatch):
    taps = _fortune_visit(monkeypatch, [3, 1, 0])
    assert taps == [_BALLS[40], _BALLS[70], config.FORTUNE_TELLER_BACK]


def test_fortune_teller_skips_the_40_ball_without_orbs_for_it(monkeypatch):
    taps = _fortune_visit(monkeypatch, [1, 0])
    assert taps == [_BALLS[70], config.FORTUNE_TELLER_BACK]


def test_fortune_teller_stops_after_three_70_balls_with_orbs_left(monkeypatch):
    taps = _fortune_visit(monkeypatch, [9, 7, 6, 5, 4, 4])
    assert taps == [_BALLS[40], _BALLS[70], _BALLS[70], _BALLS[70], config.FORTUNE_TELLER_BACK,
                    config.FORTUNE_TELLER_BACK]  # a missed back tap never buys again


def test_fortune_teller_waits_for_the_orbs_then_taps_a_missed_ball_again(monkeypatch):
    """A frame right after the tap can still show the old count: wait, never buy twice; still the same count
    after FORTUNE_RETAP_AFTER: the tap did not land, tap again."""
    taps = _fortune_visit(monkeypatch, [2, 2, 2, 2, 2, 2, 0], clock_step=0.5)
    assert taps == [_BALLS[40], _BALLS[40], config.FORTUNE_TELLER_BACK]


def test_fortune_teller_with_unreadable_orbs_leaves(monkeypatch):
    from roguebot import play
    from roguebot.screens import FortuneTeller, LevelScreen as S
    monkeypatch.setattr(play, "parse_fortune_teller", lambda texts: FortuneTeller(None, _BALLS))
    actions = _play(monkeypatch, [(S.FORTUNE_TELLER, config.FORTUNE_TELLER_BACK), (S.VICTORY, (720, 2220))])
    assert actions[0] == ("tap", config.FORTUNE_TELLER_BACK)
