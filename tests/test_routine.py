"""Full routine behaviour with fake screens (no device)."""

import itertools

import pytest

from roguebot import labels, routine
from roguebot.navigation import NavigationError
from roguebot.routine import Routine
from roguebot.vision import Text


class FakeDevice:
    def __init__(self):
        self.taps = []
        self.backs = 0
        self.apps = []  # foreground packages to report in order (then the game)

    def tap(self, x, y, settle=0):
        self.taps.append((x, y))

    def back(self, settle=0):
        self.backs += 1

    def foreground_package(self):
        return self.apps.pop(0) if self.apps else routine.config.PACKAGE

    def screenshot(self):
        return None


class FakeNav:
    def __init__(self):
        self.lobby_visits = 0

    def go_to_lobby(self):
        self.lobby_visits += 1

    def _fail(self, msg, img, error=NavigationError):
        raise error(msg)


@pytest.fixture(autouse=True)
def english(monkeypatch):
    monkeypatch.setattr(routine.config, "POLL_INTERVAL", 0)
    labels.set_language("en")
    yield
    labels.set_language(None)


def make(screens, ads=False):
    """Routine whose captures return the given OCR text lists in order."""
    r = Routine(FakeDevice(), None, FakeNav(), ads)
    frames = iter(screens)
    r._capture = lambda: (None, next(frames))
    return r


def test_failed_part_is_reported_and_the_next_one_runs(monkeypatch):
    r = make([MODES_TOP] * 5)  # after arena, dojo, tower, dive and mines: already back on the modes list
    ran = []

    def ok():
        ran.append("ok")
        return routine.DONE

    def stuck():
        raise NavigationError("stuck")
    monkeypatch.setattr(r, "arena", stuck)
    monkeypatch.setattr(r, "tower", ok)
    monkeypatch.setattr(r, "dungeon", lambda label: routine.DONE)
    monkeypatch.setattr(r, "raid", lambda: routine.SKIPPED)
    monkeypatch.setattr(r, "vip", lambda: routine.DONE)
    monkeypatch.setattr(r, "donate", lambda: routine.DONE)
    monkeypatch.setattr(r, "patrol", lambda: routine.DONE)
    for part in ("daily", "mail", "petbattle", "dojo", "dive", "voyage"):
        monkeypatch.setattr(r, part, lambda: routine.DONE)
    results = r.run_parts()
    assert results == [("vip", "done"), ("daily", "done"), ("mail", "done"), ("patrol", "done"), ("petbattle", "done"),
                       ("arena", "failed"),
                       ("dojo", "done"), ("tower", "done"), ("dive", "done"), ("mines", "done"), ("pets", "done"),
                       ("raid", "skipped"), ("donate", "done"), ("voyage", "done")]
    assert ran == ["ok"]
    assert r.nav.lobby_visits == 9  # stays in the modes tab; lobby after VIP, daily, mail, patrol, pet battles, modes, raid, donation, voyages


def skill_screen(chosen, needed, rarities):
    tags = [Text(r, 280, 740 + 306 * i, 360, 770 + 306 * i) for i, r in enumerate(rarities)]
    return [Text("Select a Skill to learn!", 400, 560, 1040, 600), *tags,
            Text(f"Learn Skills ({chosen}/{needed})", 700, 2130, 1080, 2170)]


def test_fight_picks_best_skills_then_learns_then_waits_for_result():
    rarities = ["Common", "Legendary", "Common", "Mythic"]
    r = make([skill_screen(0, 2, rarities), skill_screen(1, 2, rarities), skill_screen(2, 2, rarities),
              [Text("Round: 1/10", 600, 170, 840, 210)],
              [Text("DEFEAT", 600, 880, 840, 940), Text("OK", 680, 2300, 760, 2350)]])
    result = r._fight()
    assert not result.victory
    mythic_y, legendary_y = 755 + 306 * 3 + 90, 755 + 306 + 90
    assert r.device.taps == [(800, mythic_y), (800, legendary_y), (890, 2150), (720, 2325)]


def test_fight_never_taps_skip():
    fight = [Text("VS", 700, 120, 740, 160), Text("Skip", 860, 2400, 980, 2450)]
    r = make([fight, fight, [Text("VICTORY!", 600, 1060, 840, 1110), Text("OK", 680, 2090, 760, 2140)]])
    assert r._fight().victory
    assert r.device.taps == [(720, 2115)]


def dungeon(tickets, ad=False, buttons=True):
    texts = [Text("Crystal Mines", 560, 450, 880, 500), Text("18", 680, 1110, 760, 1200),
             Text("Difficulty", 620, 1225, 800, 1270), Text(f"{tickets}/2", 700, 1695, 790, 1735)]
    if ad:
        texts.append(Text("Dungeon Tickets x1", 540, 1790, 900, 1835))
    if buttons:
        texts += [Text("Sweep previous", 340, 1800, 650, 1840), Text("Challenge", 820, 1825, 1066, 1870)]
    return texts


CLAIM = [Text("Tap anywhere to claim", 480, 2300, 960, 2345)]
LOADING = [Text("Loading...", 600, 1260, 840, 1300)]  # right after a Challenge tap registered
DEFEAT = [Text("DEFEAT", 600, 1000, 830, 1055), Text("Tap to Continue", 560, 2310, 875, 2350)]


def test_dungeon_challenges_then_sweeps_after_defeat_and_watches_ads(monkeypatch):
    r = make([dungeon(1), LOADING, DEFEAT,     # challenge, lose (ticket kept)
              dungeon(1), CLAIM,               # sweep, claim
              dungeon(0, ad=True, buttons=False), CLAIM,  # watch ad, claim
              dungeon(1), CLAIM,               # still lost: sweep again, claim
              dungeon(0)], ads=True)           # no tickets, no ad: done
    monkeypatch.setattr(r, "_open_mode", lambda label: None)
    assert r.dungeon(labels.MINES) == routine.DONE
    challenge, sweep, ad, cont, claim = (943, 1847), (495, 1820), (720, 1812), (717, 2330), (720, 2322)
    assert r.device.taps == [challenge, cont, sweep, claim, ad, claim, sweep, claim]


MODES_TOP = [Text("Arena", 1250, 240, 1360, 290), Text("Tower Challenge", 1000, 1020, 1300, 1070)]
MODES_SCROLLED = [Text("Tower Challenge", 1000, 410, 1300, 455), Text("Pet Kingdom", 1080, 1605, 1330, 1650)]


class SwipeDevice(FakeDevice):
    def __init__(self):
        super().__init__()
        self.swipes = []

    def swipe(self, start, end, duration=0.6, settle=0):
        self.swipes.append((start, end))


def test_open_mode_scrolls_the_modes_list_to_the_top():
    r = make([MODES_SCROLLED, MODES_SCROLLED, MODES_TOP, MODES_TOP])  # last: the list stopped moving
    r.device = SwipeDevice()
    r._open_mode(labels.ARENA)
    assert len(r.device.swipes) == 2
    assert all(end[1] > start[1] for start, end in r.device.swipes)  # finger drags down = list goes up
    assert r.device.taps[-1] == (1305, 265)  # Arena title


def test_open_mode_at_the_top_does_not_scroll():
    r = make([MODES_TOP])
    r.device = SwipeDevice()
    r._open_mode(labels.TOWER)
    assert r.device.swipes == [] and r.device.taps[-1] == (1150, 1045)


ARENA_SCREEN = [Text("Arena", 280, 60, 400, 120), Text("Challenge", 620, 2390, 820, 2440)]
MINES_POPUP = [Text("Crystal Mines", 560, 450, 880, 500), Text("Difficulty", 620, 1225, 800, 1270),
               Text("Arena", 1250, 240, 1360, 290), Text("Tower Challenge", 1000, 1020, 1300, 1070)]


def test_back_to_modes_uses_close_x_then_back_arrow(monkeypatch):
    r = make([MINES_POPUP, ARENA_SCREEN, MODES_TOP])
    monkeypatch.setattr(routine, "close_button", lambda img: (720, 2098) if r._frame is MINES_POPUP else None)
    monkeypatch.setattr(routine, "back_arrow", lambda img: (120, 2447))
    frames = iter([MINES_POPUP, ARENA_SCREEN, MODES_TOP])

    def capture():
        r._frame = next(frames)
        return None, r._frame
    r._capture = capture
    assert r._back_to_modes()
    assert r.device.taps == [(720, 2098), (120, 2447)]  # ✕ on the popup (not the arrow behind it), then ←


def test_back_to_modes_gives_up_and_the_routine_falls_back_to_the_lobby(monkeypatch):
    monkeypatch.setattr(routine.config, "UI_SETTLE", 0)
    monkeypatch.setattr(routine, "close_button", lambda img: None)
    monkeypatch.setattr(routine, "back_arrow", lambda img: None)
    r = make([[Text("Loading.", 600, 1260, 760, 1310)]] * routine.MAX_BACK_STEPS)
    assert not r._back_to_modes()
    assert r.device.taps == []


def test_open_mode_from_the_modes_list_skips_the_lobby():
    r = make([MODES_TOP])
    r._open_mode(labels.TOWER)
    assert r.nav.lobby_visits == 0
    assert r.device.taps == [(1150, 1045)]


CONGRATS = [Text("Tower of Heroes 15", 560, 435, 880, 480), Text("Congratulations on clearing", 480, 685, 960, 720)]
TOWER = [Text("Tower of Heroes 16", 560, 245, 880, 290), Text("11/10", 800, 65, 905, 100),
         Text("Challenge", 620, 2395, 820, 2440)]


def test_tower_opens_the_cleared_tower_chest(monkeypatch):
    r = make([CONGRATS, CONGRATS + CLAIM, TOWER, LOADING, DEFEAT, TOWER])
    monkeypatch.setattr(r, "_open_mode", lambda label: None)
    assert r.tower() == routine.DONE
    assert r.device.taps[:3] == [routine.config.TOWER_CHEST, (720, 2322), (720, 2417)]  # chest, claim, Challenge


def test_closed_arena_is_skipped_without_tapping():
    r = make([MODES_TOP + [Text("Opens in 4m", 980, 320, 1130, 360)]])
    assert r.arena() == routine.SKIPPED
    assert r.device.taps == []


ES_LOBBY = [Text("Patrulla", 650, 1900, 790, 1945), Text("APAGADO", 880, 2060, 990, 2095),
            Text("INICIO", 600, 2070, 716, 2115), Text("de Estrellas", 840, 1910, 960, 1945)]
VIP_LOBBY = ES_LOBBY + [Text("Tarjetas", 20, 640, 140, 680), Text("VIP", 50, 705, 110, 740)]
VIP_SCREEN = [Text("$6,99", 1130, 2080, 1280, 2130), Text("Reclamar todo", 560, 2420, 880, 2470)]


def test_vip_taps_only_claim_all_and_claims_the_reward():
    r = make([VIP_LOBBY, VIP_SCREEN, [Text("Toca en cualquier lugar para reclamar", 400, 2300, 1040, 2340)],
              VIP_SCREEN])
    labels.set_language("es")
    assert r.vip() == routine.DONE
    assert r.device.taps == [(80, 660), (720, 2445), (720, 2320)]  # icon label, claim all, reward popup


def test_vip_skipped_without_the_icon():
    labels.set_language("es")
    r = make([ES_LOBBY])
    assert r.vip() == routine.SKIPPED
    assert r.device.taps == []


GUILD_LOBBY = ES_LOBBY + [Text("Gremio", 40, 2160, 140, 2200)]
GUILD_MAP = [Text("Sala de", 680, 970, 800, 1020), Text("Gremio", 680, 1030, 800, 1075)]
GUILD_HALL = [Text("Registro", 260, 2225, 430, 2275), Text("Donar", 650, 2225, 790, 2270)]
DONATION_FREE = GUILD_HALL + [Text("Donación de Gremio", 520, 715, 920, 760), Text("Gratis", 650, 1585, 790, 1630)]
DONATION_PAID = GUILD_HALL + [Text("Donación de Gremio", 520, 715, 920, 760), Text("25", 740, 1590, 790, 1630)]
CLAIM_ES = [Text("Toca en cualquier lugar para reclamar", 400, 2300, 1040, 2340)]


def test_donate_only_the_free_donation():
    labels.set_language("es")
    r = make([GUILD_LOBBY, GUILD_MAP, GUILD_HALL, DONATION_FREE, DONATION_FREE, CLAIM_ES, CLAIM_ES, DONATION_PAID])
    assert r.donate() == routine.DONE
    assert r.device.taps == [routine.config.GUILD_BUTTON, (740, 995), (720, 2247), (720, 1607), (720, 2320)]
    # the gem price ("25") was never tapped


def test_donate_skipped_outside_a_guild():
    labels.set_language("es")
    r = make([ES_LOBBY])
    assert r.donate() == routine.SKIPPED
    assert r.device.taps == []


PATROL_LOBBY = ES_LOBBY
PATROL = [Text("Tiempo de patrulla: 7:51:30", 560, 1025, 960, 1070), Text("Patrulla Rápida", 330, 1750, 660, 1800),
          Text("Reclamar", 860, 1750, 1030, 1800), Text("Tarjeta Mensual VIP", 300, 2240, 770, 2285)]


def quick(free_left, energy_left, energy="20/34"):
    return [Text(energy, 800, 65, 905, 100), Text("Reclama de inmediato las recompensas de 2 h:", 330, 920, 1110, 965),
            Text("Gratis", 470, 1450, 590, 1495), Text("x10", 950, 1450, 1010, 1500),
            Text(f"Cantidad restante: {free_left}", 340, 1575, 650, 1615),
            Text(f"Cantidad restante: {energy_left}", 790, 1575, 1100, 1615)]


def test_patrol_claims_then_uses_every_quick_patrol(monkeypatch):
    labels.set_language("es")
    monkeypatch.setattr(routine.config, "VIDEO_SETTLE", 0)
    monkeypatch.setattr(routine.config, "UI_SETTLE", 0)
    monkeypatch.setattr(routine, "parse_quick_patrol", _fake_quick)
    r = make([PATROL_LOBBY, PATROL, CLAIM_ES, PATROL, quick(1, 1), quick(1, 1), CLAIM_ES, quick(0, 1), quick(0, 0)], ads=True)
    assert r.patrol() == routine.DONE
    assert r.patrol_wait == routine.config.PATROL_CLAIM_AFTER  # claimed: the counter starts again
    assert r.device.taps == [(720, 1922), (945, 1775), (720, 2320), (495, 1775),  # patrol, claim, reward, quick
                             (530, 1472), (720, 2320), (980, 1475)]               # video, reward, energy


def test_quick_patrol_with_energy_needs_enough_energy(monkeypatch):
    labels.set_language("es")
    monkeypatch.setattr(routine.config, "UI_SETTLE", 0)
    monkeypatch.setattr(routine, "parse_quick_patrol", _fake_quick)
    r = make([PATROL_LOBBY, PATROL, PATROL, quick(0, 2, energy="7/34"), quick(0, 2, energy="7/34")])
    assert r.patrol() == routine.DONE
    assert (980, 1475) not in r.device.taps  # 7 energy < 10


def _fake_quick(img, texts):
    """parse_quick_patrol without the image check (fake screens have no pixels)."""
    from roguebot.mode_screens import QuickPatrol, _uses_left
    if not any("inmediato" in t.text for t in texts):
        return None
    video = next((t for t in texts if t.text == "Gratis" and _uses_left(t, texts) > 0), None)
    energy = next((t for t in texts if t.text == "x10" and _uses_left(t, texts) > 0), None)
    return QuickPatrol(video, energy, 10)


def test_lobby_parts_read_the_lobby_again_when_the_game_opens_a_screen(monkeypatch):
    """Live: right after the lobby showed, the game opened "Fondo del Álbum" by itself."""
    labels.set_language("es")
    album = [Text("Fondo del Álbum", 60, 260, 640, 310), Text("Reclamar todo", 1100, 2420, 1400, 2470)]
    r = make([album, VIP_LOBBY, VIP_SCREEN, VIP_SCREEN])
    assert r.vip() == routine.DONE
    assert r.nav.lobby_visits >= 2 and r.device.taps[0] == (80, 660)  # the VIP icon, not the album's button


def test_patrol_reward_is_only_claimed_after_2_hours(monkeypatch):
    labels.set_language("es")
    monkeypatch.setattr(routine.config, "UI_SETTLE", 0)
    monkeypatch.setattr(routine, "parse_quick_patrol", _fake_quick)
    assert routine.config.PATROL_CLAIM_AFTER == 2 * 3600
    early = [Text("Tiempo de patrulla: 1:59:59", 560, 1025, 960, 1070)] + PATROL[1:]
    r = make([PATROL_LOBBY, early, quick(0, 0), quick(0, 0)])
    assert r.patrol() == routine.DONE
    assert (945, 1775) not in r.device.taps  # "Reclamar" not pressed
    assert r.device.taps == [(720, 1922), (495, 1775)]  # patrol, then quick patrol only
    assert r.patrol_wait == 1  # due in 1 s: the next level opens it again


def test_patrol_reward_with_an_unreadable_counter_is_claimed(monkeypatch):
    """Live 2026-12-13: past its 8 h cap the counter was unreadable on every visit and never claimed again."""
    labels.set_language("es")
    monkeypatch.setattr(routine.config, "UI_SETTLE", 0)
    monkeypatch.setattr(routine, "parse_quick_patrol", _fake_quick)
    capped = [Text("Tiempo de patrulla:", 560, 1025, 860, 1070)] + PATROL[1:]
    r = make([PATROL_LOBBY, capped, CLAIM_ES, PATROL, quick(0, 0), quick(0, 0)])
    assert r.patrol() == routine.DONE
    assert r.device.taps[:3] == [(720, 1922), (945, 1775), (720, 2320)]  # patrol, claim, reward
    assert r.patrol_wait == routine.config.PATROL_CLAIM_AFTER


def test_a_stale_free_donation_frame_is_never_tapped_again(monkeypatch):
    """Right after the free donation the screen can still show "Gratis" for a moment while the game
    already put the 25-gem price on that button: the bot must wait to see it change."""
    labels.set_language("es")
    monkeypatch.setattr(routine.config, "POLL_INTERVAL", 0)
    stale = DONATION_FREE
    r = make([GUILD_LOBBY, GUILD_MAP, GUILD_HALL, DONATION_FREE, DONATION_FREE, stale, stale, CLAIM_ES,
              CLAIM_ES, DONATION_PAID])
    assert r.donate() == routine.DONE
    assert r.device.taps.count((720, 1607)) == 1  # the free button, exactly once


def test_open_mode_waits_for_the_list_to_stop_after_scrolling():
    """Inertia: the first frame after the swipe can show Tower where it no longer is."""
    moving = [Text("Arena", 1250, 140, 1360, 190), Text("Tower Challenge", 1000, 920, 1300, 970)]
    r = make([MODES_SCROLLED, moving, MODES_TOP, MODES_TOP])
    r.device = SwipeDevice()
    r._open_mode(labels.TOWER)
    assert r.device.taps[-1] == (1150, 1045)  # the settled position, not (1150, 945)


def test_a_stuck_lobby_between_parts_does_not_abort_the_routine(monkeypatch):
    """Review: go_to_lobby raising between parts used to skip every remaining part."""
    r = make([])
    for part in ("vip", "daily", "mail", "petbattle", "arena", "dojo", "tower", "dive", "patrol", "raid", "donate", "voyage"):
        monkeypatch.setattr(r, part, lambda: routine.DONE)
    monkeypatch.setattr(r, "dungeon", lambda label: routine.DONE)
    monkeypatch.setattr(r, "_back_to_modes", lambda: True)

    def stuck():
        raise NavigationError("Could not reach the Aventura lobby")
    r.nav.go_to_lobby = stuck
    results = r.run_parts()
    assert [p for p, _ in results] == list(routine.PARTS) and all(s == routine.DONE for _, s in results)


def test_arena_closes_a_popup_over_the_arena_screen(monkeypatch):
    labels.set_language("es")
    popup = [Text("Felicidades por tu ascenso!", 400, 920, 1040, 970),
             Text("Toca en cualquier lugar para cerrar", 440, 2440, 1000, 2480)]
    from roguebot.mode_screens import ArenaScreen
    monkeypatch.setattr(routine, "parse_arena", lambda img, texts, ocr: None if popup[0] in texts else
                        ArenaScreen(Text("Desafiar", 620, 2395, 820, 2440), 0))
    r = make([popup, []])
    monkeypatch.setattr(r, "_open_mode", lambda label: True)
    assert r.arena() == routine.DONE  # 0 tickets after the popup
    assert r.device.taps == [(720, 2460)]  # the popup's close text, not Challenge


def test_without_ads_dungeon_tickets_and_quick_patrol_videos_are_skipped(monkeypatch):
    r = make([dungeon(0, ad=True, buttons=False)])
    monkeypatch.setattr(r, "_open_mode", lambda label: None)
    assert r.dungeon(labels.MINES) == routine.DONE and r.device.taps == []
    labels.set_language("es")
    monkeypatch.setattr(routine.config, "UI_SETTLE", 0)
    monkeypatch.setattr(routine, "parse_quick_patrol", _fake_quick)
    early = [Text("Tiempo de patrulla: 1:00:00", 560, 1025, 960, 1070)] + PATROL[1:]
    r = make([PATROL_LOBBY, early, quick(1, 0), quick(1, 0)])
    assert r.patrol() == routine.DONE
    assert r.device.taps == [(720, 1922), (495, 1775)]  # patrol, quick patrol; not its video


# --- Dojo Battle, Dungeon Dive, daily rewards, mail (2026-10-13) ---

def fake_dojo(img, texts, ocr):
    """parse_dojo without the ticket crop: fake screens say "tickets N"."""
    from roguebot.mode_screens import DojoScreen
    n = next((int(t.text.split()[1]) for t in texts if t.text.startswith("tickets")), None)
    if n is None:
        return None
    challenge = next((t for t in texts if t.text == "Desafío"), None)
    chest = next((t for t in texts if t.text == "RECLAMAR"), None)
    return DojoScreen(challenge, n, chest)


def dojo(tickets, chest=False):
    texts = [Text(f"tickets {tickets}", 1300, 60, 1400, 110)]
    texts.append(Text("RECLAMAR", 275, 2127, 502, 2170) if chest else
                 Text("Desafío", 620, 2390, 820, 2440) if tickets else Text("Se actualiza en:", 560, 2390, 880, 2440))
    return texts


def test_dojo_fights_while_there_are_tickets_and_claims_the_chest(monkeypatch):
    labels.set_language("es")
    monkeypatch.setattr(routine, "parse_dojo", fake_dojo)
    monkeypatch.setattr(routine.config, "UI_SETTLE", 0)
    victory = [Text("VICTORIA", 600, 1000, 830, 1055), Text("Confirmar", 534, 2280, 905, 2367)]
    r = make([dojo(2), LOADING, victory, dojo(1), LOADING, victory, dojo(0, chest=True), CLAIM_ES, dojo(0)])
    monkeypatch.setattr(r, "_open_mode", lambda label: True)
    assert r.dojo() == routine.DONE
    challenge, confirm, chest = (720, 2415), (719, 2323), (388, 2148)
    assert r.device.taps == [challenge, confirm, challenge, confirm, chest, (720, 2320)]


def test_dojo_without_tickets_taps_nothing(monkeypatch):
    labels.set_language("es")
    monkeypatch.setattr(routine, "parse_dojo", fake_dojo)
    r = make([dojo(0)])
    monkeypatch.setattr(r, "_open_mode", lambda label: True)
    assert r.dojo() == routine.DONE and r.device.taps == []


def dive(tickets):
    return [Text(f"{tickets}/2", 800, 65, 905, 100), Text("Recompensas", 600, 470, 830, 515),
            Text("Desafío", 620, 2390, 820, 2440)]


def test_dive_plays_a_level_per_ticket_win_or_lose(monkeypatch):
    labels.set_language("es")
    from roguebot.screens import LevelScreen
    results = iter([LevelScreen.DEFEAT, LevelScreen.VICTORY])
    r = make([dive(2), LOADING, dive(1), LOADING, dive(0)])
    r.play_level = lambda: next(results)
    monkeypatch.setattr(r, "_open_mode", lambda label: True)
    assert r.dive() == routine.DONE
    assert r.device.taps == [(720, 2415), (720, 2415)]  # 2 tickets, 2 runs; at 0 the button is not tapped


ES_MENU = ES_LOBBY + [Text("Correo", 336, 449, 461, 498), Text("Recompensas", 320, 1040, 480, 1070),
                      Text("Diarias", 349, 1068, 446, 1100)]
DAILY_POPUP = [Text("Recompensas Diarias", 420, 880, 1020, 935), Text("Reclamar", 551, 1138, 842, 1218),
               Text("Introducir Código", 470, 1360, 970, 1430)]
WEB_PAGE = [Text("roguelegend.io", 220, 130, 390, 170), Text("TIENDA", 780, 310, 890, 350),
            Text("Reclamar ahora!", 824, 1392, 1154, 1438)]


def test_daily_rewards_claims_on_the_web_page_and_goes_back_to_the_game(monkeypatch):
    labels.set_language("es")
    monkeypatch.setattr(routine.config, "VIDEO_SETTLE", 0)
    r = make([ES_LOBBY, ES_MENU, DAILY_POPUP, WEB_PAGE])
    r.device.apps = ["com.android.chromium", "com.android.chromium"]  # Back twice: page history, then the game
    assert r.daily() == routine.DONE
    assert r.device.taps == [routine.config.MENU_BUTTON, (397, 1084), (696, 1178), (989, 1415)]
    assert r.device.backs == 2


def test_daily_rewards_goes_back_to_the_game_even_without_the_web_claim(monkeypatch):
    """Another account may not be logged in on the web store: no "Reclamar ahora!"."""
    labels.set_language("es")
    monkeypatch.setattr(routine, "SCREEN_TIMEOUT", 0.05)
    login = [Text("roguelegend.io", 220, 130, 390, 170), Text("Iniciar sesión", 500, 1200, 900, 1260)]
    r = make(itertools.chain([ES_LOBBY, ES_MENU, DAILY_POPUP], itertools.repeat(login)))
    r.device.apps = ["com.android.chromium"]
    with pytest.raises(NavigationError):
        r.daily()
    assert r.device.backs == 1 and (989, 1415) not in r.device.taps


def test_menu_entry_missing_skips_the_part(monkeypatch):
    labels.set_language("es")
    r = make([ES_LOBBY, ES_MENU[:-2]])  # menu without "Recompensas Diarias"
    assert r.daily() == routine.SKIPPED
    assert r.device.taps == [routine.config.MENU_BUTTON]


MAIL = [Text("Correo", 600, 470, 840, 525), Text("Recompensa diaria", 450, 670, 820, 710),
        Text("Eliminar todo", 300, 1815, 690, 1880), Text("Reclamar todo", 736, 1815, 1149, 1880)]


def test_mail_claims_all_and_never_deletes(monkeypatch):
    labels.set_language("es")
    monkeypatch.setattr(routine.config, "UI_SETTLE", 0)
    r = make([ES_LOBBY, ES_MENU, MAIL, CLAIM_ES, MAIL])
    assert r.mail() == routine.DONE
    assert r.device.taps == [routine.config.MENU_BUTTON, (398, 473), (942, 1847), (720, 2320)]


def tower(tickets):
    return [Text("Tower of Heroes 16", 560, 245, 880, 290), Text(f"{tickets}/10", 800, 65, 905, 100),
            Text("Challenge", 620, 2395, 820, 2440)]


def tower_win(next_floor=True):
    return [Text("VICTORY!", 600, 1000, 840, 1055), Text("Confirm", 290, 1925, 640, 2005)] + (
        [Text("Next Floor", 760, 1925, 1190, 2005)] if next_floor else [])


def test_tower_goes_on_with_next_floor_while_another_ticket_is_left(monkeypatch):
    r = make([tower(3), LOADING, tower_win(), LOADING, tower_win(), LOADING, tower_win(), tower(0)])
    monkeypatch.setattr(r, "_open_mode", lambda label: None)
    assert r.tower() == routine.DONE
    challenge, confirm, next_floor = (720, 2417), (465, 1965), (975, 1965)
    # 3 tickets: Challenge, next floor, next floor; the last ticket's win is confirmed (never "next" at 0)
    assert r.device.taps == [challenge, next_floor, next_floor, confirm]


def test_tower_next_floor_then_defeat_ends_the_tower(monkeypatch):
    r = make([tower(5), LOADING, tower_win(), LOADING, DEFEAT])
    monkeypatch.setattr(r, "_open_mode", lambda label: None)
    assert r.tower() == routine.DONE
    assert r.device.taps == [(720, 2417), (975, 1965), (717, 2330)]


def test_tower_win_without_next_floor_reads_the_tower_screen_again(monkeypatch):
    r = make([tower(2), LOADING, tower_win(next_floor=False), tower(1), LOADING, DEFEAT])
    monkeypatch.setattr(r, "_open_mode", lambda label: None)
    assert r.tower() == routine.DONE
    assert r.device.taps == [(720, 2417), (465, 1965), (720, 2417), (717, 2330)]


def test_press_taps_again_when_the_tap_did_not_register(monkeypatch):
    monkeypatch.setattr(routine, "PRESS_RETAP_AFTER", 0)
    r = make([tower(2), tower(2), LOADING])
    r._press(Text("Challenge", 620, 2395, 820, 2440))
    assert r.device.taps == [(720, 2417), (720, 2417), (720, 2417)]


def test_press_does_not_tap_again_once_the_next_screen_shows(monkeypatch):
    monkeypatch.setattr(routine, "PRESS_RETAP_AFTER", 0)
    panel = tower(2) + [Text("Arena Challenge", 500, 300, 900, 350)]  # the button stays visible under it
    r = make([panel])
    r._press(Text("Challenge", 620, 2395, 820, 2440), lambda texts: any(t.text == "Arena Challenge" for t in texts))
    assert r.device.taps == [(720, 2417)]


def named_skill_screen(chosen, needed, cards):
    """Skill pick with (rarity, name, description) cards."""
    texts = [Text("Select a Skill to learn!", 400, 560, 1040, 600)]
    for i, (rarity, name, desc) in enumerate(cards):
        y = 755 + 306 * i
        texts += [Text(rarity, 280, y - 15, 360, y + 15), Text(name, 465, y + 20, 900, y + 60),
                  Text(desc, 465, y + 90, 1000, y + 130)]
    return texts + [Text(f"Learn Skills ({chosen}/{needed})", 700, 2130, 1080, 2170)]


def test_dojo_and_raid_skill_picks_follow_the_build(tmp_path):
    from roguebot.build import Build
    from roguebot.skills import Catalog, MAGIC
    cards = [("Mythic", "Super Flash", "At the start of combat, Stun all enemies."),
             ("Common", "Fire Ball", "Every 2 rounds, cast a Fireball."),
             ("Legendary", "Glass Cannon", "ATK up, Max HP down."),
             ("Common", "Ice Shard", "Every 2 rounds, cast an Icicle.")]
    r = make([named_skill_screen(0, 2, cards), named_skill_screen(1, 2, cards), named_skill_screen(2, 2, cards),
              [Text("DEFEAT", 600, 880, 840, 940), Text("OK", 680, 2300, 760, 2350)]])
    r.build = Build(nature=MAGIC, order=("fire", "ice", "lightning", "shuriken", "venom", "bleed"))
    r.catalog = Catalog(tmp_path / "skills.json")
    r._fight()
    fire_y, ice_y = 755 + 306 + 90, 755 + 306 * 3 + 90
    assert r.device.taps[:2] == [(800, fire_y), (800, ice_y)]  # magic, fire first: not the rarest cards
    assert set(r.catalog.skills) >= {"fireball", "iceshard", "superflash", "glasscannon"}  # learned by the catalog


def test_run_parts_resumes_after_a_restart_at_the_part_that_broke(monkeypatch):
    r = make([MODES_TOP] * 20)
    calls = []

    def part(name, error=None):
        def run():
            calls.append(name)
            if error:
                raise error
            return routine.DONE
        return run
    for name in ("vip", "daily", "mail", "petbattle", "arena", "dojo", "dive", "patrol", "raid", "donate", "voyage"):
        monkeypatch.setattr(r, name, part(name))
    monkeypatch.setattr(r, "tower", part("tower", RuntimeError("emulator froze")))
    monkeypatch.setattr(r, "dungeon", lambda label: routine.DONE)
    progress = {}
    with pytest.raises(RuntimeError):
        r.run_parts(progress)  # first attempt: the emulator froze in the tower
    assert progress["parts"][-1] == ("dojo", "done") and calls[-1] == "tower"
    calls.clear()
    monkeypatch.setattr(r, "tower", part("tower"))
    results = r.run_parts(progress)  # after the restart: from the tower on, nothing done twice
    assert calls == ["tower", "dive", "raid", "donate", "voyage"]  # the patrol ran before the modes
    assert [p for p, _ in results] == list(routine.PARTS)


def test_a_part_that_keeps_breaking_the_run_is_marked_failed(monkeypatch):
    r = make([MODES_TOP] * 40)
    for name in ("vip", "daily", "mail", "petbattle", "arena", "dojo", "dive", "patrol", "raid", "donate", "voyage", "tower"):
        monkeypatch.setattr(r, name, lambda: routine.DONE)
    monkeypatch.setattr(r, "dungeon", lambda label: (_ for _ in ()).throw(RuntimeError("frozen")))
    progress = {}
    for _ in range(routine.PART_RESTARTS + 1):
        with pytest.raises(RuntimeError):
            r.run_parts(progress)
    with pytest.raises(RuntimeError):  # mines skipped as failed; pets (same fake) breaks next
        r.run_parts(progress)
    assert ("mines", "failed") in progress["parts"]


def test_a_failed_part_left_stuck_restarts_and_resumes_at_the_next_part(monkeypatch):
    """A part that fails where the lobby can't be reached any more (a screen nothing recognizes) used to
    make every following part fail too; now the run restarts the emulator and goes on with the next part."""
    r = make([])
    for part in ("vip", "daily", "mail", "petbattle", "dojo", "tower", "dive", "patrol", "raid", "donate", "voyage"):
        monkeypatch.setattr(r, part, lambda: routine.DONE)
    monkeypatch.setattr(r, "dungeon", lambda label: routine.DONE)
    monkeypatch.setattr(r, "arena", lambda: (_ for _ in ()).throw(NavigationError("Expected the arena screen")))
    monkeypatch.setattr(r, "_back_to_modes", lambda: False)

    def stuck():
        raise NavigationError("Could not reach the Aventura lobby")
    r.nav.go_to_lobby = stuck
    progress = {}
    with pytest.raises(routine.StuckError):
        r.run_parts(progress)
    assert progress["parts"][-1] == ("arena", "failed")
    r.nav.go_to_lobby = lambda: None  # after the restart
    results = r.run_parts(progress)
    assert [p for p, _ in results] == list(routine.PARTS)


def test_tower_keeps_climbing_past_forty_floors(monkeypatch):
    """Seen live 2026-11-16: every floor won and each cleared tower's chest gives the tickets back (19/10),
    so the tower outran the 40-action limit: "Tower did not finish" right on the chest screen."""
    floors = [tower(19), LOADING] + [tower_win(), LOADING] * 9 + [tower_win(next_floor=False), CONGRATS, CONGRATS + CLAIM]
    r = make(floors * 6 + [tower(19), LOADING, DEFEAT])
    monkeypatch.setattr(r, "_open_mode", lambda label: None)
    assert r.tower() == routine.DONE
    assert r.device.taps.count(routine.config.TOWER_CHEST) == 6  # 60 floors, 6 chests


def test_back_to_modes_opens_the_cleared_tower_chest(monkeypatch):
    """The chest screen has no back arrow: a tower part that failed on it left the routine stuck there."""
    monkeypatch.setattr(routine, "close_button", lambda img: None)
    monkeypatch.setattr(routine, "back_arrow", lambda img: (120, 2447) if r._frame is TOWER else None)
    r = make([])
    frames = iter([CONGRATS, CONGRATS + CLAIM, TOWER, MODES_TOP])

    def capture():
        r._frame = next(frames)
        return None, r._frame
    r._capture = capture
    assert r._back_to_modes()
    assert r.device.taps == [routine.config.TOWER_CHEST, (720, 2322), (120, 2447)]  # chest, claim, ←


# --- guild voyages ------------------------------------------------------------------------------

VOYAGE_LOBBY = GUILD_LOBBY + [Text("262,9m", 221, 109, 396, 167)]
GUILD_MAP_HARBOUR = GUILD_MAP + [Text("Viajes", 514, 2147, 680, 2224)]
VOYAGES = [Text("Viajes", 113, 69, 307, 149), Text("Viajes restantes hoy: 0/3", 965, 203, 1398, 251),
           Text("Saqueo", 898, 2470, 1091, 2534)]
VOYAGES_COLLECT = VOYAGES + [Text("Recolectar", 840, 2157, 1150, 2229)]


def plunder(attempts, *ship):
    return [Text("Barcos Rivales", 120, 76, 542, 136), Text(f"Intentos restantes hoy: {attempts}/2", 929, 210, 1397, 256),
            Text("Recarga Gratis", 1108, 1468, 1404, 1526), Text("Saqueo", 897, 2470, 1094, 2536), *ship]


def ship(name, tier, power, done=0):
    return [Text(f"Barco de {name} - llega en 5m 7s", 831, 1605, 1383, 1658), Text(f"Saqueado {done}/2", 990, 1748, 1267, 1796),
            Text(tier, 1072, 1820, 1195, 1887), Text(power, 331, 1874, 450, 1920), Text("Saqueo", 619, 2138, 817, 2207)]


def voyage_routine(monkeypatch, screens):
    labels.set_language("es")
    monkeypatch.setattr(routine.config, "UI_SETTLE", 0)
    monkeypatch.setattr(routine, "ship_spots", lambda img: [(720, 730)])
    r = make(screens)
    r.pressed, r.fights = [], 0
    r._press = lambda button, left=None: r.pressed.append(button.center)
    r._fight = lambda next_floor=False: setattr(r, "fights", r.fights + 1)
    return r


def test_voyages_collect_then_plunder_the_best_weaker_ship(monkeypatch):
    """Seen 2026-12-14: tiers Común (white) < Superior (green) < Raro (blue) < Épico (purple); the › arrow
    steps through the ships and wraps around."""
    common, epic, strong = ship("a", "Común", "2,7m"), ship("biff", "Épico", "24,9m"), ship("z", "Épico", "300m")
    r = voyage_routine(monkeypatch, [VOYAGE_LOBBY, GUILD_MAP_HARBOUR, VOYAGES_COLLECT, CLAIM_ES, CLAIM_ES, VOYAGES,
                                     plunder(1), plunder(1),                 # plunder tab, then the ships' frame
                                     plunder(1, *common),                    # the tapped ship
                                     plunder(1, *epic), plunder(1, *epic),   # › (change, then read)
                                     plunder(1, *strong), plunder(1, *strong),
                                     plunder(1, *common), plunder(1, *common),  # back to the first: all read
                                     plunder(1, *common),                    # select: ›
                                     plunder(1, *epic), plunder(1, *epic),   # the epic one shows
                                     plunder(0)])
    assert r.voyage() == routine.DONE
    assert r.device.taps == [routine.config.GUILD_BUTTON, (597, 2185), (995, 2193), (720, 2320), (994, 2502),
                             (720, 730)] + [routine.config.PLUNDER_NEXT] * 4
    assert r.pressed == [(718, 2172)] and r.fights == 1  # the epic one weaker than us (262,9m), not the stronger epic


def test_plunder_without_a_weaker_ship_uses_the_free_refresh_once(monkeypatch):
    strong = ship("z", "Épico", "300m")
    r = voyage_routine(monkeypatch, [VOYAGE_LOBBY, GUILD_MAP_HARBOUR, VOYAGES,
                                     plunder(1), plunder(1), *[plunder(1, *strong)] * 3,  # one ship: › shows it again
                                     plunder(1), plunder(1), *[plunder(1, *strong)] * 3])  # after the refresh
    monkeypatch.setattr(routine.config, "CHANGE_TIMEOUT", 0)  # one ship: › shows the same one again
    assert r.voyage() == routine.DONE
    assert r.device.taps.count((1256, 1497)) == 1 and r.pressed == []  # "Recarga Gratis" once, no attack


def test_plunder_with_no_attempts_left_reads_no_ship(monkeypatch):
    r = voyage_routine(monkeypatch, [VOYAGE_LOBBY, GUILD_MAP_HARBOUR, VOYAGES, plunder(0)])
    assert r.voyage() == routine.DONE
    assert r.device.taps == [routine.config.GUILD_BUTTON, (597, 2185), (994, 2502)]


def test_voyages_skipped_outside_a_guild_or_without_the_harbour(monkeypatch):
    r = voyage_routine(monkeypatch, [ES_LOBBY])
    assert r.voyage() == routine.SKIPPED and r.device.taps == []
    r = voyage_routine(monkeypatch, [VOYAGE_LOBBY, GUILD_MAP])  # a guild map from before the update
    assert r.voyage() == routine.SKIPPED and r.device.taps == [routine.config.GUILD_BUTTON]


# --- Pet Battles (seen 2026-12-25, Spanish) ---------------------------------------------

PET_LOBBY = [*ES_LOBBY, Text("de Mascotas", 1257, 1192, 1438, 1223)]
PET_TEAM = [Text("Mi fila de mascotas", 450, 100, 990, 150), Text("Optimización", 569, 2387, 869, 2455), Text("Auto", 660, 2450, 780, 2490)]


def pet_main(tickets):
    return [Text("Batallas de", 260, 45, 456, 90), Text("Mi equipo", 279, 263, 456, 310), Text(f"T{tickets}", 1080, 60, 1110, 110),
            Text("Desafiar", 610, 2387, 829, 2445)]


def pet_panel(*powers, own="266,3k", refresh=True):
    rows = [t for i, p in enumerate(powers) for t in (
        Text("Desafiar", 982, 597 + 288 * i, 1159, 649 + 288 * i), Text(p, 770, 670 + 288 * i, 870, 714 + 288 * i),
        Text("1038", 540, 670 + 288 * i, 598, 714 + 288 * i))]
    return [Text("Elige oponente", 510, 340, 930, 400), Text(own, 380, 455, 506, 505), Text("1020", 710, 455, 804, 505), *rows,
            *([Text("Recarga Gratis", 510, 1903, 928, 1984)] if refresh else [])]


WON = [Text("¡VICTORIA!", 520, 860, 920, 940), Text("Confirmar", 533, 2255, 906, 2341)]


def pet_routine(monkeypatch, screens):
    from roguebot import mode_screens
    labels.set_language("es")
    monkeypatch.setattr(routine.config, "UI_SETTLE", 0)
    monkeypatch.setattr(routine, "back_arrow", lambda img: (120, 2447))
    monkeypatch.setattr(routine, "parse_pet_battles", lambda img, texts, ocr: next(
        (mode_screens.PetBattlesScreen(texts[3], texts[1], int(texts[2].text[1:])) for _ in [0]
         if len(texts) == 4 and texts[1].text == "Mi equipo"), None))
    r = make(screens)
    r.device.swipes = []
    r.device.swipe = lambda a, b, duration=0: r.device.swipes.append((a, b))
    return r


def test_pet_battles_optimizes_the_team_then_fights_the_highest_weaker_team(monkeypatch):
    r = pet_routine(monkeypatch, [PET_LOBBY, pet_main(1), PET_TEAM, PET_TEAM, PET_TEAM, pet_main(1),
                                  pet_panel("300k", "264,7k", "100k"), pet_panel("300k", "264,7k", "100k"), WON, pet_main(0)])
    assert r.petbattle() == routine.DONE
    assert r.device.taps == [(1347, 1207), (367, 286), (719, 2421), (120, 2447),  # icon, team, auto, back
                             (719, 2416), (1070, 911), (719, 2298)]              # challenge, 2nd row, confirm
    assert r.device.swipes == []


def test_pet_battles_all_stronger_scrolls_refreshes_then_takes_the_weakest(monkeypatch):
    strong, last = pet_panel("300k", "290k"), pet_panel("290k", "280k")
    r = pet_routine(monkeypatch, [PET_LOBBY, pet_main(1), PET_TEAM, PET_TEAM, PET_TEAM, pet_main(1), strong, strong,
                                  last, strong, last, WON, pet_main(0)])
    assert r.petbattle() == routine.DONE
    assert r.device.swipes == [routine.config.PET_LIST_SCROLL] * 2  # before and after the free refresh
    assert r.device.taps[5:7] == [(719, 1943), (1070, 911)]


def test_pet_battles_without_tickets_leaves_the_team_alone(monkeypatch):
    r = pet_routine(monkeypatch, [PET_LOBBY, pet_main(0)])
    assert r.petbattle() == routine.DONE and r.device.taps == [(1347, 1207)]


def test_pet_battles_missing_from_the_lobby_is_skipped(monkeypatch):
    r = pet_routine(monkeypatch, [ES_LOBBY, ES_LOBBY])
    assert r.petbattle() == routine.SKIPPED
    assert r.device.taps == [] and r.device.swipes == [routine.config.LOBBY_RIGHT_SCROLL]  # its column was scrolled once


# --- Sending ships, the new plunder panel, guild list, dead lobby ------------------------

def test_voyages_send_ships_with_the_strongest_guard(monkeypatch):
    def left(n):
        return [Text("Viajes", 120, 80, 300, 140), Text(f"Viajes restantes hoy: {n}/3", 970, 200, 1390, 250),
                Text("Saqueo", 897, 2470, 1094, 2536)]
    send = [Text("Duración del viaje: 1h 40m", 480, 900, 1040, 950), Text("Zarpar", 846, 1925, 1034, 1997),
            Text("Nueva tirada", 304, 1910, 566, 1952), Text("50", 640, 1912, 690, 1952)]
    choose = [*send, Text("Elegir", 980, 1390, 1120, 1446)]
    guards = [Text("Guardias Aliadas", 480, 500, 960, 556), Text("Elegir", 980, 780, 1120, 836), Text("1,1b", 550, 860, 620, 900),
              Text("Elegir", 980, 1008, 1120, 1064), Text("1,4b", 550, 1088, 620, 1128)]
    r = voyage_routine(monkeypatch, [VOYAGE_LOBBY, GUILD_MAP_HARBOUR, left(1), left(1), choose, guards, send, send, send,
                                     left(0), plunder(0)])
    monkeypatch.setattr(routine, "free_docks", lambda img: [(295, 1158), (720, 1158)])
    assert r.voyage() == routine.DONE
    assert r.device.taps == [routine.config.GUILD_BUTTON, (597, 2185), (295, 1158), (1050, 1036), (995, 2503)]  # the 1,4b guard
    assert r.pressed == [(1050, 1418), (940, 1961)]  # "Elegir", "Zarpar": never the gem reroll


def test_guard_pay_over_the_harbour_is_collected(monkeypatch):
    """Seen 2026-12-15: it hid the plunder tab and the part failed."""
    pay = [Text("Paga del Guardia Aliado", 450, 790, 1000, 850), Text("Recolectar", 600, 1480, 840, 1540)]
    r = voyage_routine(monkeypatch, [VOYAGE_LOBBY, GUILD_MAP_HARBOUR, VOYAGES, pay, plunder(0)])
    assert r.voyage() == routine.DONE
    assert (720, 1510) in r.device.taps


@pytest.mark.parametrize("part", ["raid", "donate", "voyage"])
def test_guild_parts_are_skipped_when_the_guild_list_opens(monkeypatch, part):
    """Seen 2026-12-17: the lobby shows "Gremio" without a guild too; every guild part failed for 20 s."""
    r = voyage_routine(monkeypatch, [VOYAGE_LOBBY, [Text("Lista de Gremios", 480, 450, 960, 510), Text("Crear Gremio", 300, 1780, 690, 1834)]])
    assert getattr(r, part)() == routine.SKIPPED
    assert r.device.taps == [routine.config.GUILD_BUTTON]


def test_a_lobby_that_ignores_taps_restarts_once_and_replays_the_lost_parts(monkeypatch):
    """Seen 2026-12-19: the lobby took no input and 10 parts failed in a row until the restart."""
    r = make([])
    ran = []

    def fake(name):
        def run():
            ran.append(name)
            if name in ("patrol", "petbattle") and ran.count(name) == 1:
                raise routine.LobbyStill("Expected the patrol popup")
            return routine.DONE
        return run
    for part in ("vip", "daily", "mail", "patrol", "petbattle", "arena", "dojo", "tower", "dive", "raid", "donate", "voyage"):
        monkeypatch.setattr(r, part, fake(part))
    monkeypatch.setattr(r, "dungeon", lambda label: routine.DONE)
    monkeypatch.setattr(r, "_back_to_modes", lambda: True)
    progress = {}
    with pytest.raises(routine.StuckError):
        r.run_parts(progress)
    assert [p for p, _ in progress["parts"]] == ["vip", "daily", "mail"]
    assert r.run_parts(progress) == [(p, routine.DONE) for p in routine.PARTS]


def test_a_bag_opened_after_the_tower_is_tapped_away(monkeypatch):
    """Seen 2026-12-17..18: "Bolsa de adepto" + "Toca para continuar" failed the tower and restarted MuMu 10 times."""
    labels.set_language("es")
    r = make([])
    assert r._tap_away([Text("Bolsa de adepto", 600, 250, 860, 300), Text("Toca para continuar", 560, 2335, 875, 2380)])
    assert r.device.taps == [(717, 2357)]


# --- Rewards of an opened bag, anywhere ---------------------------------------------------

@pytest.fixture
def real_screens(ocr, monkeypatch):
    """Routine or Navigator fed with real screenshots, through the real screen reading."""
    from pathlib import Path
    from conftest import fixture_image
    from roguebot.navigation import Navigator
    labels.set_language("es")
    monkeypatch.setattr(routine.time, "sleep", lambda s: None)

    def build(cls, *names):
        frames = iter(names)
        device = FakeDevice()
        device.screenshot = lambda: fixture_image(Path(__file__).parent / "fixtures" / next(frames))
        return Navigator(device, ocr) if cls is Navigator else Routine(device, ocr, FakeNav())
    return build


BAG_CONTINUE = (717, 2357)


@pytest.mark.parametrize("what", ["routine", "navigator"])
def test_a_bag_is_passed_wherever_the_screen_is_read(real_screens, what):
    """Requested 2026-12-25: any reward can hold a bag. Its text blinks: a faded frame is waited out."""
    from roguebot.navigation import Navigator
    bot = real_screens(Navigator if what == "navigator" else Routine,
                       "bag_continue_faded.png", "tower_bag_rewards.png", "modes_list_arena_closed.png")
    _, texts = bot._capture()
    assert routine.is_modes_list(texts) and bot.device.taps == [BAG_CONTINUE]


def test_chest_rewards_never_tap_the_gem_button(real_screens):
    """Its "2980 / Uno más x10" gem button is right above the text (2127..2184)."""
    r = real_screens(Routine, "chest_rewards_gem_button.png", "modes_list_arena_closed.png")
    r._capture()
    (x, y), = r.device.taps
    assert abs(x - 717) < 5 and abs(y - 2355) < 5


def test_a_bag_that_never_goes_away_does_not_hang(real_screens):
    r = real_screens(Routine, *["bag_continue_faded.png"] * routine.config.BAG_FRAMES)
    r._capture()
    assert r.device.taps == []  # no text to tap: nothing is guessed


def test_cards_in_the_mail_are_tapped_away(real_screens):
    """Seen 2026-11-24 and 12-06: they covered the mail popup after "Reclamar todo" and the part failed."""
    r = real_screens(Routine, "mail_cards_continue.png", "mail.png")
    assert r._wait_for(lambda img, texts: routine.mail_claim_all(texts), "mail popup")
    (x, y), = r.device.taps
    assert abs(x - 719) < 5 and abs(y - 2500) < 5


def test_a_reward_over_any_awaited_screen_is_claimed(real_screens):
    """Seen 2026-12-10: "Toca en cualquierlugar para reclamar" (words joined) failed the daily rewards part."""
    r = real_screens(Routine, "power_path_reward.png", "mail.png")
    assert r._wait_for(lambda img, texts: routine.mail_claim_all(texts), "mail popup")
    assert len(r.device.taps) == 1 and abs(r.device.taps[0][1] - 2323) < 5


def test_a_reward_during_a_fight_is_tapped_away():
    labels.set_language("es")
    r = make([[Text("Bolsa de adepto", 600, 250, 860, 300), Text("Toca para continuar", 560, 2335, 875, 2380)], WON])
    assert r._fight().victory and r.device.taps == [(717, 2357), (719, 2298)]
