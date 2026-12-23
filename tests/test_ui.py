"""The tkinter window: info, translations, form behaviour (skipped if Tk is unavailable)."""

import pytest

tk = pytest.importorskip("tkinter")

from roguebot.i18n import TEXTS  # noqa: E402
from roguebot.report import Report  # noqa: E402
from roguebot.screens import LevelScreen  # noqa: E402
from roguebot.ui import App  # noqa: E402


@pytest.fixture(scope="module")
def _window(tmp_path_factory):
    # One window for all tests: creating several Tk roots in one process fails randomly on Windows.
    try:
        a = App(run=lambda request: Report([LevelScreen.VICTORY]), settings_path=tmp_path_factory.mktemp("ui") / "settings.json")
    except tk.TclError as e:  # no display available
        pytest.skip(f"Tk cannot open a window: {e}")
    yield a
    a.root.destroy()


@pytest.fixture
def app(_window):
    _window.set_language("en")
    _window.source.set("latest")
    _window._toggle_level()
    _window.level.set("1")
    _window._paused = False
    _window.pause = None
    _window._set_pause_label()
    _window.pause_button.configure(state="disabled")
    return _window


def test_info_section_lists_requirements(app):
    shown = app.info.cget("text")
    assert shown == TEXTS["en"]["info"]
    for needed in ("MuMu Player 12 with Rogue Legend installed", "Spanish or English", "never spends gems",
                   "skips it and moves on", "options are saved"):
        assert needed in shown


def test_language_switch_translates_every_widget(app):
    app.set_language("es")
    assert app.info.cget("text") == TEXTS["es"]["info"]
    assert app.start.cget("text") == "▶  Iniciar"
    assert app.root.title() == TEXTS["es"]["title"]
    for widget, key in app._texts:
        assert widget.cget("text") == TEXTS["es"][key]


def test_status_follows_language(app):
    app._finish(("report", {"report": Report([LevelScreen.VICTORY])}, "green"))
    assert app.status.cget("text") == "Level finished: Victory"
    app.set_language("es")
    assert app.status.cget("text") == "Nivel terminado: Victoria"


def test_level_entry_enabled_only_for_star_challenge(app):
    assert str(app.level_entry.cget("state")) == "disabled"
    app.source.set("stars")
    app._toggle_level()
    assert str(app.level_entry.cget("state")) == "normal"


def test_invalid_level_shows_error_status(app):
    app.source.set("stars")
    app.level.set("abc")
    assert str(app.start.cget("state")) == "disabled"  # Start stays off until the level is a number
    app._start()
    assert app.status.cget("text") == TEXTS["en"]["bad_level"]
    app.level.set("4")
    assert str(app.start.cget("state")) == "normal"


def test_only_keep_running_and_full_routine_options(app):
    assert not hasattr(app, "repeat") and app.loop.get() is False and app.full.get() is False


class InlineThread:
    """Runs the worker right away on the test thread (Tk calls from other threads need a mainloop)."""
    def __init__(self, target, args=(), daemon=None):
        self.target, self.args = target, args

    def start(self):
        self.target(*self.args)


def test_full_routine_checkbox_builds_a_full_request(app, monkeypatch):
    monkeypatch.setattr("roguebot.ui.threading.Thread", InlineThread)
    assert app.full.get() is False
    requests = []
    monkeypatch.setattr(app, "run", lambda request: requests.append(request) or Report([LevelScreen.VICTORY]))
    app.full.set(True)
    try:
        app._start()
        app.root.update()
    finally:
        app.full.set(False)
    assert requests[0].full and requests[0].repeat and not requests[0].loop


def test_routine_choices_save_restore_and_reach_start(app, tmp_path, monkeypatch):
    from roguebot import settings
    monkeypatch.setattr(app, "settings_path", tmp_path / "settings.json")
    monkeypatch.setattr("roguebot.ui.threading.Thread", InlineThread)
    requests = []
    monkeypatch.setattr(app, "run", lambda request: requests.append(request) or Report([LevelScreen.VICTORY]))
    previous = app.options()
    try:
        app._restore_options({"full": True})
        assert all(var.get() for var in app.routine_steps.values())
        for part, var in app.routine_steps.items():
            var.set(part in ("tower", "dive"))
        app._save_options()
        saved = settings.load(app.settings_path)
        assert saved["routine_parts"] == ["tower", "dive"]
        app._restore_options({"routine_parts": []})
        assert not any(var.get() for var in app.routine_steps.values())
        app._restore_options(saved)
        app._start()
        app.root.update()
        assert requests[0].full and requests[0].routine_parts == ("tower", "dive")
    finally:
        app._restore_options(previous)


def test_pause_holds_the_run_and_resume_continues_it(app, monkeypatch):
    monkeypatch.setattr("roguebot.ui.threading.Thread", InlineThread)
    paused = []

    def run(request):
        assert str(app.pause_button.cget("state")) == "normal"
        assert paused == [False]  # Start clears a pause left from another run
        app.pause_button.invoke()
        assert app._paused and paused == [False, True]
        assert app.status.cget("text") == TEXTS["en"]["paused"]
        assert app.pause_button.cget("text") == "▶  Resume"
        app.set_language("es")
        assert app.pause_button.cget("text") == "▶  Reanudar"
        app.set_language("en")
        app.pause_button.invoke()
        assert paused == [False, True, False]
        assert app.pause_button.cget("text") == "❚❚  Pause"
        assert app.status.cget("text") == TEXTS["en"]["running"]
        return Report([LevelScreen.VICTORY])

    app.pause = lambda flag: paused.append(flag)
    monkeypatch.setattr(app, "run", run)
    app._start()
    app.root.update()
    assert not app._paused
    assert str(app.pause_button.cget("state")) == "disabled"
    assert app.pause_button.cget("text") == "❚❚  Pause"


def test_stop_button(app, monkeypatch):
    from roguebot.device import Stopped
    monkeypatch.setattr("roguebot.ui.threading.Thread", InlineThread)
    assert str(app.stop_button.cget("state")) == "disabled"  # idle
    seen = {}

    def run(request):  # the user presses Stop mid-run; the device then raises Stopped
        seen["stop_enabled"] = str(app.stop_button.cget("state"))
        app.stop_button.invoke()
        seen["status"] = app.status.cget("text")
        raise Stopped("Stopped by the user")
    stops = []
    monkeypatch.setattr(app, "run", run)
    monkeypatch.setattr(app, "stop", lambda: stops.append(1))
    app._start()
    app.root.update()
    assert seen == {"stop_enabled": "normal", "status": TEXTS["en"]["stopping"]}
    assert stops == [1]
    assert app.status.cget("text") == TEXTS["en"]["stopped"]
    assert str(app.start.cget("state")) == "normal"
    assert str(app.stop_button.cget("state")) == "disabled"


def test_build_section(app):
    from roguebot.build import Build
    assert app.build() == Build()  # defaults: physical, default order, no support
    app.order_list.selection_clear(0, "end")
    app.order_list.selection_set(2)  # fire
    app._move(-1)
    app._move(-1)
    app.nature.set("magic")
    app.support.set(True)
    app.support_every.set("2")
    try:
        assert app.build() == Build("magic", ("fire", "ice", "lightning", "shuriken", "venom", "bleed"), 2)
        assert app.order_list.get(0) == "1. Fire"
        app.set_language("es")
        assert app.order_list.get(0) == "1. Fuego"  # the list follows the UI language
    finally:
        app.damage_order = list(Build().order)
        app._refresh_order()
        app.nature.set("physical")
        app.support.set(False)


def test_loop_checkbox_builds_a_loop_request(app, monkeypatch):
    monkeypatch.setattr("roguebot.ui.threading.Thread", InlineThread)
    assert app.loop.get() is False
    requests = []
    monkeypatch.setattr(app, "run", lambda request: requests.append(request) or Report([LevelScreen.VICTORY]))
    app.loop.set(True)
    try:
        app._start()
        app.root.update()
    finally:
        app.loop.set(False)
    assert requests[0].loop and not requests[0].full and requests[0].repeat


def test_last_beaten_source_builds_a_last_beaten_request(app, monkeypatch):
    monkeypatch.setattr("roguebot.ui.threading.Thread", InlineThread)
    requests = []
    monkeypatch.setattr(app, "run", lambda request: requests.append(request) or Report([LevelScreen.VICTORY]))
    app.source.set("beaten")
    app._toggle_level()
    try:
        assert str(app.level_entry.cget("state")) == "disabled"  # no number needed
        app._start()
        app.root.update()
    finally:
        app.source.set("latest")
        app._toggle_level()
    assert requests[0].last_beaten and requests[0].level is None


def test_mumu_folder_field_marks_valid_folders(app, tmp_path):
    good = tmp_path / "MuMuPlayer"
    (good / "nx_main").mkdir(parents=True)
    for exe in ("MuMuManager.exe", "adb.exe"):
        (good / "nx_main" / exe).write_bytes(b"")
    old = app.mumu_folder.get()
    try:
        app.mumu_folder.set(str(good))
        assert app.mumu_status.cget("text").startswith("✓")
        app.mumu_folder.set(str(tmp_path / "nothing"))
        assert app.mumu_status.cget("text").startswith("✗")
    finally:
        app.mumu_folder.set(old)


def test_start_passes_and_saves_the_mumu_folder(app, monkeypatch, tmp_path):
    from roguebot import settings
    monkeypatch.setattr("roguebot.ui.threading.Thread", InlineThread)
    monkeypatch.setattr(app, "settings_path", tmp_path / "settings.json")
    good = tmp_path / "MuMu"
    (good / "shell").mkdir(parents=True)  # older MuMu 12 layout
    for exe in ("MuMuManager.exe", "adb.exe"):
        (good / "shell" / exe).write_bytes(b"")
    requests = []
    monkeypatch.setattr(app, "run", lambda request: requests.append(request) or Report([LevelScreen.VICTORY]))
    old = app.mumu_folder.get()
    try:
        app.mumu_folder.set(str(good))
        app._start()
        app.root.update()
    finally:
        app.mumu_folder.set(old)
    assert requests[0].mumu_folder == str(good)
    assert settings.load(tmp_path / "settings.json")["mumu_folder"] == str(good)


def test_emulator_errors_are_shown_translated(app, monkeypatch):
    from roguebot.emulator import EmulatorError
    monkeypatch.setattr("roguebot.ui.threading.Thread", InlineThread)

    def fail(request):
        raise EmulatorError("err_mumu_boot", seconds=240)
    monkeypatch.setattr(app, "run", fail)
    app._start()
    app.root.update()
    assert app.status.cget("text").endswith(TEXTS["en"]["err_mumu_boot"].format(seconds=240))


def test_missing_stars_source_builds_a_pending_request(app, monkeypatch):
    monkeypatch.setattr("roguebot.ui.threading.Thread", InlineThread)
    requests = []
    monkeypatch.setattr(app, "run", lambda request: requests.append(request) or Report([LevelScreen.VICTORY]))
    app.source.set("pending")
    app._toggle_level()
    try:
        app._start()
        app.root.update()
    finally:
        app.source.set("latest")
        app._toggle_level()
    assert requests[0].pending_stars and requests[0].last_beaten and requests[0].level is None


def test_window_has_the_game_icon(app):
    from roguebot.ui import ICON
    assert ICON.exists()
    assert (app.icon.width(), app.icon.height()) == (192, 192)
    assert app.header_icon.width() == 64


def test_header_shows_version(app):
    from roguebot import __version__
    assert app.header_title.cget("text") == f"Rogue Legend bot v{__version__}"


def test_changelog_is_hidden_until_toggled(app):
    from roguebot import __version__
    assert not app.changelog.winfo_ismapped() and not app.changelog_shown
    assert app.changelog_toggle.cget("text") == "▸ Changelog"
    app._toggle_changelog()
    assert app.changelog_shown and app.changelog.grid_info()
    assert f"## {__version__}" in app.changelog.get("1.0", "end")
    app.set_language("es")
    assert app.changelog_toggle.cget("text") == "▾ Novedades"
    app._toggle_changelog()
    assert not app.changelog_shown and not app.changelog.grid_info()


def test_elite_cost_skip_and_preset_are_saved(app, tmp_path, monkeypatch):
    from roguebot import settings
    from roguebot.build import PRESETS
    monkeypatch.setattr(app, "settings_path", tmp_path / "settings.json")
    try:
        app.elite_cost.set("10")
        app.skip_fights.set(True)
        app.preset_label.set("Fire")
        app._on_preset()
        app._save_options()
        saved = settings.load(tmp_path / "settings.json")
        assert saved["elite_cost"] == 10 and saved["skip_fights"] is True and saved["preset"] == "fire"
        app.elite_cost.set("5")
        app.skip_fights.set(False)
        app.preset.set("custom")
        app._restore_options(saved)
        assert app.elite_cost.get() == "10" and app.skip_fights.get() is True
        assert app.preset.get() == "fire" and app.build() == PRESETS["fire"]
    finally:
        app.elite_cost.set("5")
        app.skip_fights.set(False)
        app.preset.set("custom")
        app.nature.set("physical")
        app.support.set(False)


def test_watch_ads_option_explains_it_needs_ad_skip(app):
    assert app.ads.get() is False  # off by default
    assert "(only if the account has bought the skip ads option)" in TEXTS["en"]["ads"]
    assert "(solo si" in TEXTS["es"]["ads"]


def test_every_option_is_saved_and_restored(app, tmp_path, monkeypatch):
    from roguebot import settings
    monkeypatch.setattr(app, "settings_path", tmp_path / "settings.json")
    chosen = {"mode": "elite", "source": "stars", "level": "7", "full": True, "loop": True,
              "ads": True, "nature": "magic", "support": True, "support_every": "4"}
    defaults = {k: getattr(app, k).get() for k in chosen}
    order = list(reversed(app.damage_order))
    try:
        for key, value in chosen.items():
            getattr(app, key).set(value)
        app.damage_order = list(order)
        app._save_options()
        saved = settings.load(tmp_path / "settings.json")
        assert {k: saved[k] for k in chosen} == chosen and saved["damage_order"] == order and saved["lang"] == "en"
        for key, value in defaults.items():  # a fresh window, then last session's choices
            getattr(app, key).set(value)
        app.damage_order = sorted(order)
        app._restore_options(saved)
        assert {k: getattr(app, k).get() for k in chosen} == chosen and app.damage_order == order
        assert str(app.level_entry.cget("state")) == "normal"  # "stars" enables the level box
    finally:
        for key, value in defaults.items():
            getattr(app, key).set(value)
        app.damage_order = sorted(order, key=list(reversed(order)).index)
        app._toggle_level()


def test_invalid_saved_options_keep_the_defaults(app):
    before = app.options()
    app._restore_options({"mode": "hard", "source": 3, "level": "-1", "full": "yes", "damage_order": ["fire"]})
    assert app.options() == before


def test_tabs_status_bar_and_colored_log(app):
    labels = [app.notebook.tab(tab, "text") for tab in app.notebook.tabs()]
    assert labels == ["Run", "Routines", "Build", "Settings"]
    assert app.help_button.cget("text") == "?"
    assert str(app.start.cget("state")) == "normal"
    assert str(app.pause_button.cget("state")) == "disabled"
    app._append("20:14:29 W2 haunting: choice ignore")
    app._append("20:22:14 Level finished: victory (run 1)")
    app._append("20:30:01 Error: boom")
    assert "w2" in app.log_view.tag_names("1.0")
    assert "win" in app.log_view.tag_names("2.0")
    assert "error" in app.log_view.tag_names("3.0")
    assert app.levels_value.cget("text") == "1" and app.wins_value.cget("text") == "1"
    assert app.task_value.cget("text").startswith("Error:")
    app._copy_log()
    assert app.task_value.cget("text") == "Log copied"


def test_log_view_keeps_only_the_last_lines(app, monkeypatch):
    monkeypatch.setattr("roguebot.ui.LOG_VIEW_LINES", 5)
    for i in range(20):
        app._append(f"line {i}")
    lines = app.log_view.get("1.0", "end-1c").splitlines()
    assert len(lines) <= 5 and lines[-1] == "line 19"


def test_expedition_explicit_role_limits_and_persistence(app, tmp_path, monkeypatch):
    from roguebot import settings
    keys = ('mode','preferred_role','expedition_limit','expedition_repeat')
    before = {k:getattr(app,k).get() for k in keys}
    monkeypatch.setattr(app,'settings_path',tmp_path/'expedition-settings.json')
    try:
        app.mode.set('expedition')
        app.preferred_role.set('')
        app.expedition_limit.set('1')
        assert not app._form_ok()
        app.preferred_role.set('Support')
        assert app._form_ok()
        app.expedition_limit.set('0')
        assert not app._form_ok()
        app.expedition_limit.set('3')
        app.expedition_repeat.set(True)
        app._save_options()
        saved=settings.load(app.settings_path)
        assert saved['preferred_role']=='Support' and saved['expedition_limit']=='3'
        app.preferred_role.set('')
        app.expedition_limit.set('1')
        app.expedition_repeat.set(False)
        app._restore_options(saved)
        assert app.preferred_role.get()=='Support'
        assert app.expedition_limit.get()=='3' and app.expedition_repeat.get()
        app._restore_options({'preferred_role':'invalid','expedition_limit':'0'})
        assert app.preferred_role.get()=='Support' and app.expedition_limit.get()=='3'
    finally:
        for k,v in before.items():getattr(app,k).set(v)
