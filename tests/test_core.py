import pytest

from nand import activity, paths, prompt_cache
from nand.media import _parse
from nand.uia_tools import ToolError


def test_privacy_and_rating_commands():
    assert activity.parse_command("privacy report") == ("privacy", ())
    assert activity.parse_command("rate good") == ("rate", (True, ""))
    assert activity.parse_command("rate bad: too slow") == ("rate", (False, "too slow"))
    assert activity.parse_command("rate the movie") is None
    assert activity.parse_command("open notepad") is None


def test_notes_parse_into_frequencies_and_beats():
    events = _parse("A4/1 R/0.5 C4+E4+G4/2")
    assert events[0][0] == [pytest.approx(440.0)]
    assert events[0][1] == 1.0
    assert events[1] == ([], 0.5)
    assert len(events[2][0]) == 3 and events[2][1] == 2.0


def test_bad_notes_are_rejected():
    with pytest.raises(ToolError):
        _parse("H9/1")


def test_conversation_is_trimmed_from_the_oldest_end():
    messages = [{"role": "user", "content": "x" * 4000} for _ in range(10)]
    kept, dropped = prompt_cache.trim_history(messages, limit_tokens=3000)
    assert dropped > 0
    assert kept == messages[dropped:]


def test_prefix_check():
    a = [{"role": "user", "content": "one"}]
    assert prompt_cache.is_prefix(a, a + [{"role": "assistant", "content": "two"}])
    assert not prompt_cache.is_prefix(a + [{"role": "user", "content": "x"}], a)


def test_old_project_files_are_copied_not_moved(tmp_path, monkeypatch):
    project, data = tmp_path / "project", tmp_path / "data"
    project.mkdir()
    (project / "routines.json").write_text('{"x": ["y"]}', encoding="utf-8")
    monkeypatch.setattr(paths, "PROJECT_DIR", str(project))
    monkeypatch.setattr(paths, "DATA_DIR", str(data))
    path = paths.data_file("routines.json")
    assert path == str(data / "routines.json")
    assert (data / "routines.json").read_text(encoding="utf-8") == '{"x": ["y"]}'
    assert (project / "routines.json").exists()


def test_usage_summary_has_numbers_but_no_command_text():
    entries = [
        {"type": "command", "id": "1", "when": "2026-12-08T10:00:00", "command": "message alex secret plans", "seconds": 2.0,
         "model_calls": 1, "input_tokens": 1000, "cached_tokens": 900, "bytes_sent": 0, "bytes_by_kind": {}, "destinations": ["127.0.0.1"]},
        {"type": "command", "id": "2", "when": "2026-12-09T10:00:00", "command": "switch to dark mode", "seconds": 4.0,
         "model_calls": 2, "input_tokens": 1000, "cached_tokens": 1000, "bytes_sent": 2048, "bytes_by_kind": {"commands": 2048},
         "destinations": ["api.openai.com"]},
        {"type": "rating", "ref": "2", "when": "2026-12-09T10:01:00", "good": True, "note": ""},
    ]
    text = activity.usage_summary(entries)
    assert "secret plans" not in text
    assert "| Rated good | 1/1 rated (100%) |" in text
    assert "| Prompt tokens served from cache | 95% |" in text
    assert "| messaging | 1 | - |" in text and "| system settings | 1 | 1/1 |" in text
    assert "api.openai.com" in text
    assert activity.usage_summary([]).startswith("No activity")
