"""The guided Google setup. No test opens a browser or reaches Google."""
import json
import os
import stat

import pytest

from whenfree.core.errors import Problem
from whenfree.tools import signin
from whenfree.tools.connect import oauth, setup, store

CLIENT = {"installed": {"client_id": "123.apps.googleusercontent.com", "client_secret": "GOCSPX-secret",
                        "redirect_uris": ["http://localhost"]}}


def _write(path, data):
    path.write_text(json.dumps(data))
    return path


def test_parse_client_accepts_the_installed_object(tmp_path):
    client = setup.parse_client(_write(tmp_path / "c.json", CLIENT))
    assert client["client_id"].endswith("googleusercontent.com")


@pytest.mark.parametrize("data, words", [
    ({"web": {"client_id": "a", "client_secret": "b"}}, "Desktop app"),
    ({"installed": {"client_id": "a"}}, "client_secret"),
    (["not", "a", "client"], "not an OAuth client"),
])
def test_parse_client_refuses_the_wrong_file_without_quoting_it(tmp_path, data, words):
    with pytest.raises(Problem) as e:
        setup.parse_client(_write(tmp_path / "c.json", data))
    assert words in str(e.value)
    assert "GOCSPX" not in str(e.value)


def test_import_saves_mode_600_and_moves_the_download(tmp_path):
    config = str(tmp_path / "cfg" / "config.toml")
    source = _write(tmp_path / "client_secret_1.json", CLIENT)
    saved = setup.import_client("google", source, config, move=True)
    assert not source.exists()
    assert stat.S_IMODE(os.stat(saved).st_mode) == 0o600
    assert store.read("google-client.json", config)["installed"]["client_id"] == CLIENT["installed"]["client_id"]


def test_find_download_skips_old_and_broken_files(tmp_path):
    old = _write(tmp_path / "client_secret_old.json", CLIENT)
    os.utime(old, (1000, 1000))
    _write(tmp_path / "client_secret_bad.json", {"web": {}})
    assert setup.find_download(tmp_path, since=2000) is None
    new = _write(tmp_path / "client_secret_new.json", CLIENT)
    assert setup.find_download(tmp_path, since=2000) == new


def test_the_guide_opens_each_step_and_picks_up_the_download(tmp_path):
    config = str(tmp_path / "cfg" / "config.toml")
    downloads = tmp_path / "Downloads"
    downloads.mkdir()
    opened, said = [], []
    now = [10_000.0]

    def sleep(seconds):                      # the browser "downloads" the file while we wait
        now[0] += seconds
        _write(downloads / "client_secret_x.json", CLIENT)

    saved = setup.guide_google(config, downloads=downloads, open_url=opened.append, ask=lambda _: "",
                               say=said.append, clock=lambda: now[0], sleep=sleep)
    assert opened == [url for _, url in setup.GOOGLE_STEPS]
    assert saved == store.path("google-client.json", config)
    assert not (downloads / "client_secret_x.json").exists()
    assert "GOCSPX" not in "\n".join(said)


def test_the_guide_gives_up_with_the_manual_command(tmp_path):
    now = [0.0]

    def sleep(seconds):
        now[0] += seconds

    with pytest.raises(Problem) as e:
        setup.guide_google(str(tmp_path / "config.toml"), downloads=tmp_path, wait_seconds=3,
                           open_url=lambda _: None, ask=lambda _: "", say=lambda _: None,
                           clock=lambda: now[0], sleep=sleep)
    assert "--client-file" in str(e.value)


def test_sign_in_with_a_client_file_skips_the_guide(tmp_path, monkeypatch):
    config = str(tmp_path / "config.toml")
    source = _write(tmp_path / "dl.json", CLIENT)
    monkeypatch.setattr(setup, "guide_google", lambda *a, **k: pytest.fail("the guide should not run"))
    monkeypatch.setattr(oauth, "login", lambda account, path, **kw: f"connected {account}")
    assert signin.sign_in("google", ("s",), config, client_file=str(source), interactive=True) == "connected google"
    assert source.exists()                   # a file the user named is copied, not moved


def test_without_a_terminal_the_error_names_both_ways(tmp_path):
    with pytest.raises(Problem) as e:
        signin.sign_in("google", ("s",), str(tmp_path / "config.toml"), interactive=False)
    assert "walks you through" in str(e.value) and "--client-file" in str(e.value)


def test_a_token_service_refuses_a_client_file(tmp_path):
    with pytest.raises(Problem):
        signin.sign_in("slack", (), str(tmp_path / "config.toml"), client_file=str(tmp_path / "x.json"))
