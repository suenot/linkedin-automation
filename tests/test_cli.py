import json

from linkedin_automation.network import NETWORK, main


def test_the_command_is_linkedins(capsys, tmp_path):
    assert main(["--state-dir", str(tmp_path / "state"), "accounts"]) == 0
    assert json.loads(capsys.readouterr().out) == {"platform": "linkedin", "schema": 1, "status": "ok", "error": None, "accounts": []}
    assert main(["--version"]) == 0
    assert json.loads(capsys.readouterr().out)["version"] == NETWORK.version != "0"
    # The Chrome profile is a name inside Chrome's own folder, never a path.
    assert main(["--state-dir", str(tmp_path / "state"), "login", "--account", "main", "--chrome-profile", "../x"]) == 2
    assert json.loads(capsys.readouterr().out)["error"]["code"] == "INVALID_ARGUMENTS"


def test_settings_keep_their_names(monkeypatch, tmp_path):
    monkeypatch.setenv("LINKEDIN_AUTOMATION_STATE_DIR", str(tmp_path))
    monkeypatch.setenv("LINKEDIN_AUTOMATION_DAILY_SENDS", "7")
    assert (NETWORK.state_root(), NETWORK.daily_budget(), NETWORK.setting("TOKEN")) == (tmp_path, 7, "LINKEDIN_AUTOMATION_TOKEN")
