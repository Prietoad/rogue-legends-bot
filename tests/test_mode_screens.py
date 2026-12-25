"""Full routine screens (modes, arena, tower, mines/pets, guild raid) on real screenshots."""

from pathlib import Path

import cv2
import pytest

from roguebot import labels
from roguebot.mode_screens import (back_arrow, tower_cleared, daily_claim, in_guild, is_modes_list, mail_claim_all, menu_entry, mode_closed,
                                   mode_entry, parse_arena, parse_arena_opponents, parse_dive, parse_dojo,
                                   parse_dungeon_popup, parse_fight_result, parse_raid, parse_skill_choice,
                                   parse_tower, pick_opponent)
from roguebot.screens import close_button
from roguebot.vision import Text, find
from conftest import fixture_image

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(autouse=True)
def _reset_language():
    yield
    labels.set_language(None)


def load(ocr, name):
    labels.set_language("en" if name.startswith("en_") else "es")
    img = fixture_image(FIXTURES / name)
    return img, ocr.read(img)


def test_modes_list(ocr):
    _, texts = load(ocr, "en_modes_list.png")
    assert is_modes_list(texts)
    for label in (labels.ARENA, labels.TOWER, labels.MINES, labels.PETS):
        assert mode_entry(texts, label) is not None, label


def test_modes_list_scrolled_down(ocr):
    _, texts = load(ocr, "en_modes_list_scrolled.png")
    assert is_modes_list(texts)
    assert mode_entry(texts, labels.ARENA) is None  # the routine scrolls back to the top
    assert mode_entry(texts, labels.PETS) is not None


@pytest.mark.parametrize("name", ["en_lobby_normal.png", "en_arena.png", "en_tower.png", "en_mines_ticket.png",
                                  "en_pets_ad.png"])
def test_not_modes_list(ocr, name):
    _, texts = load(ocr, name)
    assert not is_modes_list(texts)


@pytest.mark.parametrize("name, tickets", [("en_arena.png", 5), ("en_arena_4_tickets.png", 4)])
def test_arena_screen(ocr, name, tickets):
    img, texts = load(ocr, name)
    screen = parse_arena(img, texts, ocr)
    assert screen is not None and screen.tickets == tickets
    assert screen.challenge.center[1] > 2300


def test_arena_screen_absent_under_opponent_panel(ocr):
    img, texts = load(ocr, "en_arena_opponents.png")
    assert parse_arena(img, texts, ocr) is None


@pytest.mark.parametrize("name, powers, best", [
    ("en_arena_opponents.png", [201400, 129400, 287700, 70700, 250100], 201400),  # the top row: most points
    ("en_arena_opponents_2.png", [3400000, 316800, 252100, 201400, 339000], 316800),  # 3,4m is stronger: skipped
])
def test_arena_opponents(ocr, name, powers, best):
    _, texts = load(ocr, name)
    panel = parse_arena_opponents(texts)
    assert panel is not None
    assert panel.own_power == 534800
    assert [o.power for o in panel.opponents] == powers
    assert panel.free_refresh is not None
    choice = pick_opponent(panel.own_power, panel.opponents)
    assert choice.power == best
    assert abs(choice.challenge.center[0] - 1071) < 20  # the row's own Challenge button


def test_tower(ocr):
    _, texts = load(ocr, "en_tower.png")
    screen = parse_tower(texts)
    assert screen is not None and screen.tickets == 13
    assert parse_dungeon_popup(texts) is None and parse_raid(texts) is None


@pytest.mark.parametrize("name, difficulty, tickets, challenge, sweep, ad", [
    ("en_mines_no_tickets.png", 18, 0, False, False, True),
    ("en_mines_ticket.png", 18, 1, True, True, False),
    ("en_mines_done.png", 18, 0, True, True, False),  # buttons stay, tickets say 0: done
    ("en_pets.png", 17, 1, True, True, False),
    ("en_pets_ad.png", 17, 0, False, False, True),
])
def test_dungeon_popup(ocr, name, difficulty, tickets, challenge, sweep, ad):
    _, texts = load(ocr, name)
    popup = parse_dungeon_popup(texts)
    assert popup is not None
    assert (popup.difficulty, popup.tickets) == (difficulty, tickets)
    assert (popup.challenge is not None, popup.sweep is not None, popup.ad is not None) == (challenge, sweep, ad)


@pytest.mark.parametrize("name", ["en_mines_ad_reward.png", "en_mines_sweep_reward.png"])
def test_dungeon_reward_popup_is_claimed_not_parsed(ocr, name):
    _, texts = load(ocr, name)
    assert parse_dungeon_popup(texts) is None
    assert find(texts, labels.TAP_TO_CLAIM) is not None


@pytest.mark.parametrize("name, attempts", [("en_raid.png", 1), ("en_raid_done.png", 0)])
def test_raid(ocr, name, attempts):
    _, texts = load(ocr, name)
    screen = parse_raid(texts)
    assert screen is not None and screen.attempts == attempts


@pytest.mark.parametrize("name, chosen, needed, cards", [
    ("en_raid_skills.png", 0, 2, 4),
    ("en_raid_skills_1of2.png", 1, 2, 4),
    ("en_raid_skills_legendary.png", 0, 2, 4),
    ("en_raid_skills_mythic.png", 0, 1, 3),
    ("raid_skill_choice.png", 0, 2, 4),  # Spanish: the prompt also says "aprender"
])
def test_raid_skill_choice(ocr, name, chosen, needed, cards):
    _, texts = load(ocr, name)
    choice = parse_skill_choice(texts)
    assert choice is not None
    assert (choice.chosen, choice.needed, len(choice.cards)) == (chosen, needed, cards)
    assert choice.cards[0][1] < choice.cards[1][1]  # same rarity: top to bottom
    assert 820 < choice.cards[0][1] < 880  # first card body


@pytest.mark.parametrize("name, victory, button", [
    ("en_arena_victory.png", True, "OK"),
    ("en_tower_defeat.png", False, "Tap to Continue"),
    ("en_mines_defeat.png", False, "Tap to Continue"),
    ("en_raid_result.png", False, "OK"),
    ("tower_victory.png", True, "Confirmar"),
])
def test_fight_result(ocr, name, victory, button):
    _, texts = load(ocr, name)
    result = parse_fight_result(texts)
    assert result is not None and result.victory == victory and result.button.text == button
    assert result.next_floor is None


def test_tower_victory_offers_the_next_floor(ocr):
    _, texts = load(ocr, "tower_victory_next_floor.png")
    result = parse_fight_result(texts)
    assert result.victory and result.button.text == "Confirmar"
    assert abs(result.next_floor.center[0] - 972) < 30 and abs(result.next_floor.center[1] - 1965) < 30


def test_tower_screen_with_the_auto_advance_box(ocr):
    """The "Avance automático al siguiente nivel" box (a paid VIP card feature, never tapped) does not
    change the tower screen."""
    _, texts = load(ocr, "tower_auto_advance.png")
    screen = parse_tower(texts)
    assert screen.tickets == 14 and screen.challenge.center[1] > 2350


def test_auto_advance_vip_offer_closes_by_its_text(ocr):
    from roguebot.screens import popup_close
    _, texts = load(ocr, "tower_auto_advance_vip_offer.png")
    assert parse_tower(texts) is None
    assert popup_close(texts).center[1] > 2400


@pytest.mark.parametrize("name", ["en_arena_fight.png", "en_tower_fight.png", "en_raid_fight.png", "en_raid_skills.png"])
def test_fight_in_progress_has_no_result(ocr, name):
    _, texts = load(ocr, name)
    assert parse_fight_result(texts) is None


@pytest.mark.parametrize("name, at", [
    ("en_modes_list.png", (120, 2447)), ("en_arena.png", (120, 2447)), ("en_tower.png", (120, 2447)),
    ("en_raid.png", (120, 2447)), ("en_guild.png", (148, 2304)), ("stars_elite.png", (120, 2449)),
    ("en_lobby_normal.png", None), ("level_board_ready.png", None), ("en_level_fortune_teller.png", None),
    ("en_vip_offer.png", None), ("en_raid_skills.png", None), ("en_tower_defeat.png", None),
])
def test_back_arrow(name, at):
    img = cv2.imread(str(FIXTURES / name))
    found = back_arrow(img)
    assert (found is None) if at is None else (abs(found[0] - at[0]) < 5 and abs(found[1] - at[1]) < 5)


@pytest.mark.parametrize("name", ["en_arena_opponents.png", "en_mines_ticket.png", "en_pets_ad.png"])
def test_mode_popups_close_with_x(name):
    assert close_button(cv2.imread(str(FIXTURES / name))) is not None


@pytest.mark.parametrize("name, member", [
    ("en_lobby_normal.png", True), ("en_lobby_elite.png", True), ("lobby_normal.png", True), ("en_modes_list.png", False),
])
def test_in_guild(ocr, name, member):
    _, texts = load(ocr, name)
    assert in_guild(texts) == member


def test_vip_offer_closes_by_text(ocr):
    """Skip in a mode fight opens this paid offer; it must be closable without touching its price."""
    from roguebot.screens import popup_close
    _, texts = load(ocr, "en_vip_offer.png")
    assert popup_close(texts).text == "Tap anywhere to close"


def test_tower_spanish(ocr):
    """Spanish tower: "Torre de los Héroes", button "Desafío" (not "Desafiar"), tickets "4/10"."""
    _, texts = load(ocr, "tower_4_tickets.png")
    screen = parse_tower(texts)
    assert screen is not None and screen.tickets == 4
    assert screen.challenge.center[1] > 2300


def test_tower_renamed_crimson_tower(ocr):
    """Seen live 2026-12-10: the tower is now "Torre Carmesí 1" (same screen, new style), tickets "11/10"."""
    _, texts = load(ocr, "tower_crimson.png")
    screen = parse_tower(texts)
    assert screen is not None and screen.tickets == 11
    assert screen.challenge.center[1] > 2300


@pytest.mark.parametrize("name", ["en_guild.png", "guild_map.png"])
def test_guild_map_raid_boss(ocr, name):
    """Spanish wraps the label over two lines ("Jefe de" / "Incursión")."""
    _, texts = load(ocr, name)
    boss = find(texts, labels.RAID_BOSS)
    assert boss is not None and 950 < boss.center[0] < 1060 and 1380 < boss.center[1] < 1460


def test_raid_spanish_done(ocr):
    """Spanish: "Asalto de Gremio", "Desafiar" + "Se actualiza en: 12h" once the attempts are used."""
    _, texts = load(ocr, "raid_done.png")
    screen = parse_raid(texts)
    assert screen is not None and screen.attempts == 0


def test_tower_cleared_screen(ocr):
    """After the 10th floor: "Congrats", tap the chest to claim (there is no back arrow on this screen)."""
    _, texts = load(ocr, "en_tower_cleared.png")
    assert find(texts, labels.TOWER_CLEARED) is not None
    assert parse_tower(texts) is None and tower_cleared(texts)


def test_tower_cleared_screen_in_spanish(ocr):
    """Seen live 2026-11-16: "Felicidades por completar Torre de los Héroes 133 / Reclama tu", chest, 19/10 tickets."""
    img, texts = load(ocr, "tower_cleared.png")
    assert tower_cleared(texts) and parse_tower(texts) is None and back_arrow(img) is None


@pytest.mark.parametrize("name", ["tower_4_tickets.png", "en_tower.png", "arena_promotion_popup.png", "tower_victory.png"])
def test_other_screens_are_not_a_cleared_tower(ocr, name):
    _, texts = load(ocr, name)
    assert not tower_cleared(texts)


def test_arena_closed_around_the_daily_reset(ocr):
    _, texts = load(ocr, "modes_list_arena_closed.png")  # "Arena / Abre en 4m"
    assert is_modes_list(texts)
    assert mode_closed(texts, mode_entry(texts, labels.ARENA))
    assert not mode_closed(texts, mode_entry(texts, labels.TOWER))  # "Piso 16-4" below it


def test_arena_open(ocr):
    _, texts = load(ocr, "en_modes_list.png")
    assert not mode_closed(texts, mode_entry(texts, labels.ARENA))


def test_vip_cards_icon_in_the_lobby(ocr):
    from roguebot.mode_screens import vip_cards_icon
    _, texts = load(ocr, "lobby_vip_icon.png")
    icon = vip_cards_icon(texts)
    assert icon and icon.center[0] < 200 and 600 < icon.center[1] < 800


def test_vip_cards_claim_all_never_a_price(ocr):
    from roguebot.mode_screens import vip_cards_icon, vip_claim_all
    _, texts = load(ocr, "vip_cards.png")  # also has "$34,99" / "$6,99" purchase buttons and card "Reclamar"
    button = vip_claim_all(texts)
    assert button and button.norm == "reclamar todo" and button.center[1] > 2300
    assert vip_cards_icon(texts) is None  # the "VIP" on the card is not the lobby icon (x > 250)
    _, lobby = load(ocr, "lobby_vip_icon.png")
    assert vip_claim_all(lobby) is None


def test_guild_hall_and_donation(ocr):
    from roguebot.mode_screens import free_donation, guild_hall_donate
    from roguebot.mode_screens import guild_hall
    _, texts = load(ocr, "guild_map.png")
    assert guild_hall(texts).center[1] < 1100  # "Sala de / Gremio" castle
    _, texts = load(ocr, "guild_map_garbled.png")  # the castle flag over the label: "Sa Slde" (seen 2026-10-16)
    assert 900 < guild_hall(texts).center[1] < 1150  # its second line "Gremio"
    _, texts = load(ocr, "en_guild.png")
    assert guild_hall(texts)  # "GuildHall"
    _, texts = load(ocr, "lobby_normal.png")
    assert guild_hall(texts) is None  # the lobby's own "Gremio" button
    _, texts = load(ocr, "guild_hall.png")
    assert guild_hall_donate(texts).center[1] > 2100
    assert free_donation(texts) is None  # no popup yet
    _, texts = load(ocr, "guild_donation_free.png")
    button = free_donation(texts)
    assert button and button.norm == "gratis"
    _, texts = load(ocr, "guild_donation_paid.png")  # after the free one: a gem price ("25")
    assert find(texts, labels.DONATION_TITLE) and free_donation(texts) is None


def test_arena_opponents_spanish(ocr):
    _, texts = load(ocr, "arena_opponents.png")  # "Desafío de la Arena", "Desafiar", "Recarga Gratis"
    panel = parse_arena_opponents(texts)
    assert panel.own_power == 668800
    assert [o.power for o in panel.opponents] == [3500000, 717100, 107500, 440200, 248400]
    assert panel.free_refresh.norm == "recarga gratis"
    assert pick_opponent(panel.own_power, panel.opponents).power == 107500  # highest row not stronger, not 440,2k


def test_arena_opponents_garbled_power_is_read_from_a_crop(ocr):
    img, texts = load(ocr, "arena_opponents_millions.png")  # full-frame OCR reads the 4th row's "3,3m" as "'mε"
    panel = parse_arena_opponents(texts, img, ocr)
    assert panel.own_power == 9800000
    assert [o.power for o in panel.opponents] == [261500000, 12700000, 4100000, 3300000, 2100000]
    assert all(abs(o.challenge.center[0] - 1071) < 20 for o in panel.opponents)
    assert pick_opponent(panel.own_power, panel.opponents).power == 4100000  # the 3rd row, the first one not stronger


@pytest.mark.parametrize("name", ["en_lobby_normal.png", "en_lobby_elite.png", "en_lobby_guild_popup.png"])
def test_vip_cards_icon_in_the_english_lobby(ocr, name):
    from roguebot.mode_screens import vip_cards_icon
    _, texts = load(ocr, name)  # "VIP / Cards", with "VIP" read as "VIPS"/"LVIP"
    icon = vip_cards_icon(texts)
    assert icon and icon.center[0] < 200 and 600 < icon.center[1] < 800


@pytest.mark.parametrize("name", ["patrol.png", "en_patrol.png"])
def test_patrol_popup(ocr, name):
    from roguebot.mode_screens import parse_patrol
    _, texts = load(ocr, name)
    popup = parse_patrol(texts)
    assert popup and popup.claim.center[0] > popup.quick.center[0]  # Claim (right), Quick Patrol (left)
    assert popup.claim.center[1] < 1900  # never the "VIP Monthly Card" offer below


@pytest.mark.parametrize("name", ["patrol_fast_used_up.png", "en_patrol_fast_used_up.png"])
def test_quick_patrol_used_up(ocr, name):
    from roguebot.mode_screens import parse_patrol, parse_quick_patrol
    img, texts = load(ocr, name)
    assert parse_patrol(texts) is None  # the quick patrol popup covers the patrol popup
    q = parse_quick_patrol(img, texts)
    assert q is not None and q.video is None and q.energy is None  # "Remaining: 0" under both


@pytest.mark.parametrize("name", ["patrol_fast_used_up.png", "en_patrol_fast_used_up.png"])
def test_quick_patrol_with_uses_left(ocr, name):
    from roguebot.mode_screens import parse_quick_patrol
    img, texts = load(ocr, name)
    texts = [Text(t.text.replace(": 0", ": 1"), t.x1, t.y1, t.x2, t.y2) for t in texts]
    q = parse_quick_patrol(img, texts)
    assert q.video.norm in ("gratis", "free") and q.energy.norm == "x10" and q.energy_cost == 10


def test_quick_patrol_energy_option_needs_the_lightning_icon(ocr):
    from roguebot.mode_screens import parse_quick_patrol
    img, texts = load(ocr, "patrol_fast_used_up.png")
    texts = [Text(t.text.replace(": 0", ": 1"), t.x1, t.y1, t.x2, t.y2) for t in texts]
    no_icon = img.copy()
    no_icon[1420:1530, 820:950] = (90, 200, 120)  # plain green button, e.g. a price without the lightning
    assert parse_quick_patrol(no_icon, texts).energy is None


def test_patrol_popups_absent_in_the_lobby(ocr):
    from roguebot.mode_screens import parse_patrol, parse_quick_patrol
    img, texts = load(ocr, "lobby_vip_icon.png")
    assert parse_patrol(texts) is None and parse_quick_patrol(img, texts) is None


@pytest.mark.parametrize("text, seconds", [
    ("tiempo de patrulla: 28:13", 28 * 60 + 13),
    ("patrol time: 01:28", 88),
    ("tiempo de patrulla: 7:50:00", 7 * 3600 + 50 * 60),
    ("patrol time: 08:00:00", 8 * 3600),
    ("tiempo de patrulla", None),
])
def test_patrol_seconds(text, seconds):
    from roguebot.mode_screens import patrol_seconds
    assert patrol_seconds(text) == seconds


@pytest.mark.parametrize("name, seconds", [("patrol.png", 28 * 60 + 13), ("en_patrol.png", 88)])
def test_patrol_popup_reads_the_counter(ocr, name, seconds):
    from roguebot.mode_screens import parse_patrol
    _, texts = load(ocr, name)
    assert parse_patrol(texts).elapsed == seconds


def test_arena_season_promotion_popup_closes_by_text(ocr):
    """A new arena season shows "Felicidades por tu ascenso!" over the arena screen."""
    from roguebot.screens import popup_close
    _, texts = load(ocr, "arena_promotion_popup.png")
    close = popup_close(texts)
    assert close and close.center[1] > 2400


# --- Dojo Battle, Dungeon Dive, lobby menu (daily rewards, mail); seen 2026-10-13 ---

def test_modes_list_has_dojo_and_dive(ocr):
    _, texts = load(ocr, "modes_list_dojo_dive.png")
    assert is_modes_list(texts)
    assert mode_entry(texts, labels.DOJO).center[1] < mode_entry(texts, labels.DIVE).center[1]


def test_dojo_with_a_ticket(ocr):
    img, texts = load(ocr, "dojo.png")
    screen = parse_dojo(img, texts, ocr)
    assert screen.tickets == 1 and screen.challenge is not None and screen.chest is None


def test_dojo_without_tickets_shows_the_progress_chest(ocr):
    img, texts = load(ocr, "dojo_no_tickets_chest.png")
    screen = parse_dojo(img, texts, ocr)
    assert screen.tickets == 0 and screen.challenge is None  # "Se actualiza en" replaces the button
    assert screen.chest.text == "RECLAMAR"


@pytest.mark.parametrize("name", ["modes_list_dojo_dive.png", "dojo_skills.png", "dive.png"])
def test_not_dojo(ocr, name):
    img, texts = load(ocr, name)
    assert parse_dojo(img, texts, ocr) is None


def test_dojo_skill_pick_is_the_raid_skill_pick(ocr):
    _, texts = load(ocr, "dojo_skills.png")
    choice = parse_skill_choice(texts)
    assert choice.needed == 2 and choice.chosen == 0 and len(choice.cards) == 4


@pytest.mark.parametrize("name, tickets", [("dive.png", 1), ("dive_no_tickets.png", 0)])
def test_dive_screen(ocr, name, tickets):
    _, texts = load(ocr, name)
    assert parse_dive(texts).tickets == tickets


@pytest.mark.parametrize("name", ["dojo.png", "dive_modifiers.png", "en_tower.png", "en_arena.png"])
def test_not_dive(ocr, name):
    _, texts = load(ocr, name)
    assert parse_dive(texts) is None


def test_lobby_menu_entries(ocr):
    _, texts = load(ocr, "lobby_menu.png")
    assert menu_entry(texts, labels.MENU_MAIL).text == "Correo"
    assert menu_entry(texts, labels.MENU_DAILY).center[1] > 1000


def test_lobby_without_menu_has_no_entries(ocr):
    _, texts = load(ocr, "daily_rewards.png")  # the lobby's "Recompensas de Capítulo" is not the menu
    assert menu_entry(texts, labels.MENU_MAIL) is None


def test_daily_rewards_popup_and_web_page(ocr):
    _, texts = load(ocr, "daily_rewards.png")
    assert daily_claim(texts).text == "Reclamar"  # not "Introducir Código"
    _, texts = load(ocr, "daily_rewards_web.png")
    assert find(texts, labels.DAILY_WEB_CLAIM) is not None
    _, texts = load(ocr, "daily_rewards_store.png")  # the store itself: nothing to claim there
    assert find(texts, labels.DAILY_WEB_CLAIM) is None and daily_claim(texts) is None


def test_mail_claims_all_never_deletes(ocr):
    _, texts = load(ocr, "mail.png")
    assert mail_claim_all(texts).text == "Reclamar todo"
    _, texts = load(ocr, "lobby_menu.png")
    assert mail_claim_all(texts) is None


@pytest.mark.parametrize("name, tap", [
    ("dive_defeat.png", (720, 2144)),        # a Dungeon Dive run left on its end screen
    ("tower_victory.png", (720, 1967)),      # mode fight result
    ("level_victory.png", (720, 2220)),
    ("en_lobby_normal.png", None), ("en_tower.png", None), ("level_board_ready.png", None),
])
def test_go_to_lobby_leaves_result_screens(ocr, name, tap):
    from roguebot.navigation import Navigator
    img, texts = load(ocr, name)
    found = Navigator._end_button(img, texts)
    assert (found is None) if tap is None else (abs(found[0] - tap[0]) < 20 and abs(found[1] - tap[1]) < 20)


# --- guild voyages (seen 2026-12-14) ------------------------------------------------------------

def test_guild_map_harbour_label(ocr):
    from roguebot.mode_screens import voyages_label
    _, texts = load(ocr, "guild_map_voyages.png")
    harbour = voyages_label(texts)
    assert harbour.text == "Viajes" and abs(harbour.center[0] - 597) < 30 and abs(harbour.center[1] - 2185) < 30


@pytest.mark.parametrize("name", ["guild_map.png", "guild_map_garbled.png", "en_guild.png"])
def test_guild_map_before_the_voyages_has_no_harbour(ocr, name):
    from roguebot.mode_screens import voyages_label
    _, texts = load(ocr, name)
    assert voyages_label(texts) is None


def test_voyages_screen_with_a_ship_back(ocr):
    from roguebot.mode_screens import parse_plunder, parse_voyages
    _, texts = load(ocr, "voyage_collect.png")
    screen = parse_voyages(texts)
    assert screen.voyages_left == 0 and screen.collect.text == "Recolectar"
    assert screen.plunder_tab.center[1] > 2400 and parse_plunder(texts) is None


def test_voyages_screen_with_nothing_to_collect(ocr):
    from roguebot.mode_screens import parse_voyages
    _, texts = load(ocr, "voyage_none_left.png")
    screen = parse_voyages(texts)
    assert screen.voyages_left == 0 and screen.collect is None and screen.plunder_tab is not None


def test_plunder_screen_before_a_ship_is_tapped(ocr):
    from roguebot.mode_screens import parse_plunder, parse_voyages, ship_spots
    img, texts = load(ocr, "plunder_ships.png")
    screen = parse_plunder(texts)
    assert screen.attempts == 0 and screen.ship is None and screen.free_refresh.text == "Recarga Gratis"
    assert parse_voyages(texts) is None
    spots = ship_spots(img)
    assert len(spots) == 8  # every ship, one spot each
    for x, y in [(300, 710), (720, 710), (1135, 710), (520, 920), (920, 920), (300, 1120), (720, 1120), (1135, 1120)]:
        assert any(abs(x - sx) < 60 and abs(y - sy) < 120 for sx, sy in spots), (x, y)


@pytest.mark.parametrize("name, tier, power", [("plunder_ship_epic.png", "epico", 24_900_000),
                                               ("plunder_ship_superior.png", "superior", 26_300_000),
                                               ("plunder_ship_rare.png", "raro", 231_800_000),
                                               ("plunder_ship_common.png", "comun", 2_700_000)])
def test_rival_ship_panel(ocr, name, tier, power):
    from roguebot.mode_screens import parse_plunder
    img, texts = load(ocr, name)
    ship = parse_plunder(texts, img, ocr).ship
    assert labels.SHIP_TIERS[ship.tier].variants[0] == tier and ship.power == power
    assert not ship.plundered and ship.button.text == "Saqueo" and ship.button.center[1] < 2300  # not the tab
    assert ship.name.startswith("barco de ")


def test_rival_ships_are_told_apart_by_tier_and_power(ocr):
    from roguebot.mode_screens import parse_plunder
    epic, common = (parse_plunder(load(ocr, n)[1]).ship for n in ("plunder_ship_epic.png", "plunder_ship_common.png"))
    assert epic.id != common.id and epic.id == parse_plunder(load(ocr, "plunder_ship_epic.png")[1]).ship.id


def test_pick_ship_best_tier_weaker_than_us():
    from roguebot.mode_screens import Ship, pick_ship
    def ship(tier, power, plundered=False):
        return Ship("barco de x", tier, power, plundered, None)
    ships = [ship(3, 14_400_000), ship(3, 231_800_000), ship(2, 24_900_000), ship(4, 26_300_000), ship(5, 2_700_000)]
    assert pick_ship(262_900_000, ships) == 2                # the epic one
    assert pick_ship(20_000_000, ships) == 0                 # epic too strong: the weakest rare
    assert pick_ship(2_000_000, ships) is None               # all stronger
    assert pick_ship(262_900_000, [ship(2, 1, plundered=True), ship(5, 1)]) == 1  # plundered 2/2: skipped
    assert pick_ship(262_900_000, [ship(None, 1), ship(4, None), ship(5, 1)]) == 2  # unread tier/power: skipped
    assert pick_ship(24_900_000, [ship(2, 24_900_000)]) is None  # equal power is not weaker


@pytest.mark.parametrize("name, power", [("lobby_normal.png", 496_600), ("lobby_heliora_normal.png", 28_800_000),
                                         ("en_lobby_normal.png", 522_500)])
def test_own_power_in_the_lobby(ocr, name, power):
    from roguebot.mode_screens import parse_own_power
    _, texts = load(ocr, name)
    assert parse_own_power(texts) == power


def test_pet_battles_screens(ocr):
    from roguebot.mode_screens import parse_pet_battles, parse_pet_opponents, pet_battles_icon
    img, texts = load(ocr, "pet_battles.png")
    screen = parse_pet_battles(img, texts, ocr)
    assert screen.tickets == 3 and screen.team.text == "Mi equipo" and screen.challenge.center[1] > 2300
    assert parse_pet_opponents(texts) is None and parse_arena(img, texts, ocr) is None
    _, texts = load(ocr, "pet_battles_team.png")
    assert find(texts, labels.PET_AUTO).center[1] > 2300
    _, texts = load(ocr, "pet_battles_victory.png")
    assert parse_fight_result(texts).victory
    _, texts = load(ocr, "lobby_vip_icon.png")
    assert pet_battles_icon(texts) is None  # before the update


def test_pet_battles_opponents(ocr):
    from roguebot.mode_screens import parse_pet_battles, parse_pet_opponents
    img, texts = load(ocr, "pet_battles_opponents.png")
    panel = parse_pet_opponents(texts, img, ocr)
    assert panel.own_power == 266_300 and panel.free_refresh is not None
    assert [o.power for o in panel.opponents] == [264_700, 268_400, 267_900, 268_400]  # the powers, not the rank scores
    assert pick_opponent(panel.own_power, panel.opponents).challenge.center[1] < 700
    assert parse_pet_battles(img, texts, ocr) is None and parse_arena_opponents(texts) is None


@pytest.mark.parametrize("name, left, docks", [("voyage_docks_free.png", 3, 2), ("voyage_one_sailing.png", 2, 1),
                                               ("voyage_none_left.png", 0, 0), ("voyage_collect.png", 0, 0)])
def test_free_docks(ocr, name, left, docks):
    from roguebot.mode_screens import free_docks, parse_voyages
    img, texts = load(ocr, name)
    assert parse_voyages(texts).voyages_left == left
    spots = free_docks(img)
    assert len(spots) == docks and all(x < 1000 for x, _ in spots)  # never the paid third dock


def test_voyage_send_dialog_and_guards(ocr):
    from roguebot.mode_screens import free_docks, guard_pay, parse_guards, parse_send, parse_voyages
    img, texts = load(ocr, "voyage_send.png")
    dialog = parse_send(texts)
    assert dialog.sail.text == "Zarpar" and dialog.choose.text == "Elegir"
    assert parse_voyages(texts) is None and free_docks(img) == []
    assert parse_send(load(ocr, "voyage_send_guard.png")[1]).choose is None  # "Cambiar": there is a guard
    _, texts = load(ocr, "voyage_guards.png")
    assert [g.power for g in parse_guards(texts)] == [1_400_000_000, 1_300_000_000, 1_200_000_000, 1_100_000_000, 1_000_000_000]
    assert parse_send(texts) is None
    _, texts = load(ocr, "voyages_guard_pay.png")
    assert guard_pay(texts).text == "Recolectar" and parse_voyages(texts) is None


@pytest.mark.parametrize("name, ship", [("plunder_v2_epic.png", ("montiszen21", 2, 23_500_000)),
                                        ("plunder_v2_common_one_left.png", ("spiro", 5, 527_600_000)),
                                        ("plunder_v2_superior.png", ("kvcprr", 4, 36_000_000)),
                                        ("plunder_v2_rare_strong.png", ("dandyr petrieth", 3, 1_000_000_000))])
def test_plunder_panel_since_the_pet_battles_update(ocr, name, ship):
    """The panel says "Dueño" instead of "Barco de ...", and two sword icons instead of "Saqueado 0/2"."""
    img, texts = load(ocr, name)
    from roguebot.mode_screens import parse_plunder
    found = parse_plunder(texts, img, ocr).ship
    assert (found.name, found.tier, found.power) == ship and not found.plundered and found.button.text == "Saqueo"
    for x0, y0, x1, y1 in ((1215, 1585, 1290, 1660), (1295, 1585, 1370, 1660)):
        img[y0:y1, x0:x1] = (50, 55, 70)  # both swords dark
    assert parse_plunder(texts, img, ocr).ship.plundered
