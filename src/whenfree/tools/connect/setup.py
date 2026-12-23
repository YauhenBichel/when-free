"""One-time Google setup: open each console page, find the client file the browser downloaded, keep it here.

Google lets an app read Gmail only through an OAuth client that someone registered. when-free ships none,
so each user makes their own, once. This module turns that into a guided walk: it opens the right page for
each step, waits for the downloaded `client_secret_*.json`, checks it and moves it next to the settings file
(mode 600). The secret is never printed.
"""
from __future__ import annotations

import json
import pathlib
import time
import webbrowser
from collections.abc import Callable

from ...core.errors import Problem
from . import store

CONSOLE = "https://console.cloud.google.com"
GOOGLE_STEPS: tuple[tuple[str, str], ...] = (
    ("Create a project. Any name works, for example when-free.", f"{CONSOLE}/projectcreate"),
    ("Turn on the Gmail API and the Drive API for that project.",
     f"{CONSOLE}/flows/enableapi?apiid=gmail.googleapis.com,drive.googleapis.com"),
    ("Set up the consent screen: Get started, app name when-free, your e-mail, audience External.",
     f"{CONSOLE}/auth/branding"),
    (("Under Audience, click Publish app. In Testing mode Google ends the sign-in after 7 days. "
      "Google will call the app unverified: that is expected for a client only you use."),
     f"{CONSOLE}/auth/audience"),
    ("Create the client: Application type Desktop app, Create, then Download JSON.",
     f"{CONSOLE}/auth/clients/create"),
)
PATTERN = "client_secret*.json"


def parse_client(file: pathlib.Path) -> dict:
    """The client object from a downloaded file. Raises a Problem that never quotes the file."""
    try:
        data = json.loads(file.read_text())
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        raise Problem(f"{file} is not a readable OAuth client file") from None
    if not isinstance(data, dict):
        raise Problem(f"{file} is not an OAuth client file")
    if "web" in data and "installed" not in data:
        raise Problem(f"{file} is a Web application client. Create a Desktop app client instead.")
    client = data.get("installed") or data
    if not isinstance(client, dict) or not client.get("client_id") or not client.get("client_secret"):
        raise Problem(f'{file} has no "client_id" and "client_secret". Download the Desktop app client JSON.')
    return client


def import_client(account: str, source: str | pathlib.Path, config_path: str | None, *, move: bool = False) -> pathlib.Path:
    """Check a client file and save it as `<account>-client.json`. With move, the original is deleted."""
    file = pathlib.Path(source).expanduser()
    client = parse_client(file)
    saved = store.write(f"{account}-client.json", config_path, {"installed": client})
    if move:
        try:
            file.unlink()
        except OSError:
            pass
    return saved


def find_download(folder: pathlib.Path, since: float) -> pathlib.Path | None:
    """The newest valid client file in folder changed at or after since."""
    try:
        found = [f for f in folder.glob(PATTERN) if f.is_file() and f.stat().st_mtime >= since]
    except OSError:
        return None
    for file in sorted(found, key=lambda f: f.stat().st_mtime, reverse=True):
        try:
            parse_client(file)
        except Problem:
            continue
        return file
    return None


def guide_google(
    config_path: str | None,
    *,
    downloads: pathlib.Path | None = None,
    wait_seconds: int = 600,
    poll_seconds: float = 1.0,
    open_url: Callable[[str], object] = webbrowser.open,
    ask: Callable[[str], str] = input,
    say: Callable[[str], None] = print,
    clock: Callable[[], float] = time.time,
    sleep: Callable[[float], None] = time.sleep,
) -> pathlib.Path:
    """Walk through the console steps, then wait for the downloaded client file and import it."""
    folder = downloads or pathlib.Path.home() / "Downloads"
    target = store.path("google-client.json", config_path)
    say("when-free needs its own Google sign-in client, once. This takes about 5 minutes; "
        "each step opens in your browser.")
    since = clock() - 5
    last = len(GOOGLE_STEPS)
    for number, (text, url) in enumerate(GOOGLE_STEPS, start=1):
        say(f"\nStep {number} of {last}: {text}\n  {url}")
        open_url(url)
        if number < last:
            ask("Press Enter when this step is done. ")
    say(f"\nWaiting for the downloaded {PATTERN} in {folder} ...")
    deadline = clock() + wait_seconds
    while clock() < deadline:
        file = find_download(folder, since)
        if file is not None:
            saved = import_client("google", file, config_path, move=True)
            say(f"Found {file.name}. Saved as {saved} (only you can read it) and removed it from {folder}.")
            return saved
        sleep(poll_seconds)
    raise Problem(
        f"no client file arrived in {folder}. If it was saved elsewhere, run: "
        f"whenfree connect google --client-file PATH. It will be kept as {target}."
    )
