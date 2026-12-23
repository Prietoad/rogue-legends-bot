"""Pure Expedition decisions. No perception, clocks, device input or inferred strategy."""
from dataclasses import dataclass, field
import json
from pathlib import Path

POLICY = json.loads(Path(__file__).with_name('expedition-policy.json').read_text(encoding='utf-8'))
ROLES = tuple(POLICY['ranks'])
RANKS = POLICY['ranks']
NODE_ORDER = ('Treasure', 'Campfire', 'Battle', 'Elite Battle')
RECOVERY_NODE_ORDER = ('Campfire', 'Treasure', 'Battle', 'Elite Battle')
STAT_ORDER = ('ATK Up', 'Max HP Up', 'DEF Up')
MOUNT_VALIDATION = 'combat-end mount recovery enabled for this test'


def validate(role: str, limit: int, repeat: bool = False) -> None:
    if role not in ROLES:
        raise ValueError('expedition_role_required')
    if type(limit) is not int or limit < 1 or type(repeat) is not bool:
        raise ValueError('expedition_bad_limit')


def choose_skill(role: str, offered):
    if role not in RANKS:
        raise ValueError('expedition_role_required')
    known = [name for name in offered if name in RANKS[role]]
    return max(known, key=RANKS[role].get) if known else None


def choose_stat(offered):
    return next((s for s in STAT_ORDER if s in offered), None)


@dataclass(frozen=True)
class Node:
    kind: str
    x: int
    y: int
    reachable: bool | None = None
    votes: int | None = None


def choose_node(nodes, recovery=False):
    # Missing reachability on any candidate could hide a better node. Reread, never guess.
    if not nodes or any(n.reachable is None for n in nodes):
        return None
    order = RECOVERY_NODE_ORDER if recovery else NODE_ORDER
    known = [n for n in nodes if n.reachable and n.kind in order]
    return min(known, key=lambda n: (order.index(n.kind), -(n.votes or 0), n.x, n.y)) if known else None


@dataclass
class Recovery:
    """Arm Campfire priority after a mount is lost and still missing as combat ends."""
    active: bool = False
    mounted_in_battle: set[int] = field(default_factory=set)
    on_foot: set[int] = field(default_factory=set)
    confirmed_on_foot: set[int] = field(default_factory=set)
    last_combat_at: float | None = None

    def reset(self):
        self.active = False
        self._clear_battle()

    def observe(self, mounts, now):
        if mounts == ('mounted',) * 4:
            self.active = False
        on_foot = set()
        for slot, state in enumerate(mounts):
            if state == 'mounted':
                self.mounted_in_battle.add(slot)
            elif state == 'dead':
                self.mounted_in_battle.discard(slot)
            elif state == 'no_mount_meter' and slot in self.mounted_in_battle:
                on_foot.add(slot)
        self.confirmed_on_foot = on_foot & self.on_foot
        self.on_foot = on_foot
        self.last_combat_at = now

    def finish_battle(self, now):
        # The map and rewards cover the party. Use the last clear combat reads
        # only if the next recognized screen arrived within a short transition.
        fresh = self.last_combat_at is not None and now - self.last_combat_at <= 8
        slots = sorted(self.confirmed_on_foot) if fresh else []
        self._clear_battle()
        if slots:
            self.active = True
        return slots

    def _clear_battle(self):
        self.mounted_in_battle.clear()
        self.on_foot.clear()
        self.confirmed_on_foot.clear()
        self.last_combat_at = None
