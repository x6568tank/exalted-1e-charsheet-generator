"""Character edits shared by the Qt and NiceGUI editors."""

from __future__ import annotations

from dataclasses import dataclass

from ..engine import advancement, validate
from ..engine.merits import MeritEffects
from ..models.character import Character, VirtueFlaw
from ..models.rules import AttributeName, ChargenBudgets, RuleSet, VirtueName
from .view.origins import _origin_options

# Essence can change the ceilings of every Attribute and Ability.
BODY_REBUILD_TARGETS = frozenset({"essence"})


def attribute_cap(effects: MeritEffects, attribute: AttributeName, budget: ChargenBudgets,
                  ceiling: int) -> int:
    # A Merit can raise or lower the ceiling. The origin can still restrict it.
    cap = effects.attribute_caps.get(attribute.value, ceiling)
    origin_cap = budget.attribute_caps.get(attribute.value)
    return min(cap, origin_cap) if origin_cap else cap


def _check_powers(ruleset: RuleSet, char: Character) -> str:
    legal = validate.legal_elemental_powers(ruleset, char)
    removed = len(char.elemental_powers) - len(legal)
    if not removed:
        return ""
    char.elemental_powers = legal
    return (f"Cleared {removed} Elemental Power{'s' if removed != 1 else ''} — they belong "
            "to the Elemental heritage (PG p.68).")


def set_origin(ruleset: RuleSet, char: Character, value: str) -> str:
    char.origin = value
    char.upbringing = ""
    char.camp, char.calling, char.granted_charms = validate.default_camp_and_calling(ruleset, char)
    return _check_powers(ruleset, char)


def set_caste(ruleset: RuleSet, char: Character, value: str) -> str:
    char.caste = value
    origins = _origin_options(ruleset, char)
    if char.origin not in origins:
        return set_origin(ruleset, char, next(iter(origins), ""))
    return _check_powers(ruleset, char)


def set_exalt_type(ruleset: RuleSet, char: Character, value: str) -> str:
    char.exalt_type = value
    castes = [c.id for c in ruleset.castes.values() if c.exalt_type == value]
    if char.caste not in castes:
        char.caste = castes[0] if castes else ""
    origin = next(iter(_origin_options(ruleset, char)), "")
    warning = set_origin(ruleset, char, origin)
    budget = ruleset.budgets_for(value, char.origin, char.upbringing)
    if char.essence_rating < budget.essence_start or (
        budget.essence_start_cap and char.essence_rating > budget.essence_start_cap
    ):
        char.essence_rating = budget.essence_start
    return warning


def set_flawed_virtue(char: Character, virtue: VirtueName) -> None:
    description = char.virtue_flaw.description if char.virtue_flaw else ""
    char.virtue_flaw = VirtueFlaw(virtue=virtue, description=description)


def set_flaw_description(char: Character, text: str) -> None:
    if char.virtue_flaw is None:
        char.virtue_flaw = VirtueFlaw(virtue=VirtueName.COMPASSION, description=text)
    else:
        char.virtue_flaw.description = text


def apply_sample_flaw(ruleset: RuleSet, char: Character, flaw_id: str) -> bool:
    flaw = ruleset.virtue_flaw_catalog.get(flaw_id or "")
    if flaw is None:
        return False
    set_flaw_description(char, flaw.description)
    return True


@dataclass(frozen=True)
class TraitDecrease:
    """One dot click. Preview on a copy and revalidate the live character on confirmation."""

    character: Character
    target: str
    current: int
    wanted: int
    detail: str = ""

    @property
    def dots(self) -> int:
        return self.current - self.wanted

    @property
    def depth(self) -> int:
        return advancement.refundable_depth(self.character, self.target, self.detail)

    @property
    def can_refund(self) -> bool:
        return 0 < self.dots <= self.depth

    @property
    def refund_xp(self) -> int:
        if not self.can_refund:
            return 0
        return sum(entry.cost for entry in self.character.xp_log[-self.dots:])

    def can_reduce(self) -> bool:
        try:
            self._reduce(self.character.model_copy(deep=True), "probe")
        except advancement.AdvancementError:
            return False
        return True

    def refund(self, ruleset: RuleSet) -> None:
        advancement.refund_to(ruleset, self.character, self.target, self.wanted, self.detail)

    def _reduce(self, character: Character, reason: str) -> None:
        advancement.lower_to(character, self.target, self.wanted, reason, self.detail)

    def reduce(self, reason: str) -> None:
        self._reduce(self.character, reason.strip())
