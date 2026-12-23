"""Static configuration. All coordinates are in device pixels (portrait 1440x2560)."""

ADB_PATH = r"C:\Program Files\Netease\MuMuPlayer\nx_main\adb.exe"
SERIAL = "127.0.0.1:16384"          # default; the real one comes from MuMuManager (adb_host_ip:adb_port)
EMULATOR_BOOT_TIMEOUT = 240          # seconds for MuMu Player to boot Android
EMULATOR_SHUTDOWN_TIMEOUT = 60       # seconds for "shutdown" to close it before its processes are killed
GAME_OPEN_TIMEOUT = 60               # seconds for Rogue Legend to come to the front after launching it
GAME_LOAD_TIMEOUT = 180              # seconds from launching the game to its lobby (splash, loading, popups)
EMULATOR_POLL = 3
ADB_TIMEOUT = 30                     # seconds for one screenshot/tap/swipe; a frozen emulator raises instead of hanging
FREEZE_TIMEOUT = 60                  # no input and the same frame this long: frozen emulator/game -> restart MuMu
FREEZE_THUMB = (36, 64)              # frames are compared at this size (width, height), grey
FREEZE_MIN_DIFF = 0.05               # mean grey difference that counts as a screen change (frozen: 0; sparkles only: ~0.3)
MAX_SAME_ERROR = 3                   # recoveries (MuMu restart) for one error before the bot gives up
PACKAGE = "com.pockethaven.roguelegend"
SCREEN_SIZE = (1440, 2560)  # (width, height) reference resolution; other 9:16 screens are scaled
ASPECT_TOLERANCE = 0.01

# Fixed tap targets (elements without readable text)
AVENTURA_TAB = (720, 2410)   # footer, center tab
ELITE_TOGGLE = (933, 2120)   # skull button right of INICIO/LISTO
LIST_BACK = (120, 2448)      # back arrow at the bottom-left of the star challenge list

# Popups and footer
TUTORIAL_HAND_MIN_SCORE = 0.78  # tutorial hand template: 0.82-0.97 when shown (it blinks), <=0.66 elsewhere
TUTORIAL_TAP_OFFSET = (24, 215)  # from the hand template center to its target ring (the hand bobs ~50 px above it)
TUTORIAL_MAX_STEPS = 8           # hand taps per go_to_lobby (a tutorial chains several steps)
CLOSE_X_MIN_SCORE = 0.9      # template score: ≥0.998 on popups with ✕, ≤0.61 elsewhere
CLOSE_X_SCALES = (0.6, 0.75, 1.25, 1.5, 1.75)  # unknown popups: the ✕ at other sizes
MATCH_SHRINK = 4             # template matching searches at 1/4 size first, then scores at full size
MATCH_PEAKS = 3              # coarse spots scored again at full size
UNKNOWN_POPUP_PATIENCE = 3  # go_to_lobby frames on an unknown popup over the lobby before improvising
POPUP_OUTSIDE_TAP = (720, 2453)  # outside any popup: the dimmed footer's Aventura tab (also the seasonal popups' ✕)
OUTSIDE_TAP_CLEARANCE = 60   # px around it that must hold no popup text
FOOTER_Y = (2380, 2440)
FOOTER_SAMPLES = (((60, 300), (80, 55, 123)), ((330, 570), (107, 80, 74)), ((600, 840), (107, 84, 89)),
                  ((870, 1110), (105, 59, 106)), ((1140, 1380), (95, 86, 91)))  # the 5 tabs when not selected, BGR
FOOTER_MIN_TABS = 4          # the selected tab has another color (Aventura in the lobby, Mascotas, Tienda...)
FOOTER_COLOR_TOLERANCE = 12  # popups darken these to ~(8, 6, 12)

# Top bar
TOP_BAR_MAX_Y = 150
ENERGY_X = (700, 1000)       # x range of the "12/32" energy counter
HP_X = (300, 720)            # heart line "107,2k/152,5k" (current/max). Not the heal option's "39% de HP".

# Energy popup (top bar energy icon)
ENERGY_ICON = (745, 85)
ENERGY_POPUP_CLOSE = (720, 1947)
CHANCES_NUMBER_BELOW = 70   # Spanish: the count sits on its own line under "Intentos Restantes Hoy:"
CHANCES_NUMBER_DX = 150
VIDEO_BELOW_CHANCES = 103    # video button center, below its "Chances Left Today: N" text
VIDEO_YELLOW_MIN_FRACTION = 0.4  # measured: video button 0.71 yellow, gem button 0.0
ENERGY_WAIT_POLL = 300      # loop mode: seconds between energy checks while waiting for energy
MIN_RUN_ENERGY = 5           # cheapest run (normal, or elite at x5)

# Elite start dialog ("Modo Élite")
STAR_ICONS_X = (1245, 1312, 1379)  # the 3 star icons right of a star list card header (filled = earned)
OBJECTIVE_STAR_DX = 66               # objective-row star sits this far left of the condition text
OBJECTIVE_TEXT_X = (250, 500)        # condition lines ("Clear with more than 65% HP"); not the header
OBJECTIVE_CHECK_X = (1080, 1240)     # green check at the right of a completed objective row
OBJECTIVE_CHECK_MIN_FRACTION = 0.08  # share of that window that is the green check (the green words are ~0.02)
STAR_GAP_MAX_MEAN = 100              # dark bar between star icons (~80); cream gaps are ~230
STAR_HEADER_SEARCH = 48              # header text box is not always on the icon row: look this far above and below
MISS_STAR_READS = 2                  # agreeing settled reads before a 1/3 or 2/3 card is started
ZERO_STAR_READS = 3                  # a 0/3 is the misread (cream body, clipped stars): one more agreeing read
ELITE_COSTS = (5, 10, 15)    # energy per run; the window picks one (default the cheapest: more runs)
ELITE_COST_DEFAULT = ELITE_COSTS[0]
ELITE_COST_MINUS = (480, 1747)
ELITE_COST_PLUS = (960, 1747)
ELITE_DIALOG_CLOSE = (720, 2027)
COST_BELOW_START_MAX = 120   # "X5" label sits just below the dialog's INICIO

# Lobby level title ("13. Bosque Embrujado II"): centered, above Start. Side-column
# labels that also look like "N. Name" are further out and must not be pinned.
LOBBY_TITLE_DX = 420
LOBBY_TITLE_ABOVE = (250, 1600)

# Star challenge list geometry
LIST_TOP = 290               # below the "Desafio de Estrella" banner
LIST_BOTTOM = 2300           # above the back / Recompensas footer
HEADER_ABOVE_BUTTON = 384    # card header center is this far above its INICIO/LISTO center
HEADER_HALF_HEIGHT = 60
HEADER_X_RANGE = (20, 1150)  # excludes the star icons on the right
CARD_PITCH = 567             # vertical distance between consecutive card headers
TARGET_HEADER_Y = 700        # where scrolling aims to place the wanted card's header
MAX_DRAG = 1100              # longest single list drag
MIN_DRAG = 150
SCROLL_X = 720
SCROLL_DURATION = 1.0        # slow drags keep Unity's scroll inertia low, so the list moves ~1:1

# In-level
DICE_BUTTON = (720, 2150)                # big red roll button
DICE_REGION = (520, 2020, 920, 2280)     # area sampled to tell red (ready) from grey (rolling)
DICE_RED_MIN_FRACTION = 0.4              # measured: 0.70 ready, ~0 otherwise
DICE_GREEN_MIN_FRACTION = 0.4            # auto-play: lime-green dice, measured 0.50-0.66; normal boards <0.03
AUTO_PLAY_HOLD = 2.0                     # holding the dice this long turns auto-play on (verified live at 2 s)
AUTO_PLAY_RETRIES = 3                    # missed holds in a row (after auto-play worked in the level) before tapping instead
SPEED_BUTTON = (152, 2435)               # bottom-left "» x1" / "» x2" / "» x4" toggle
SPEED_LABEL_X = (60, 280)
SPEED_LABEL_Y = (2390, 2480)             # the button's own label. The yellow x4 badge above it (y~2290) is not this.
SKILL_RARITY_X = (260, 390)              # x range of a skill card's rarity tag center ("Común"...)
SKILL_PICK_RARITY_X = (80, 720)          # level skill rows (icon left); wider than the shop column
SKILL_TAP_BELOW_RARITY = 125             # card center, below its rarity tag
EVENT_TITLE_Y = (1360, 1440)             # tile event title band, e.g. "Carro de Botín Abandonado"
EVENT_TITLE_CENTER_TOLERANCE = 60
EVENT_LABEL_Y = (1750, 1840)             # option labels ("Salir", "Descansar"...)
EVENT_ICON_BELOW_LABEL = 238             # option icon center, below its label
EVENT_COLUMN_X = 160                     # option body text sits in the same column as its label
EVENT_DISABLED_MAX_SATURATION = 70       # mean HSV saturation of a greyed (disabled) option icon: ~34; enabled >=117
CAMPFIRE_HEAL_BELOW = 0.40               # "Un Momento de Descanso": restore HP only under this fraction of max HP
CAMPFIRE_REREADS = 4                     # frames to wait for the upgrade label before tapping the non-heal side
FLIP_CARDS = [(x, y) for y in (1280, 1560, 1840) for x in (299, 579, 859, 1139)]  # 4x3 grid centers
FLIP_FACE_DOWN_MIN_FRACTION = 0.25       # measured: 0.39 face down, 0.08 face up
MONK_SPINS = 2               # Wise Monk / Monje Sabio: always spin twice, then leave
MONK_SPIN_MIN_Y = 2140       # GIRAR/SPIN center is ~2280 (fixtures and live taps). A reading near
                             # y=2080 is the gap above the button: tapping it misses, and the button stays.
MONK_SPIN_SETTLE = 1.2       # seconds before a spin tap whose button is still showing is tried once more
MONK_LEAVE_WAIT = 4.0        # Salir while a spin is still owed: wait for GIRAR to come back
MONK_WAIT_TIMEOUT = 20.0     # any Monk wait (reward, the button coming back, Leave). Then recover.
FIGHT_SKIP_MIN_Y = 2200      # green Skip sits on the fight's bottom bar; "Skip" in a VIP offer is higher
SKIP_LIME_MIN_FRACTION = 0.35  # enabled Skip is lime; the grey one opens a purchase
FORTUNE_TELLER_BACK = (293, 2280)        # back arrow, bottom-left
FORTUNE_ORBS_REGION = (680, 2200, 880, 2360)  # run orbs counter, bottom center
FORTUNE_BUTTON_BELOW_TAG = 583           # a ball's buy button ("x1"/"x2", OCR garbles it) below its "70%" tag
FORTUNE_COST = {100: 1, 70: 1, 40: 2}    # orbs per ball (seen: x1, x1, x2)
FORTUNE_BUYS = ((40, 1), (70, 3))        # per visit, in order: the 40% ball once, then the 70% one 3 times
FORTUNE_RETAP_AFTER = 3                  # a buy spends the orbs at once: still the same count after this -> tap again
SKILL_TEXT_MIN_X = 380                   # skill card name/description start right of the rarity icon
SHOP_PRICE_MIN_X = 1080                  # shop card price buttons (and "SALE!") are right of this
SKILL_NAME_BELOW_TAG = (-10, 70)         # the name line sits right of the rarity tag, this far below its center
SKILL_CARD_HEIGHT = 330                  # band of the last card (others end at the next card's tag)
REROLL_COUNT_BELOW = 110                 # skill pick "(1)" / shop "FREE" sit this far below their button
SHOP_SKILL_FLOOR = 48                    # cheapest skill price seen in a shop; a paid refresh must leave at least this
SHOP_REFRESH_MAX = 50                    # paid shop refresh: 10, 30, 50 are ok; never 70 or more
HP_CROP = (260, 40, 760, 160)            # top-bar heart line, re-read when the full frame garbles max HP
HP_MIN_MAX = 1000                        # a max HP below this (or below the current HP) is a bad read
SKILLS_BUTTON = (1198, 2455)             # HUD skill book. Never a coin-flip or fallback target.
SKILLS_BACK = (161, 2150)                # Skills overlay back arrow, bottom-left
BANDITS_DICE = (720, 2350)               # Captured by Bandits red dice
VENDOR_BODY_ABOVE = 1000                 # blessing text starts ~900px above Sign
VENDOR_BODY_MIN_Y = 1350                 # stop at the speech bubble / CURSES banner
MINER_COL_STEP = 149                     # measured column step on a 1440-wide frame
MINER_ROW_STEP = 145
MINER_STEP_TOLERANCE = 0.15             # a detected step farther than this uses the measured centers
SETTLE_MIN = 0.8                         # card screens: wait until two frames match, at least this long
SETTLE_GAP = 0.4
SETTLE_CAP = 3.0                         # hard cap so a settle wait cannot stall the run
SKILL_REREAD_CAP = 3.0                   # partial skill names: re-read, never reroll, up to this long
EVENT_HARD_CAP = 30.0                    # one event with no HP or text change: take the exit
WATCHDOG_IDLE = 90.0                     # roll, HUD and screen text unchanged: start leaving
WATCHDOG_STOP = 300.0                    # still stuck: end the level so the next one can start
MONEY_REGION = (0, 140, 320, 210)        # in-level coins counter, top-left
DUEL_STAND_AT = 15                       # dice duel: stop rolling at this score
SAME_TAP_TOLERANCE = 25                  # taps this close on the same screen kind count as repeats
DOUBLE_REWARD_TRIES = 2                  # x2 rewards taps per level end before just continuing
MAX_REPEATED_TAPS = 6                    # same screen + same tap this many times in a row...
STUCK_TAP_SECONDS = 10                   # ...and for at least this long -> stuck (taps are fast now)
CHANGE_TIMEOUT = 5                       # seconds to see a tap's effect before deciding again

# Timing (seconds)
POLL_INTERVAL = 0.3          # between captures while waiting (one capture + OCR already takes ~0.9 s)
OCR_THREADS = 4              # every core (-1) took 1.95 s CPU per OCR for 0.43 s; 4 threads 1.48 s for 0.49 s
UNKNOWN_SCREEN_TIMEOUT = 20              # unrecognized for this long -> stop and save a screenshot
EVENT_CLEAR_TIMEOUT = 20                 # after an event choice, an unrecognized screen this long: save it and tap through
EVENT_CLEAR_TAP = (720, 2462)            # "Tap to continue" on level_event_result.png (719, 2462) / en (720, 2461)
UI_SETTLE = 0.7              # after taps; every step re-reads the screen, so this only spares a wasted capture
SCROLL_SETTLE = 0.8          # after a list swipe (the star list also waits for the target card to stop moving)
VIDEO_SETTLE = 3             # after starting a reward video (VIP skips the ad itself)

# Full routine: modes (Arena, Dojo, Tower, Dungeon Dive, Crystal Mines, Pet Kingdom), daily rewards, mail, guild raid
BACK_ARROW_MIN_SCORE = 0.85              # back-arrow template: ~1.0 on menus, <=0.68 elsewhere
MODES_BUTTON = (1350, 2130)              # lobby, bottom-right (its Spanish label "Modos" OCRs badly)
LOBBY_LEFT_ICONS_MAX_X = 250            # lobby left column of icons (Paquete Inicial, Tarjetas VIP, ...)
DONATE_FREE_MAX = 5                      # free donations per visit (seen: 1 per day, then a gem price)
PATROL_CLAIM_AFTER = 2 * 3600            # claim the patrol reward once it holds at least 2 h (the counter stops at 8 h)
PATROL_BUTTONS_Y = (1700, 1850)          # patrol popup: Quick Patrol / Claim row
# Star Challenge sits in the row just above Start (measured 164–196 px above INICIO/START/LISTO/READY,
# ~250 px to its right). Side-column events (Boss Rush, Egg Rush, Wish Challenge) are ~700 px away.
STAR_CHALLENGE_ABOVE = (120, 280)        # how far the label center sits above the Start button center
STAR_CHALLENGE_DX = 450                  # and how close, horizontally
STAR_WORD_ABOVE = 90                     # English OCR: "Star"/"i-Star" is ~40 px above the "Challenge" line
STAR_WORD_DX = 120
CLOSE_X_LIT_MIN = 80                     # mean brightness of a tappable ✕ (~186); the one dimmed under Quick Patrol is ~18
REMAINING_BELOW_BUTTON = (80, 170)        # quick patrol: "Remaining: N" below its button label
QUICK_PATROL_CYAN_MIN = 0.08              # share of cyan (lightning) pixels left of the energy option's "x10"; gem/video: 0
GUILD_BUTTON = (89, 2130)                # lobby, bottom-left book; only tapped when its label is there
GUILD_HALL_LABEL_Y = (900, 1150)         # guild map: the castle's "Sala de / Gremio" label band
ARENA_TICKETS_REGION = (815, 45, 940, 125)  # arena ticket count (top bar); full-frame OCR misses it
ARENA_POWER_Y = (440, 520)               # our power in the opponent panel header
ARENA_POWER_REGION = (300, 440, 680, 520)  # crop to re-read it when full-frame OCR garbles it
ARENA_ROWS_Y = (550, 1900)               # opponent rows: their "Challenge" buttons
ARENA_ROW_POWER_X = (480, 680)           # opponent power (sword icon value), below the row's name
ARENA_ROW_POWER_BELOW = (30, 130)        # its y offset from the row's "Challenge" button
TOWER_CHEST = (720, 1240)                # "Congrats" screen after clearing a whole tower: the reward chest
DUNGEON_TICKETS_Y = (1650, 1780)         # Crystal Mines / Pet Kingdom popup: tickets "1/2"
SKILL_CARD_TAP_BELOW_RARITY = 90         # raid skill cards: tap point below the rarity tag
SKILL_CARD_TAP_X = 800
MODE_SUBTITLE_BELOW = 150  # px from a mode card title to its subtitle line ("Abre en 4m", "Piso 16-4")
MODES_SCROLL_UP = ((720, 700), (720, 2000))  # finger drags down = list scrolls up
MODES_MAX_SCROLLS = 3
MODE_FIGHT_TIMEOUT = 240                 # one mode/raid fight, seconds
FIGHT_LOADING_WAIT = 90                  # extra seconds a Loading screen may last before a fight is a fail
WEB_PAGE_TIMEOUT = 25                    # daily-reward store page (it keeps loading after the first paint)
WEB_CONTENT_TIMEOUT = 12                 # Collect / Collected / Back, after the page shell is up
WEB_POPUP_TIMEOUT = 8                    # Collected or You won dialog
WHEEL_SPIN_TIMEOUT = 12                  # wheel popup and its spin animation
WEB_SCROLLS = 12                         # scrolls down the shop; it stops early once the page stops moving
WEB_SCROLL_DOWN = ((720, 1700), (720, 700))  # finger moves up: the page scrolls down
WEB_COLLECT_PATIENCE = 4.0               # look for Collect with no scroll; Claim Now lands on Daily Rewards
WEB_COLLECT_SCROLLS = 5                  # small steps after that. A full-page swipe scrolls past the section.
WEB_SCROLL_DOWN_SMALL = ((720, 1450), (720, 1150))  # 300 px
WEB_SCROLL_UP_SMALL = ((720, 1150), (720, 1450))    # back up when the heading has left the screen
WEB_NAV_MIN_Y = 2280                     # bottom shop tabs (Daily Rewards, Daily Wheel); the section buttons sit above
MAX_MODE_ACTIONS = 40                    # taps within one mode before giving up
DOJO_TICKETS_REGION = (1270, 45, 1420, 130)  # dojo ticket count (top-right); full-frame OCR misses it
# Boss Rush ticket numeral, top-right of the pre-fight header. Measured on the stage 3
# and stage 4 screenshots ("9" at y 42-80, "11" at y 30-77). Full-frame OCR can omit it.
BOSS_RUSH_TICKETS_REGION = (1310, 16, 1415, 112)
DOJO_CHEST_Y = (2000, 2250)              # dojo progress chest "RECLAMAR" ("Intenta el Dojo N veces")
DOJO_TITLE_MAX_Y = 400                   # dojo screen title (the modes list card says the same, lower)
MENU_BUTTON = (80, 310)                  # lobby, top-left ≡ (unlabeled): Correo, Recompensas Diarias...
MENU_MAX_X = 700                         # menu panel entries (left of the lobby's level title)
BROWSER_BACK_MAX = 5                     # Back presses to leave the web store and return to the game
OTHER_APP_AD_TAP = (720, 1280)           # an emulator ad for another app that only closes by tapping it
OVERLAY_CHECK_INTERVAL = 10              # seconds between checks for ads drawn over the game (dumpsys, ~0.1 s)
OVERLAY_KEEP = ("android", "com.android.systemui", PACKAGE)  # overlay windows never closed
