"""Isolated, fail-closed Expedition runner. No chapter/routine recovery or spending."""
from datetime import datetime
import json
from copy import deepcopy
import logging
from pathlib import Path
import time
import cv2
from roguebot.expedition_policy import (validate, choose_skill, choose_stat, choose_node, Recovery,
                                        MOUNT_VALIDATION, RANKS, STAT_ORDER, NODE_ORDER, RECOVERY_NODE_ORDER)
from roguebot.expedition_screens import recognize
from roguebot.screens import LevelScreen

log = logging.getLogger(__name__)


class ExpeditionBlocked(Exception):
    """Manual restart required. Must bypass generic retries/recovery."""


# Initial engineering settings, not measured game durations.
DEADLINES = {'matchmaking':180, 'loading':120, 'combat':600, 'campfire':600,
             'countdown':90, 'path':90, 'treasure':90, 'elite':90, 'unknown':90, 'queue':90,
             'lobby':90, 'hub':90, 'victory':90, 'defeat':90, 'rewards':90}


class Session:
    """Replayable transition/input policy. A tap never implies its outcome succeeded."""
    def __init__(self, role, limit=1, repeat=False, dry_run=False, deadlines=None):
        validate(role, limit, repeat)
        self.role, self.limit, self.repeat = role, limit, repeat
        self.dry_run = dry_run
        self.deadlines = {**DEADLINES, **(deadlines or {})}
        self.results = []
        self.phase = 'entry'
        self.pending = None
        self.latch = None
        self.deadline = None
        self.wait_kind = None
        self.room_kind = None
        self.rounds_seen = set()
        self.reread = None
        self.recovery = Recovery()
        self.expedition_context = False
        self.unknown_deadline = None
        self.history = []
        self.pending_action = None
        self.suppressed = set()

    def record(self, event, **fields):
        entry = {"event": event, **deepcopy(fields)}
        self.history.append(entry)
        self.history = self.history[-20:]
        log.info("Expedition %s: %s", event, fields)

    def step(self, o, now):
        kind = o.kind
        fresh_round = (kind == 'combat' and bool(o.progress)
                       and (self.room_kind != 'combat' or o.progress not in self.rounds_seen))
        # OCR may return the first new combat round just as the old transition
        # timer expires. Only verified new, read-only combat progress wins that race.
        combat_resumed = (fresh_round and self.phase in ('matching', 'active')
                          and self.wait_kind in ('loading', 'countdown'))
        if self.pending_action and self.pending_action.get('dispatched') and kind != self.pending_action['kind'] and kind in ('combat','campfire','path','countdown','loading','queue','victory','defeat'):
            self.record('observed outcome', action=self.pending_action, resulting_state=kind,
                        confirmation='fresh screen transition only; acquisition/local vote acknowledgement unverified')
            self.pending_action = None
        if self.deadline is not None and now >= self.deadline and not combat_resumed:
            detail = '; unknown layout is not confirmed movement/loading' if kind == 'unknown' else ''
            raise ExpeditionBlocked(f'Expedition timeout in {self.wait_kind}{detail}; manual restart required')
        if self.deadline is None:
            self.deadline = now + self.deadlines[kind]
            self.wait_kind = kind
        if self.dry_run and kind not in ('lobby','hub','loading','queue','unknown'):
            raise ExpeditionBlocked('Dry run cannot consume an active Expedition')
        if kind == 'unknown':
            # Unclassified does not mean movement/loading. Wait without inputs for
            # the configured grace, capped by the current operation's deadline.
            # Captures, animation, and stale recognized frames cannot renew it.
            if self.unknown_deadline is None:
                self.unknown_deadline = min(self.deadline, now + self.deadlines['unknown'])
                log.warning('Unclassified Expedition transition; no movement/loading evidence; '
                            'waiting without input until %.1f', self.unknown_deadline)
            if now >= self.unknown_deadline:
                raise ExpeditionBlocked('Unknown Expedition layout timeout; movement/loading '
                                        'not verified')
            return None, False
        if kind == 'combat':
            self.expedition_context = True
        if kind in ('lobby', 'hub'):
            if self.phase != 'entry':
                raise ExpeditionBlocked('Unexpected event exit; no chapter recovery allowed')
            if o.target is None:
                self._reread('event artwork target unavailable')
                return None, False
            return self._act(kind, o.target, now), False
        if kind in ('queue', 'matchmaking'):
            if self.pending:
                if self.phase != 'return_queue':
                    raise ExpeditionBlocked('Victory returned without a verified reward claim')
                result = self.pending
                self.results.append(result)
                self.pending = None
                log.info('Expedition finished: %s (run %d)', result.value, len(self.results))
                self.recovery.reset()
                self.phase = 'entry'
                self.latch = None
            if self.phase == 'matching':
                if kind == 'matchmaking':
                    # Searching is already underway. Never resume a stale
                    # Ready-to-Match handoff after seeing this screen.
                    self.latch = 'matchmaking'
                elif self.latch == 'ready' and o.queue_action == 'match':
                    return self._act('match', o.target, now, 'matchmaking'), False
                return None, False
            if self.phase != 'entry':
                if kind == 'matchmaking':
                    raise ExpeditionBlocked('Unexpected matchmaking state')
                raise ExpeditionBlocked('Queue without a final Expedition result; run not counted')
            if self.dry_run or (not self.repeat and len(self.results) >= self.limit):
                return None, True
            self.phase = 'matching'
            self.expedition_context = True
            self.room_kind = None
            self.rounds_seen.clear()
            self.recovery.reset()
            if kind == 'matchmaking':
                self._renew(kind, now)
                return None, False
            self.record('party entry', button=o.queue_action, target=o.target)
            return self._act(o.queue_action, o.target, now, 'matchmaking'), False
        if kind in ('victory','defeat'):
            result = LevelScreen.VICTORY if kind=='victory' else LevelScreen.DEFEAT
            if self.pending:
                if self.pending != result:
                    raise ExpeditionBlocked('Conflicting final result')
                return None, False
            if self.phase not in ('matching','active'):
                raise ExpeditionBlocked('Final result outside an active run')
            self.recovery.reset()
            self.pending = result
            self.phase = 'reward' if kind=='victory' else 'return_queue'
            return self._act(kind, o.target, now, 'loading'), False
        if kind == 'rewards':
            if self.phase == 'return_queue' and self.pending == LevelScreen.VICTORY:
                return None, False  # stale reward frame after one claim
            if self.phase != 'reward' or self.pending != LevelScreen.VICTORY:
                raise ExpeditionBlocked('Unexpected rewards; defeat must never claim')
            self.phase = 'return_queue'
            return self._act('claim', o.target, now, 'loading'), False
        if kind == 'loading':
            # No generic recovery taps; loading animation is not progress.
            if self.wait_kind != 'loading':
                self.deadline = min(self.deadline, now + self.deadlines['loading'])
                self.wait_kind = 'loading'
            return None, False
        if self.phase in ('reward', 'return_queue'):
            raise ExpeditionBlocked(f'Unexpected {kind} after final result')
        if self.phase in ('entry', 'matching'):
            self.phase = 'active'
            self.latch = None
            self._renew(kind, now)
        if kind == 'countdown':
            # Counter changes/capture repetition never extend automatic-advance waits.
            # Preserve input latches: this still does not prove a local vote was accepted.
            if self.wait_kind != 'countdown':
                self.deadline = min(self.deadline, now + self.deadlines['countdown'])
                self.wait_kind = 'countdown'
            self.reread = None
            return None, False
        if kind in ('combat','campfire'):
            entered_room = self.room_kind != kind
            if entered_room:
                self.room_kind = kind
                self.rounds_seen.clear()
            if isinstance(self.latch, tuple) or fresh_round or (kind == 'campfire' and entered_room):
                # A recognized room transition clears the prior input latch.
                # A distinct round renews the clock only within its current fight.
                self.latch = None
                self._renew(kind, now)
            if fresh_round:
                self.rounds_seen.add(o.progress)
            recovery_was_active = self.recovery.active
            if kind == 'campfire':
                self.recovery.reset()
            else:
                self.recovery.observe(o.mounts, now)
            if recovery_was_active and not self.recovery.active:
                self.record('mount recovery reset', reason='Taking a Break' if kind == 'campfire'
                            else 'all four mount meters visible')
            self.reread = None
            return None, False
        if kind in ('treasure','elite','path'):
            dismounted_slots = self.recovery.finish_battle(now)
            if dismounted_slots:
                self.record('mount recovery armed', party_slots=[slot + 1 for slot in dismounted_slots],
                            reason='mount lost and still absent in final readable combat frames')
            # Round numbers restart in each battle. A recognized map or reward
            # separates fights. Loading, countdowns and unknown frames do not.
            self.room_kind = None
            self.rounds_seen.clear()
            identity = (kind, tuple(sorted(name for name,_ in o.offers)))
            if isinstance(self.latch, tuple):
                # A recognized path/offer boundary works in both directions.
                # Loading/countdowns or changed offer OCR alone never re-arm input.
                # Returning to the same choice kind still needs a real boundary.
                if (kind == 'path') != (self.latch[0] == 'path'):
                    self.record('choice boundary observed', previous=self.latch[0], current=kind,
                                confirmation='new choice state only; prior acquisition/vote unverified')
                    self.latch = None
                else:
                    action=self.pending_action
                    if (kind != 'path' and self.latch == identity and action
                            and action.get('kind') == kind and action.get('dispatched')
                            and not action.get('retry_count')
                            and action.get('offered')==o.offers
                            and action.get('unknown_offers')==o.unknown_offers
                            and now-action.get('dispatched_at',now)>=2):
                        # Retry only the identical still-visible offer, once.
                        # Any recognized departure clears pending_action above;
                        # no re-decision or deadline renewal is authorized here.
                        action['retry_count']=1
                        action['dispatched']=False
                        self.record(f'{kind} selection retry', action=action,
                                    reason='identical offer still visible after dispatched card-body tap',
                                    acknowledgement='not acquired/confirmed')
                        return action['target'],False
                    if identity not in self.suppressed:
                        self.record('duplicate suppressed', kind=kind, acknowledgement='unresolved; no repeat input')
                        self.suppressed.add(identity)
                    return None, False
            if kind == 'path':
                if o.path_reason.startswith('prompt_missing;'):
                    return None, False
                choice = choose_node(o.nodes, recovery=self.recovery.active)
                target = (choice.x,choice.y) if choice else None
                order = RECOVERY_NODE_ORDER if self.recovery.active else NODE_ORDER
                self.record('path decision', candidates=[vars(n) for n in o.nodes if n.reachable],
                            selected=vars(choice) if choice else None, perception=o.path_reason,
                            reason=' > '.join(order) + '; votes then left/top ties',
                            acknowledgement='unverified')
                selected = choice.kind if choice else None
                score = None
            else:
                offers = dict(o.offers)
                name = choose_skill(self.role, offers) if kind=='treasure' else choose_stat(offers)
                target = offers.get(name)
                selected = name
                score = RANKS[self.role].get(name) if kind=='treasure' else (len(STAT_ORDER)-STAT_ORDER.index(name) if name in STAT_ORDER else None)
                self.record('skill decision', kind=kind, role=self.role, known_offers=list(offers),
                            unknown_offers=list(o.unknown_offers), selected=name, score=score,
                            reason='provisional mixed-role table' if kind=='treasure' else 'ATK > Max HP > DEF',
                            status='intended selection only' if target else 'blocked; no known offer')
            if target is None:
                if kind == 'path':
                    self._reread(f'Path perception [{o.path_reason or "unspecified"}]; '
                                 'no verified purple room to vote for')
                else:
                    self._reread(f'{kind}: no known offer')
                return None, False
            self.pending_action = dict(kind=kind, selected=selected, score=score, target=target, dispatched=False)
            if kind != 'path':
                self.pending_action.update(offered=o.offers,unknown_offers=o.unknown_offers)
            return self._act(identity, target, now, kind), False
        raise ExpeditionBlocked(f'Unsupported Expedition state: {kind}')

    def _reread(self, reason):
        if self.reread is not None:
            raise ExpeditionBlocked(f'{reason} after one fresh reread; manual review required')
        self.reread = reason

    def _renew(self, kind, now):
        self.wait_kind = kind
        self.deadline = now + self.deadlines[kind]
        self.unknown_deadline = None

    def _act(self, identity, target, now, waiting=None):
        if self.latch == identity:
            return None
        if target is None:
            raise ExpeditionBlocked('Recognized state has no verified input target')
        self.latch = identity
        self.reread = None
        self._renew(waiting or str(identity), now)
        return target


def save_diagnostic(img, texts, observation, reason, directory=None, context=None):
    from roguebot import settings
    directory = settings.debug_dir() if directory is None else Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    stem = directory / ('expedition_' + datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
    if img is not None:
        cv2.imwrite(str(stem.with_suffix('.png')), img)
    stem.with_suffix('.json').write_text(json.dumps({
        'reason':str(reason), 'state':repr(observation), 'session':context, 'mount_validation':MOUNT_VALIDATION,
        'texts':[[t.text,t.x1,t.y1,t.x2,t.y2] for t in texts]}, indent=2), encoding='utf-8')
    return stem


def run(device, ocr, role, limit=1, repeat=False, dry_run=False, clock=time.monotonic, deadlines=None):
    session = Session(role, limit, repeat, dry_run, deadlines)
    log.warning('Expedition mount recovery %s; provisional skill/stat/node policy', MOUNT_VALIDATION)
    img, texts, observation = None, [], None
    captured_path_rejections = set()
    try:
        while True:
            img = device.screenshot()
            texts = ocr.read(img)
            observation = recognize(img, texts, expedition_context=session.expedition_context)
            log.debug('Expedition observation %s', observation)
            # Save failed reads during an open vote. Ordinary map frames before
            # the prompt and routine vote taps do not need screenshots.
            rejection_key = observation.path_reason.split(';', 1)[0].split(':', 1)[0].split('=', 1)[0]
            if (observation.kind == 'path' and rejection_key != 'prompt_missing'
                    and choose_node(observation.nodes) is None
                    and rejection_key not in captured_path_rejections and len(captured_path_rejections) < 8):
                prefix = 'First rejected path' if not captured_path_rejections else 'New rejected path'
                evidence = save_diagnostic(img, texts, observation,
                                           f'{prefix}: {observation.path_reason}',
                                           context={'recent_actions': session.history})
                session.record('path rejection evidence', reason=observation.path_reason, path=str(evidence))
                captured_path_rejections.add(rejection_key)
            target, done = session.step(observation, clock())
            if done:
                # Stop is checked even at the verified queue completion boundary.
                device.wait(.01)
                return session.results
            if target:
                if session.pending_action and session.pending_action['kind'] != 'path':
                    evidence=save_diagnostic(img,texts,observation,'Expedition choice dispatch',
                                             context={'pending_action':session.pending_action,
                                                      'recent_actions':session.history})
                    session.record(session.pending_action['kind']+' selection evidence',path=str(evidence))
                session.record('tap dispatch requested', target=target, action=session.pending_action)
                device.tap(*target, settle=0)
                if session.pending_action:
                    session.pending_action['dispatched'] = True
                    session.pending_action['dispatched_at'] = clock()
                session.record('tap dispatched', target=target, action=session.pending_action,
                               status='input sent; outcome unverified')
            device.wait(.5)
    except Exception as e:
        from roguebot.device import Stopped
        if isinstance(e, Stopped):
            raise
        path = save_diagnostic(img, texts, observation, e, context={
            'phase': session.phase, 'pending': str(session.pending), 'completed': len(session.results),
            'wait_kind': session.wait_kind, 'deadline': session.deadline, 'latch': session.latch,
            'room_kind': session.room_kind, 'rounds_seen': sorted(session.rounds_seen),
            'mount_recovery_active': session.recovery.active,
            'unknown_deadline': session.unknown_deadline,
            'expedition_context': session.expedition_context, 'recent_actions': session.history,
            'pending_action': session.pending_action})
        raise ExpeditionBlocked(f'{e} (private evidence: {path}); manual restart required') from e


def guard_normal(img, texts):
    """Do not let chapter/routine handlers recover or consume Expedition screens."""
    from roguebot.expedition_screens import belongs
    from roguebot.screens import parse_lobby
    # An event-column caption is not an active Expedition session.
    if parse_lobby(texts) is not None:
        return
    if belongs(texts):
        reason = 'Expedition screen encountered outside Expedition mode; manual restart required'
        path = save_diagnostic(img, texts, None, reason)
        raise ExpeditionBlocked(f'{reason} (private evidence: {path})')
