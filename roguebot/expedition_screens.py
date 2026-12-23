"""Expedition perception in image coordinates; never resize evidence crops into full frames."""
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
import re
import cv2
import numpy as np
from roguebot import labels as L
from roguebot.expedition_mounts import party_mounts
from roguebot.vision import normalize

E = L.EXPEDITION_UI
from roguebot.expedition_policy import RANKS, Node, NODE_ORDER


def key(s):
    return re.sub(r'[^a-z0-9]', '', normalize(s))


@dataclass(frozen=True)
class Observation:
    kind: str
    target: tuple[int, int] | None = None
    offers: tuple = ()  # (canonical name, OCR-derived target)
    nodes: tuple[Node, ...] = ()
    progress: str = ''
    unknown_offers: tuple = ()
    path_reason: str = ''
    mounts: tuple[str, ...] = ()
    queue_action: str = 'match'


def exact(texts, s):
    return next((t for t in texts if key(t.text) == key(s)), None)


def contains(texts, s):
    return any(key(s) in key(t.text) for t in texts)


def belongs(texts):
    """Conservative boundary guard, including choices and map crops lacking a title."""
    return (contains(texts, E['party']) or contains(texts, E['finding'])
            or (exact(texts, E['combat']) is not None and contains(texts, E['round']))
            or contains(texts, E['break'])
            or sum(key(t.text) in {key(s) for s in NODE_ORDER} for t in texts) >= 2
            or (sum(key(t.text)==key(E['legendary']) for t in texts) >= 2
                and any(exact(texts, s) for s in RANKS['Striker']))
            )


@lru_cache
def template(name):
    return cv2.imread(str(Path(__file__).parent/'templates'/name))


def icon(img, name):
    """Search stable artwork, independent of timer, badge, location and reference resolution."""
    original = template(name)
    if original is None:
        return None
    h, w = img.shape[:2]
    best, center = .86, None
    # Templates come from original near-750px-wide evidence. Scale to actual frame width.
    for adjustment in (.92, 1., 1.08):
        scale = w / 749 * adjustment
        small = cv2.resize(original, None, fx=scale, fy=scale)
        th, tw = small.shape[:2]
        if th > h or tw > w:
            continue
        scores = cv2.matchTemplate(img, small, cv2.TM_CCOEFF_NORMED)
        _, score, _, (x, y) = cv2.minMaxLoc(scores)
        if score > best:
            best, center = score, (x+tw//2, y+th//2)
    return center


def yellow(img, t):
    # Verify button color around the OCR text; a text-only Match cannot authorize input.
    h, w = img.shape[:2]
    pad = max(4, w//50)
    patch = img[max(0,t.y1-pad):min(h,t.y2+pad), max(0,t.x1-pad):min(w,t.x2+pad)]
    if not patch.size:
        return False
    hsv = cv2.cvtColor(patch, cv2.COLOR_BGR2HSV)
    return float(np.mean((hsv[:,:,0]>=15)&(hsv[:,:,0]<=40)&(hsv[:,:,1]>140)&(hsv[:,:,2]>150))) > .15


def ready_button(img, texts):
    """Find a Ready label inside a full-size party footer button."""
    height, width = img.shape[:2]
    footer = round(.90 * height)
    labels = [t for t in texts if key(t.text) == key(E['ready'])
              and t.center[1] >= footer and .32 * width <= t.center[0] <= .68 * width]
    if len(labels) != 1:
        return None
    hsv = cv2.cvtColor(img[footer:], cv2.COLOR_BGR2HSV)
    fill = cv2.inRange(hsv, (13, 125, 150), (88, 255, 255))
    contours, _ = cv2.findContours(fill, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    x, y = labels[0].center
    for contour in contours:
        left, top, button_width, button_height = cv2.boundingRect(contour)
        if (.20 * width <= button_width <= .53 * width
                and .026 * height <= button_height <= .079 * height
                and left < x < left + button_width and top < y - footer < top + button_height
                and cv2.contourArea(contour) >= .65 * button_width * button_height):
            return x, y
    return None


def recognize(img, texts, *, expedition_context=False):
    """Shared stat offers need a current-run anchor, not merely a selected UI mode.

    The runner supplies context only after a verified Expedition queue/matchmaking/
    combat state. Normal farming never supplies it. Cropped stat evidence alone
    proves offer semantics, not which mode owns the screen.
    """
    party = contains(texts, E['party'])
    proceed = exact(texts, E['continue'])
    if party and proceed:
        for result in ('victory', 'defeat'):
            if contains(texts, E[result]):
                return Observation(result, proceed.center)
    claim = exact(texts, E['claim'])
    if party and exact(texts, E['rewards']) and claim:
        return Observation('rewards', claim.center)
    if contains(texts, E['finding']):
        return Observation('matchmaking')  # elapsed time/slot names never renew deadline
    if contains(texts, E['break']):
        return Observation('campfire')
    if exact(texts, E['combat']) and contains(texts, E['round']):
        round_text = next((t.norm for t in texts if t.norm.startswith(normalize(E['round']))), '')
        counter = re.search(r'(\d+)\s*/\s*(\d+)', round_text)
        progress = f'{int(counter[1])}/{int(counter[2])}' if counter else ''
        return Observation('combat', progress=progress, mounts=party_mounts(img, texts) if progress else ())
    if exact(texts, 'Loading') or exact(texts, 'Cargando'):
        return Observation('loading')
    countdown = next((re.fullmatch(L.EXPEDITION_MOVING_COUNTDOWN, key(t.text)) for t in texts
                      if re.fullmatch(L.EXPEDITION_MOVING_COUNTDOWN, key(t.text))), None)
    if countdown and (expedition_context or sum(key(t.text) in {key(s) for s in NODE_ORDER} for t in texts) >= 2):
        # Explicit automatic advance beats node labels; highlight alone authorizes no vote.
        return Observation('countdown', progress=str(int(countdown[1])))
    match = exact(texts, E['match'])
    if party and match and yellow(img, match):
        return Observation('queue', match.center)
    if party and (ready := ready_button(img, texts)) is not None:
        return Observation('queue', ready, queue_action='ready')
    if contains(texts, E['searching']) and exact(texts, E['ready']):
        return Observation('matchmaking')
    if party and contains(texts, E['exchange']) and contains(texts, E['event']):
        target = icon(img, 'expedition-entry.png')
        return Observation('hub', target)
    # Skill names are exact modulo spacing/punctuation, never description substring matches.
    # Require offer context; Codex pages are deliberately read-only.
    if not contains(texts, E['codex']):
        offers = card_targets(img, texts, RANKS['Striker'])
        legendary = sum(key(t.text)==key(E['legendary']) for t in texts)
        if offers and legendary >= 2:
            return Observation('treasure', offers=offers, unknown_offers=unknown_names(texts, 'Legendary', dict(offers), img.shape[1]))
        if (party or expedition_context) and contains(texts, E['power']) and contains(texts, E['select']):
            stats = card_targets(img, texts, ('ATK Up', 'Max HP Up', 'DEF Up'))
            return Observation('elite', offers=stats, unknown_offers=unknown_names(texts, 'Common', dict(stats), img.shape[1]))
        if legendary >= 2 and contains(texts, E['select']):
            return Observation('treasure')
    nodes = tuple(Node(name, *t.center) for t in texts for name in NODE_ORDER if key(t.text)==key(name))
    if contains(texts, 'Tap to vote for your desired room') and contains(texts, 'Automatically go in'):
        # An open vote is actionable evidence even if OCR missed every room label.
        nodes, reason = highlighted_vote_nodes(img, nodes)
        return Observation('path', nodes=nodes, path_reason=reason)
    if nodes:
        return Observation('path', nodes=nodes, path_reason=f'prompt_missing; candidate_count={len(nodes)}')
    if exact(texts, E['adventure']) and exact(texts, E['start']) and contains(texts, E['patrol']):
        return Observation('lobby', icon(img, 'expedition-lobby.png'))
    return Observation('unknown')


def card_targets(img, texts, names):
    """Aim inside the card body, below the title and away from the info button."""
    height, width = img.shape[:2]
    return tuple((name, (width // 2, min(height - 1, title.center[1] + round(.06 * width))))
                 for name in names if (title := exact(texts, name)))


def highlighted_vote_nodes(img, nodes):
    """Identify bright purple room backgrounds during the explicit vote prompt."""
    height, width = img.shape[:2]
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    # The selectable panels use bright lavender. Dark room art and dashed
    # paths are well below this brightness, including on the unselected map.
    mask = cv2.inRange(hsv, (122, 72, 175), (136, 150, 255))
    unassigned = mask.copy()
    highlighted = []
    for node in nodes:
        # Elite/Campfire labels are shifted by the reward or heart badge.
        center = node.x - round(.028 * width) if node.kind in ('Elite Battle', 'Campfire') else node.x
        outer = round(.080 * width)
        inner = round(.038 * width)
        top = node.y - round(.077 * height)
        bottom = node.y - round(.020 * height)
        if top < 0 or bottom > height or center - outer < 0 or center + outer > width:
            continue
        left = mask[top:bottom, center - outer:center - inner]
        right = mask[top:bottom, center + inner:center + outer]
        if min(np.count_nonzero(left) / left.size, np.count_nonzero(right) / right.size) < .25:
            continue
        highlighted.append(node)
        # Remove this panel, leaving any unreadable highlighted room visible
        # to the check below. Include the ends of the hexagon outside the strips.
        radius = round(.093 * width)
        unassigned[max(0, node.y - round(.108 * height)):node.y,
                   max(0, center - radius):center + radius] = 0

    if not highlighted:
        return nodes, 'purple_highlight_missing'
    # A substantial remaining lavender panel can hide a higher-priority room
    # whose OCR label is missing. Small markings and antialiasing do not count.
    top = max(0, min(node.y for node in highlighted) - round(.108 * height))
    bottom = max(node.y for node in highlighted)
    _, _, components, _ = cv2.connectedComponentsWithStats(unassigned[top:bottom])
    if any(area > .00085 * width * height and room_height > .035 * height
           for _, _, _, room_height, area in components[1:]):
        return nodes, 'purple_highlight_unreadable'
    return (tuple(Node(n.kind, n.x, n.y, n in highlighted, n.votes) for n in nodes),
            f'purple_highlight; candidate_count={len(highlighted)}')


def unknown_names(texts, rarity, known, width):
    unknown=[]
    for tag in texts:
        if key(tag.text)!=key(rarity):continue
        candidates=[t for t in texts if t.x1>=tag.x2 and abs(t.center[1]-tag.center[1])<60*width/749]
        title=min(candidates,key=lambda t:abs(t.center[1]-tag.center[1]),default=None)
        if title is None:unknown.append('unreadable')
        elif key(title.text) not in {key(name) for name in known}:unknown.append(title.text)
    return tuple(unknown)
