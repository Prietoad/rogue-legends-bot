package com.diego.roguebot_phone.bot

/**
 * Port of roguebot/config.py. All coordinates are reference pixels (portrait 1440x2560); the phone's
 * screen is mapped to it by [ScreenMap]. Keep the values in sync with config.py.
 */
object Config {
    const val PACKAGE = "com.pockethaven.roguelegend"
    const val SCREEN_W = 1440
    const val SCREEN_H = 2560
    const val GAME_LOAD_TIMEOUT = 180.0     // seconds from opening the game to its lobby
    const val MAX_SAME_ERROR = 3            // recoveries for one error before the bot gives up
    val WORLDS = listOf("everdale", "heliora")  // world names on the map; lobby level titles are "N." in the first, "2-N." in the second
    const val CHAOS = "chaos"  // the world choice for the Portal del Caos (no lobby levels: its own node map)

    // Fixed tap targets (elements without readable text)
    val AVENTURA_TAB = P(720, 2410)
    val ELITE_TOGGLE = P(933, 2120)
    val LIST_BACK = P(120, 2448)

    // Popups and footer
    const val TUTORIAL_HAND_MIN_SCORE = 0.78
    val TUTORIAL_TAP_OFFSET = P(24, 215)
    const val TUTORIAL_MAX_STEPS = 8
    const val CLOSE_X_MIN_SCORE = 0.9
    val CLOSE_X_SCALES = listOf(0.6, 0.75, 1.25, 1.5, 1.75)  // unknown popups: the ✕ at other sizes
    const val UNKNOWN_POPUP_PATIENCE = 3  // goToLobby frames on an unknown popup over the lobby before improvising
    val POPUP_OUTSIDE_TAP = P(720, 2453)  // outside any popup: the dimmed footer's Aventura tab (also the seasonal popups' ✕)
    const val OUTSIDE_TAP_CLEARANCE = 60  // px around it that must hold no popup text
    val FOOTER_Y = 2380 until 2440
    val FOOTER_SAMPLES = listOf((60 until 300) to intArrayOf(80, 55, 123), (330 until 570) to intArrayOf(107, 80, 74),
        (600 until 840) to intArrayOf(107, 84, 89), (870 until 1110) to intArrayOf(105, 59, 106),
        (1140 until 1380) to intArrayOf(95, 86, 91))  // the 5 tabs when not selected, BGR
    const val FOOTER_MIN_TABS = 4  // the selected tab has another color
    const val FOOTER_COLOR_TOLERANCE = 12

    // Top bar
    const val TOP_BAR_MAX_Y = 150
    val ENERGY_X = 700..1000

    // Energy popup
    val ENERGY_ICON = P(745, 85)
    val ENERGY_POPUP_CLOSE = P(720, 1947)
    const val CHANCES_NUMBER_BELOW = 70
    const val CHANCES_NUMBER_DX = 150
    const val VIDEO_BELOW_CHANCES = 103
    const val VIDEO_YELLOW_MIN_FRACTION = 0.4
    const val ENERGY_WAIT_POLL = 300.0
    const val MIN_RUN_ENERGY = 5

    // Elite start dialog
    val STAR_ICONS_X = listOf(1245, 1312, 1379)
    val ELITE_COSTS = listOf(5, 10, 15)
    val ELITE_COST_MINUS = P(480, 1747)
    val ELITE_COST_PLUS = P(960, 1747)
    val ELITE_DIALOG_CLOSE = P(720, 2027)
    const val COST_BELOW_START_MAX = 120

    // Star challenge list geometry
    const val LIST_TOP = 290
    const val LIST_BOTTOM = 2300
    const val HEADER_ABOVE_BUTTON = 384
    const val HEADER_HALF_HEIGHT = 60
    val HEADER_X_RANGE = 20 to 1150
    const val CARD_PITCH = 567
    const val TARGET_HEADER_Y = 700
    const val MAX_DRAG = 1100
    const val MIN_DRAG = 150
    const val SCROLL_X = 720
    const val SCROLL_DURATION = 1.0

    // In-level
    val DICE_BUTTON = P(720, 2150)
    val DICE_REGION = Region(520, 2020, 920, 2280)
    const val DICE_RED_MIN_FRACTION = 0.4
    const val DICE_GREEN_MIN_FRACTION = 0.4
    const val AUTO_PLAY_HOLD = 2.0
    const val AUTO_PLAY_RETRIES = 3  // missed holds in a row (after auto-play worked in the level) before tapping instead
    val SPEED_BUTTON = P(152, 2435)
    val SPEED_LABEL_X = 60..280
    val SPEED_LABEL_Y = 2390..2480
    val SKILL_RARITY_X = 260..390
    const val SKILL_TAP_BELOW_RARITY = 125
    val EVENT_TITLE_Y = 1360..1440
    const val EVENT_TITLE_CENTER_TOLERANCE = 60
    val EVENT_LABEL_Y = 1750..1840
    const val EVENT_ICON_BELOW_LABEL = 238
    const val EVENT_DISABLED_MAX_SATURATION = 70
    val FLIP_CARDS = listOf(1280, 1560, 1840).flatMap { y -> listOf(299, 579, 859, 1139).map { x -> P(x, y) } }
    const val FLIP_FACE_DOWN_MIN_FRACTION = 0.25
    val FORTUNE_TELLER_BACK = P(293, 2280)
    val FORTUNE_ORBS_REGION = Region(680, 2200, 880, 2360)
    const val FORTUNE_BUTTON_BELOW_TAG = 583
    val FORTUNE_COST = mapOf(100 to 1, 70 to 1, 40 to 2)
    val FORTUNE_BUYS = listOf(40 to 1, 70 to 3)  // per visit, in order: the 40% ball once, then the 70% one 3 times
    const val FORTUNE_RETAP_AFTER = 3.0
    const val SKILL_TEXT_MIN_X = 380
    const val SHOP_PRICE_MIN_X = 1080
    val SKILL_NAME_BELOW_TAG = -10..70
    const val SKILL_CARD_HEIGHT = 330
    const val REROLL_COUNT_BELOW = 110
    val MONEY_REGION = Region(0, 140, 320, 210)
    const val PATH_LABEL_MIN_Y = 2000         // fork cards ("Camino A"/"Camino B") sit at the bottom of the board
    const val PATH_CARD_HALF_WIDTH = 200      // a fork card around its label...
    const val PATH_CARD_HEIGHT = 460          // ...and above it: the picture of where the path leads
    const val PATH_SHOP_MIN_SCORE = 0.8       // shop wagon template on a fork card: 1.0 on the shop card, 0.2 on the statue card
    const val PATH_SHOP_COINS = 76            // coins that make the shop path worth it
    val HP_REGION = Region(380, 30, 760, 130) // in-level HP bar text "7,2m / 10,1m", top bar
    const val REST_BELOW_HP = 0.6             // rest event: rest below this HP share, else train a skill
    const val SHOP_HEAL_BELOW_HP = 0.5        // shop: buy "Curar 30%" below this HP share
    val SHOP_ITEMS_Y = 820..940               // shop stat item labels ("ATQ ↑↑↑", "PS máx. ↑↑", "Curar 30%")
    val SHOP_ITEM_PRICE_BELOW = 50..160       // an item's price under its label
    val SHOP_ITEM_ABOVE = 30..190             // its uses left ("3/3") or "AGOTADO" above the label
    const val SHOP_ITEM_DX = 130
    const val SKILL_PICK_SETTLE_FRAMES = 4    // frames a skill pick may keep changing (cards fly in) before deciding anyway
    val CONTRACT_TEXT_Y = 1380..2260          // cursed vendor: a contract's boon and curse texts, above its "Firmar"
    const val CONTRACT_HALF_WIDTH = 290       // ...and around the button's x
    const val ANVIL_MIN_CHANCE = 40           // blacksmith's anvil: upgrade while the success chance (%) is at least this
    const val MINER_SIZE = 7                  // "Minero de Tesoros": 7x7 tiles
    val MINER_ORIGIN = P(275, 1105)           // center of its top-left tile
    const val MINER_PITCH = 147
    const val MINER_TILE_HALF = 50
    val MINER_DIRT = intArrayOf(80, 122, 171) // an undug tile's mean BGR
    const val MINER_DIRT_TOLERANCE = 20
    const val MINER_EMPTY_DARK = 0.7          // share of near-black pixels of a dug tile with nothing in it
    const val DUEL_STAND_AT = 15
    const val SAME_TAP_TOLERANCE = 25
    const val DOUBLE_REWARD_TRIES = 2
    const val MAX_REPEATED_TAPS = 6
    const val STUCK_TAP_SECONDS = 10.0
    const val CHANGE_TIMEOUT = 5.0

    // Timing (seconds)
    const val POLL_INTERVAL = 0.3
    const val WAIT_SCREEN_FRAMES = 150  // frames in a row (~3 min) on the same tapless screen (auto-play, not a fight) -> stop
    const val UNKNOWN_SCREEN_TIMEOUT = 20.0
    const val BAG_FRAMES = 20  // frames to get past the rewards of an opened bag (Navigator.capture)
    const val UI_SETTLE = 0.7
    const val SCROLL_SETTLE = 0.8
    const val VIDEO_SETTLE = 3.0

    // Full routine
    const val BACK_ARROW_MIN_SCORE = 0.85
    val MODES_BUTTON = P(1350, 2130)
    const val LOBBY_LEFT_ICONS_MAX_X = 250
    const val DONATE_FREE_MAX = 5
    const val PATROL_CLAIM_AFTER = 2 * 3600
    val PATROL_BUTTONS_Y = 1700..1850
    val REMAINING_BELOW_BUTTON = 80 to 170
    const val QUICK_PATROL_CYAN_MIN = 0.08
    val GUILD_BUTTON = P(89, 2130)
    val GUILD_HALL_LABEL_Y = 900 to 1150  // guild map: the castle's "Sala de / Gremio" label band
    val LOBBY_POWER_REGION = Region(100, 100, 420, 175)  // lobby top-left: our power "262,9m" under the name
    // Guild voyages, "Viaje" tab: a free dock shows a lime "+" (the paid third one a ticket with a lock)
    val VOYAGE_DOCKS_Y = 950 to 1350
    val VOYAGE_PLUS_HSV = intArrayOf(34, 170, 170) to intArrayOf(38, 205, 245)
    const val VOYAGE_PLUS_CELLS = 3
    const val VOYAGE_PLUS_MIN = 500
    const val VOYAGE_PLUS_GAP = 200
    val VOYAGE_GUARD_ROWS_Y = 700 to 1800     // allied guard list: rows whole on screen, their "Elegir"
    val VOYAGE_GUARD_POWER_X = 490 to 690     // a guard's power "1,4b"...
    val VOYAGE_GUARD_POWER_BELOW = 40 to 105  // ...this far below the row's "Elegir"
    // Guild voyages, "Saqueo" tab: rival ships on the sea, a panel for the selected one
    val PLUNDER_SEA_Y = 450 to 1350
    val PLUNDER_HULL_HSV = intArrayOf(5, 90, 60) to intArrayOf(22, 255, 230)  // their wooden hulls (the sea is blue)
    const val PLUNDER_HULL_CELLS = 2
    const val PLUNDER_HULL_MIN = 500
    const val PLUNDER_HULL_GAP = 150
    val PLUNDER_PANEL_Y = 1580 to 2300
    val PLUNDER_POWER_REGION = Region(200, 1810, 500, 1950)
    val PLUNDER_NAME_Y = 1750 to 1812  // the defender's name, above the power (panel since 2026-12-25)
    val PLUNDER_SWORDS = listOf(Region(1215, 1585, 1290, 1660), Region(1295, 1585, 1370, 1660))  // red = a plunder left
    const val PLUNDER_SWORD_RED_MIN = 0.2
    val PLUNDER_NEXT = P(1178, 2196)  // the panel's › arrow: the next ship (it wraps around)
    const val PLUNDER_MAX_SHIPS = 12
    val ARENA_TICKETS_REGION = Region(815, 45, 940, 125)
    val ARENA_POWER_Y = 440 to 520
    val ARENA_POWER_REGION = Region(300, 440, 680, 520)
    val ARENA_ROWS_Y = 550 to 1900
    val ARENA_ROW_POWER_X = 480 to 680
    val ARENA_ROW_POWER_BELOW = 30 to 130
    // Pet Battles: its icon in the lobby's right column, its screen and its opponent list
    const val LOBBY_RIGHT_ICONS_MIN_X = 1200
    val LOBBY_RIGHT_SCROLL = P(1350, 1450) to P(1350, 900)  // that column scrolls: drag to its lower icons
    val PET_TICKETS_REGION = Region(1040, 45, 1190, 125)
    val PET_POWER_Y = 445 to 515
    val PET_POWER_REGION = Region(370, 445, 535, 515)
    val PET_ROWS_Y = 580 to 1700           // rows whole on screen; the 5th needs a scroll
    val PET_ROW_POWER_X = 755 to 930       // the value left of it is the rank score
    val PET_ROW_POWER_BELOW = 40 to 105
    val PET_LIST_SCROLL = P(720, 1600) to P(720, 900)
    val TOWER_CHEST = P(720, 1240)
    val DUNGEON_TICKETS_Y = 1650 to 1780
    const val SKILL_CARD_TAP_BELOW_RARITY = 90
    const val SKILL_CARD_TAP_X = 800
    const val MODE_SUBTITLE_BELOW = 150
    val MODES_SCROLL_UP = P(720, 700) to P(720, 2000)
    const val MODES_MAX_SCROLLS = 3
    const val MODE_FIGHT_TIMEOUT = 240.0
    // Portal del Caos node map: the node to play next glows blue; its card shows "Intensidad" and "Inicio" ⚡cost
    val CHAOS_ENERGY_X = 1200..1440
    // A playable node's aura takes its ring's colour: blue (cyan "Normal" node), purple (magenta "Caótico" node), red (boss),
    // each with the aura px it needs (purple path lines reach ~2830 where two meet; gold not seen glowing yet, other gold nodes ≤1460)
    val CHAOS_GLOWS = listOf((intArrayOf(95, 100, 150) to intArrayOf(112, 255, 255)) to 1500,
        (intArrayOf(125, 40, 230) to intArrayOf(160, 200, 255)) to 3200,
        (intArrayOf(160, 60, 180) to intArrayOf(180, 230, 255)) to 800,  // the depth's boss: red-pink
        (intArrayOf(15, 90, 200) to intArrayOf(32, 255, 255)) to 2400)
    const val CHAOS_NODES_TIMEOUT = 15.0  // for the map to settle and its playable nodes to glow
    const val CHAOS_NODE_STILL = 20  // px a node may move between two frames and count as settled
    const val CHAOS_GLOW_CELLS = 9
    const val CHAOS_NODE_GAP = 300
    val CHAOS_MAP_Y = 490 to 2330  // below the purple rank banner, above the bottom buttons
    val CHAOS_COST_ABOVE_START = 20 to 110
    const val CHAOS_MIN_ENERGY = 10
    const val MAX_MODE_ACTIONS = 40
    val DOJO_TICKETS_REGION = Region(1270, 45, 1420, 130)
    val DOJO_CHEST_Y = 2000 to 2250
    const val DOJO_TITLE_MAX_Y = 400
    val MENU_BUTTON = P(80, 310)
    const val MENU_MAX_X = 700
    const val BROWSER_BACK_MAX = 5
    val OTHER_APP_AD_TAP = P(720, 1280)
}
