"""What a run produced, and how the UI words it in each language."""

from dataclasses import dataclass, field

from roguebot.i18n import tr
from roguebot.screens import LevelScreen

RESULT_KEY = {LevelScreen.VICTORY: "victory", LevelScreen.DEFEAT: "defeat",
              LevelScreen.UNKNOWN: "unknown_result"}


@dataclass
class Report:
    results: list[LevelScreen] = field(default_factory=list)
    repeat: bool = False
    dry_run: bool = False
    parts: list[tuple[str, str]] = field(default_factory=list)  # full routine: (part, status), see routine.PARTS

    expedition: bool = False
    boss_rush_status: str | None = None
    boss_rush_stage: int | None = None


def render(report: Report, lang: str) -> str:
    if report.boss_rush_status:
        return tr(lang, "boss_rush_" + report.boss_rush_status,
                  stage=report.boss_rush_stage or tr(lang, "boss_rush_unreadable_stage"))
    if report.dry_run:
        return tr(lang, "expedition_dry_run" if report.expedition else "dry_run")
    if report.expedition:
        wins = report.results.count(LevelScreen.VICTORY)
        return tr(lang, "expedition_finished", runs=len(report.results), wins=wins,
                  losses=len(report.results)-wins)
    if not report.repeat:
        return tr(lang, "level_finished", result=tr(lang, RESULT_KEY[report.results[0]]))
    wins = report.results.count(LevelScreen.VICTORY)
    levels = tr(lang, "out_of_energy", runs=len(report.results), wins=wins,
                losses=report.results.count(LevelScreen.DEFEAT))
    if unknown := report.results.count(LevelScreen.UNKNOWN):
        levels += "\n" + tr(lang, "unknown_results", count=unknown)
    if not report.parts:
        return levels
    parts = ", ".join(f"{tr(lang, 'part_' + part)}: {tr(lang, 'status_' + status)}" for part, status in report.parts)
    return parts + "\n" + levels
