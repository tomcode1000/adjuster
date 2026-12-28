import os

from adjuster import load_config


def test_config_file_sets_only_adjuster_settings_and_env_wins(tmp_path, monkeypatch):
    f = tmp_path / "config.env"
    f.write_text("ADJUSTER_INBOX=inbox@example.test\n# ADJUSTER_X=1\nPATH=/evil\nADJUSTER_OWNERS=me@example.test\n")
    monkeypatch.delenv("ADJUSTER_INBOX", raising=False)
    monkeypatch.setenv("ADJUSTER_OWNERS", "already@example.test")
    path_before = os.environ.get("PATH")
    load_config(f)
    assert os.environ["ADJUSTER_INBOX"] == "inbox@example.test"
    assert os.environ["ADJUSTER_OWNERS"] == "already@example.test"
    assert os.environ.get("PATH") == path_before and "ADJUSTER_X" not in os.environ


def test_missing_config_file_is_fine(tmp_path):
    load_config(tmp_path / "nope.env")
