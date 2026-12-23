"""What the user asked to run, validated from the UI form values."""

from dataclasses import dataclass

from roguebot import config
from roguebot.build import Build
from roguebot.screens import Mode

LATEST = "latest"
STARS = "stars"
BEATEN = "beaten"
PENDING = "pending"  # beaten levels that still miss stars, then the last beaten one
ROUTINE_PARTS = ("daily", "daily_spin", "vip", "mail", "patrol", "arena", "dojo", "tower", "dive",
                 "mines", "pets", "raid", "donate", "vault")


def selected_routine_parts(value: object) -> tuple[str, ...]:
    """Old or malformed settings use all parts. An explicit empty list stays empty."""
    if not isinstance(value, (list, tuple)):
        return ROUTINE_PARTS
    return tuple(part for part in ROUTINE_PARTS if part in value)


@dataclass(frozen=True)
class RunRequest:
    mode: Mode
    level: int | None  # None = last unlocked level (lobby INICIO/LISTO)
    repeat: bool = False  # replay the same level until energy runs out (always, from the UI)
    full: bool = False    # full routine first: modes, guild raid (then the levels)
    build: Build = Build()  # skill preferences for level skill picks and shops
    last_beaten: bool = False  # the level before the last unlocked one (from Desafío de Estrellas)
    pending_stars: bool = False  # levels with missing stars first (star rewards), then the last beaten
    mumu_folder: str = ""  # MuMu Player installation folder (started and Rogue Legend opened on Start)
    loop: bool = False    # keep running: out of energy -> wait for energy -> (routine ->) levels again
    ads: bool = False     # watch ads (energy, x2 rewards, revive, tickets); only for accounts that skip them
    elite_cost: int = 5   # elite energy per run (5, 10 or 15); cheaper means more runs
    skip_fights: bool = False  # paid Skip on mode fights; off, fights play out. Never the grey button.
    routine_parts: tuple[str, ...] = ROUTINE_PARTS
    preferred_role: str = ""
    expedition_limit: int = 1
    expedition_repeat: bool = False

    def __post_init__(self):
        object.__setattr__(self, "routine_parts", selected_routine_parts(self.routine_parts))


def build_request(mode: str, source: str, level: str, full: bool = False, build: Build = Build(),
                  loop: bool = False, mumu_folder: str = "", ads: bool = False,
                  elite_cost: int = 5, skip_fights: bool = False, preferred_role: str = "",
                  expedition_limit: str = "1", expedition_repeat: bool = False,
                  routine_parts: tuple[str, ...] = ROUTINE_PARTS) -> RunRequest:
    """Validate the form values. Raises ValueError with a user-facing message.
    Levels always run until out of energy; `loop` then waits for energy and starts again."""
    if mode == Mode.BOSS_RUSH.value:
        return RunRequest(Mode.BOSS_RUSH, None, build=build, mumu_folder=mumu_folder)
    if mode == Mode.EXPEDITION.value:
        from roguebot.expedition_policy import validate
        if not str(expedition_limit).strip().isdigit():
            raise ValueError("expedition_bad_limit")
        limit = int(expedition_limit)
        validate(preferred_role, limit, expedition_repeat)
        # Expedition cannot inherit routine, energy, ads, purchases or chapter options.
        return RunRequest(Mode.EXPEDITION, None, mumu_folder=mumu_folder,
                          preferred_role=preferred_role, expedition_limit=limit,
                          expedition_repeat=expedition_repeat)
    if elite_cost not in config.ELITE_COSTS:
        elite_cost = config.ELITE_COST_DEFAULT
    common = dict(repeat=True, full=full, build=build, mumu_folder=mumu_folder, loop=loop, ads=ads,
                  elite_cost=elite_cost, skip_fights=skip_fights, routine_parts=routine_parts)
    if source in (LATEST, BEATEN, PENDING):
        return RunRequest(Mode(mode), None, last_beaten=source in (BEATEN, PENDING),
                          pending_stars=source == PENDING, **common)
    if not level.strip().isdigit() or int(level) < 1:
        raise ValueError("bad_level")  # i18n key
    return RunRequest(Mode(mode), int(level), **common)
