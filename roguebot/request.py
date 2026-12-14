"""What the user asked to run, validated from the UI form values."""

from dataclasses import dataclass

from roguebot import config
from roguebot.build import Build
from roguebot.screens import Mode

LATEST = "latest"
STARS = "stars"
BEATEN = "beaten"
PENDING = "pending"  # beaten levels that still miss stars, then the last beaten one
ALTERNATE = "alternate"  # mode choice: one level in normal, the next in elite, and so on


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
    world: str | None = None  # the world whose levels are played (config.WORLDS or CHAOS); None = whichever the game is in
    alternate: bool = False  # after each level switch between normal and elite (`mode` = the one to play next)

    @property
    def chaos(self) -> bool:
        """Play the Portal del Caos node map instead of lobby levels (no mode, no level choice there)."""
        return self.world == config.CHAOS


def build_request(mode: str, source: str, level: str, full: bool = False, build: Build = Build(),
                  loop: bool = False, mumu_folder: str = "", ads: bool = False, world: str = "") -> RunRequest:
    """Validate the form values. Raises ValueError with a user-facing message.
    Levels always run until out of energy; `loop` then waits for energy and starts again."""
    common = dict(repeat=True, full=full, build=build, mumu_folder=mumu_folder, loop=loop, ads=ads,
                  world=world if world in (*config.WORLDS, config.CHAOS) else None, alternate=mode == ALTERNATE)
    if world == config.CHAOS:  # its own node map: mode and level choices don't apply
        return RunRequest(Mode.NORMAL, None, **{**common, "alternate": False})
    mode = Mode.NORMAL if mode == ALTERNATE else Mode(mode)
    if source in (LATEST, BEATEN, PENDING):
        return RunRequest(mode, None, last_beaten=source in (BEATEN, PENDING),
                          pending_stars=source == PENDING, **common)
    if not level.strip().isdigit() or int(level) < 1:
        raise ValueError("bad_level")  # i18n key
    return RunRequest(mode, int(level), **common)
