import json

import pytest

from factory.sandbox import workspace
from factory.sandbox.workspace import (
    apply,
    describe,
    offline_change,
    parse_change,
    safe_path,
    title_of,
)


class TestSafePath:
    @pytest.mark.parametrize(
        "path", ["src/app.py", "README.md", "docs/.gitkeep", "a/b/c.txt", ".gitignore", "git/x"]
    )
    def test_ordinary_relative_paths_are_allowed(self, path):
        assert safe_path(path)

    @pytest.mark.parametrize(
        "path",
        ["/etc/passwd", "../outside.txt", "src/../../outside.txt", "", ".", "src/.."],
    )
    def test_paths_that_could_leave_the_repository_are_refused(self, path):
        assert not safe_path(path)

    @pytest.mark.parametrize(
        "path",
        [
            ".git/config",
            ".git",
            ".gitea/workflows/ci.yaml",
            ".github/workflows/ci.yaml",
            ".ai-factory/config.json",
            ".ai-factory",
        ],
    )
    def test_the_git_directory_and_the_checks_that_judge_the_agent_are_protected(self, path):
        assert not safe_path(path)

    @pytest.mark.parametrize(
        "path",
        ["./.git/hooks/pre-commit", "./.gitea/workflows/ci.yaml", ".//.github/x", "./.ai-factory"],
    )
    def test_protection_cannot_be_sidestepped_with_a_dot_segment(self, path):
        assert not safe_path(path)


class TestParseChange:
    def test_reads_summary_and_files(self):
        reply = json.dumps(
            {"summary": "Added export", "files": [{"path": "src/export.py", "content": "x = 1\n"}]}
        )

        assert parse_change(f"Here you go:\n```json\n{reply}\n```") == {
            "summary": "Added export",
            "files": [{"path": "src/export.py", "content": "x = 1\n"}],
        }

    def test_summary_is_optional(self):
        change = parse_change('{"files": [{"path": "a.txt", "content": ""}]}')

        assert change["summary"] == ""

    @pytest.mark.parametrize(
        "text",
        [
            "I could not do it",
            "{not json}",
            '{"summary": "nothing"}',
            '{"files": []}',
            '{"files": "a.txt"}',
            '{"files": ["a.txt"]}',
            '{"files": [{"path": "a.txt"}]}',
            '{"files": [{"path": 1, "content": "x"}]}',
            '{"files": [{"path": "a.txt", "content": null}]}',
        ],
    )
    def test_unusable_replies_give_nothing(self, text):
        assert parse_change(text) is None

    @pytest.mark.parametrize("path", ["../x", "/abs", ".gitea/workflows/ci.yaml", ".git/config"])
    def test_one_unsafe_path_rejects_the_whole_change(self, path):
        files = [{"path": "ok.txt", "content": "fine"}, {"path": path, "content": "evil"}]

        assert parse_change(json.dumps({"summary": "s", "files": files})) is None


class TestDescribe:
    def test_lists_text_files_sorted_and_skips_git_and_binaries(self, tmp_path):
        (tmp_path / "src").mkdir()
        (tmp_path / "src" / "app.py").write_text("print('hi')\n")
        (tmp_path / "README.md").write_text("# Shop\n")
        (tmp_path / "Makefile").write_text("test:\n")
        (tmp_path / "logo.png").write_bytes(b"\x89PNG")
        (tmp_path / ".git").mkdir()
        (tmp_path / ".git" / "config").write_text("[core]\n")

        assert describe(tmp_path) == (
            "--- Makefile ---\ntest:\n\n\n--- README.md ---\n# Shop\n\n\n"
            "--- src/app.py ---\nprint('hi')\n\n"
        )

    def test_skips_files_that_are_not_text_despite_their_suffix(self, tmp_path):
        (tmp_path / "data.txt").write_bytes(b"\xff\xfe\x00broken")
        (tmp_path / "ok.txt").write_text("fine")

        assert describe(tmp_path) == "--- ok.txt ---\nfine\n"

    def test_long_files_are_truncated(self, tmp_path, monkeypatch):
        monkeypatch.setattr(workspace, "MAX_FILE_CHARS", 5)
        (tmp_path / "big.txt").write_text("0123456789")

        assert describe(tmp_path) == "--- big.txt ---\n01234\n"

    def test_files_beyond_the_context_budget_are_named_but_omitted(self, tmp_path, monkeypatch):
        monkeypatch.setattr(workspace, "MAX_CONTEXT_CHARS", 45)
        (tmp_path / "a.txt").write_text("a" * 10)
        (tmp_path / "b.txt").write_text("b" * 30)
        (tmp_path / "c.txt").write_text("c")

        assert describe(tmp_path) == (
            "--- a.txt ---\naaaaaaaaaa\n\n"
            "--- b.txt --- (omitted, context budget reached)\n\n"
            "--- c.txt ---\nc\n"
        )

    def test_an_empty_repository_has_no_description(self, tmp_path):
        assert describe(tmp_path) == ""


def test_apply_writes_files_and_creates_directories(tmp_path):
    (tmp_path / "old.txt").write_text("old")

    written = apply(
        tmp_path,
        [
            {"path": "src/new/module.py", "content": "x = 1\n"},
            {"path": "old.txt", "content": "new"},
        ],
    )

    assert written == ["src/new/module.py", "old.txt"]
    assert (tmp_path / "src/new/module.py").read_text() == "x = 1\n"
    assert (tmp_path / "old.txt").read_text() == "new"


class TestOfflineChange:
    def test_appends_to_the_changelog_by_default(self, tmp_path):
        (tmp_path / "CHANGELOG.md").write_text("# Changelog\n- Earlier (uc-0)\n\n")

        change = offline_change(tmp_path, {}, "uc-1", "Add export")

        assert change["files"] == [
            {
                "path": "CHANGELOG.md",
                "content": "# Changelog\n- Earlier (uc-0)\n- Add export (uc-1)\n",
            }
        ]
        assert "Offline mode" in change["summary"]
        assert "`CHANGELOG.md`" in change["summary"]
        assert parse_change(json.dumps(change)) == change

    def test_starts_a_changelog_when_there_is_none(self, tmp_path):
        change = offline_change(tmp_path, {}, "uc-1", "Add export")

        assert change["files"][0]["content"] == "# Changelog\n- Add export (uc-1)\n"

    def test_records_the_request_in_the_configured_list(self, tmp_path):
        (tmp_path / "data").mkdir()
        (tmp_path / "data" / "items.json").write_text('[{"id": "uc-0", "title": "Earlier"}]')

        change = offline_change(tmp_path, {"offlineList": "data/items.json"}, "uc-1", "Add export")

        (file,) = change["files"]
        assert file["path"] == "data/items.json"
        assert json.loads(file["content"]) == [
            {"id": "uc-0", "title": "Earlier"},
            {"id": "uc-1", "title": "Add export"},
        ]
        assert file["content"].endswith("\n")

    def test_a_request_is_listed_only_once(self, tmp_path):
        (tmp_path / "items.json").write_text('[{"id": "uc-1", "title": "Add export"}]')

        change = offline_change(tmp_path, {"offlineList": "items.json"}, "uc-1", "Add export")

        assert json.loads(change["files"][0]["content"]) == [{"id": "uc-1", "title": "Add export"}]

    @pytest.mark.parametrize(
        "config",
        [{"offlineList": "missing.json"}, {"offlineList": "../items.json"}, {"offlineList": 7}],
    )
    def test_falls_back_to_the_changelog_when_the_list_is_unusable(self, tmp_path, config):
        change = offline_change(tmp_path, config, "uc-1", "Add export")

        assert change["files"][0]["path"] == "CHANGELOG.md"


class TestTitleOf:
    def test_is_the_first_heading_without_the_spec_prefix(self):
        assert (
            title_of("intro\n# Spec: CSV export of orders\n\n## Problem") == "CSV export of orders"
        )
        assert title_of("# Plain heading\n") == "Plain heading"

    def test_falls_back_to_the_first_non_blank_line(self):
        assert title_of("\n\n  Export orders  \nmore") == "Export orders"

    def test_is_capped_and_never_empty(self):
        assert len(title_of("# " + "x" * 300)) == 120
        assert len(title_of("y" * 300)) == 120
        assert title_of("") == "change"
        assert title_of(" \n ") == "change"
