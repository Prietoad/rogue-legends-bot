"""Read party health and mount meters from Expedition combat frames."""
import re

import numpy as np


PARTY_ROWS = (.31, .50, .68, .86)
HEALTH = r'\d+(?:[.,]\d+)?[kmbt]'
HEALTH_LABEL = re.compile(rf'(?:0|{HEALTH})(?:\({HEALTH}\)){{0,2}}', re.IGNORECASE)


def party_mounts(img, texts):
    """Return a state for each party lane, leaving unreadable lanes unknown."""
    height, width = img.shape[:2]
    candidates = [[] for _ in PARTY_ROWS]
    for text in texts:
        x, y = text.center
        label = re.sub(r'\s', '', text.text)
        if not .10 * width <= x <= .48 * width or not HEALTH_LABEL.fullmatch(label):
            continue
        for slot, row in enumerate(PARTY_ROWS):
            if abs(y / height - row) <= .036:
                state = _gauge_state(img, x, text.y2, label)
                if state != 'unknown':
                    candidates[slot].append(state)
                break
    return tuple(states[0] if len(states) == 1 else 'unknown' for states in candidates)


def _gauge_state(img, x, label_bottom, label):
    height, width = img.shape[:2]
    half = round(.058 * width)
    start = max(0, label_bottom - round(.005 * height))
    end = min(height, label_bottom + round(.025 * height))
    patch = img[start:end, x-half:x+half]
    if patch.size == 0:
        return 'unknown'
    blue, green, red = patch.transpose(2, 0, 1)
    black = (blue <= 32) & (green <= 32) & (red <= 32)
    health = (red > 145) & (green < 112) & (blue < 105)
    mount = (blue >= 135) & (green <= 45) & (red >= 90) & (blue > red)
    shield = (blue >= 130) & (green >= 95) & (red < 125)
    turn = (red >= 145) & (green >= 125) & (blue <= 125)
    bars = (black | health | mount | shield | turn).mean(axis=1) >= .88
    if np.count_nonzero(bars) < max(3, round(.006 * height)):
        return 'unknown'
    if label == '0':
        return 'dead' if not np.any(health[bars]) else 'unknown'
    purple_rows = np.count_nonzero(mount[bars], axis=1)
    if np.count_nonzero(purple_rows >= max(2, round(.004 * width))) >= 2 and '(' in label:
        return 'mounted'
    # A plain HP label and clear gauge with no mount color is only a candidate.
    # The tracker still requires a prior mounted read for this same lane.
    if '(' not in label and not np.any(purple_rows):
        return 'no_mount_meter'
    return 'unknown'
