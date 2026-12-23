"""Shared skill offer handling for Dojo, Guild Raid and Boss Rush."""

from dataclasses import dataclass
from typing import Literal

from roguebot import config, labels as L
from roguebot.build import Build, BuildState, offer_is_unfavorable, shop_order
from roguebot.mode_screens import SkillChoice
from roguebot.screens import parse_skill_cards, rarity_name, skill_reroll
from roguebot.skills import Catalog, Skill
from roguebot.vision import Text, normalize

Point = tuple[int, int]


@dataclass(frozen=True)
class SkillOffer:
    choice: SkillChoice
    skills: list[Skill]
    shown_names: list[str]
    reroll: Text | None

    def refreshed_from(self, previous: "SkillOffer") -> bool:
        """Same pick, with a changed readable name or rarity in at least one card slot."""
        def slots(offer):
            return sorted(zip(offer.choice.cards, offer.shown_names, offer.skills),
                          key=lambda card: card[0][1])

        return self.choice.chosen == previous.choice.chosen and any(
            skill.rarity != old_skill.rarity or (name and old_name and normalize(name) != normalize(old_name))
            for (_, name, skill), (_, old_name, old_skill) in zip(slots(self), slots(previous))
        )


@dataclass(frozen=True)
class SkillAction:
    kind: Literal["pick", "reroll", "learn"]
    target: Text | Point
    skill: Skill | None = None


class ModeSkillPicker:
    def __init__(self, build: Build, catalog: Catalog | None):
        self.build = build
        self.catalog = catalog
        self.state = BuildState()
        self._learned: tuple[str, ...] | None = None
        self._rerolled: tuple[str, ...] | None = None

    def read(self, texts: list[Text], choice: SkillChoice, *,
             reroll_from: list[Text] | None = None) -> SkillOffer:
        below = config.SKILL_CARD_TAP_BELOW_RARITY
        named = {c.tag.center[1] + below: c for c in parse_skill_cards(texts)}
        rarities = {t.center[1] + below: r for t in texts if (r := rarity_name(t))}
        skills = []
        shown_names = []
        for _, y in choice.cards:
            card = named.get(y)
            shown_names.append(card.name if card else "")
            if card:
                if self.catalog is None:
                    self.catalog = Catalog()
                skills.append(self.catalog.lookup(card.name, card.description, card.rarity, L.active_language()))
            else:
                skills.append(Skill("?", None, rarities.get(y, ""), None, "", ""))
        return SkillOffer(choice, skills, shown_names, skill_reroll(texts if reroll_from is None else reroll_from))

    def acknowledge(self, skill: Skill) -> None:
        if skill.name != "?":
            self.state.take(skill)

    def action(self, offer: SkillOffer) -> SkillAction | None:
        """Use the observed progress to plan one reroll, card tap or Learn tap."""
        choice = offer.choice
        direct = choice.learn is None
        skills = offer.skills
        names = tuple(skill.name for skill in skills)
        can_reroll = self._rerolled is None if direct else choice.chosen == 0 and names != self._rerolled
        if (offer.reroll is not None and can_reroll
                and offer_is_unfavorable(skills, self.build, self.state, choice.needed - choice.chosen)):
            self._rerolled = names
            return SkillAction("reroll", offer.reroll)

        order = shop_order(skills, self.build, self.state, can_reroll=False)
        if direct:
            readable = [index for index in order if skills[index].name != "?"]
            order = readable or [index for index in order if skills[index].rarity]
        elif choice.chosen >= choice.needed:
            if names != self._learned:
                for index in order[:choice.needed]:
                    self.acknowledge(skills[index])
            self._learned = names
            self._rerolled = None
            return SkillAction("learn", choice.learn)

        slot = 0 if direct else choice.chosen
        if slot >= len(order):
            return None
        index = order[slot]
        return SkillAction("pick", choice.cards[index], skills[index])
