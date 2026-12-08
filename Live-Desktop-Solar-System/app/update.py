"""Finds out whether a newer release is on GitHub, and updates a git copy.

The repository holds several projects; this app's releases are the ones tagged
live-desktop-vX.Y."""
import json
import os
import subprocess
import urllib.request

REPO = "Furkann5454/Desktop-Projects"
TAG_PREFIX = "live-desktop-v"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
with open(os.path.join(ROOT, "VERSION")) as f:
    VERSION = f.read().strip()


def latest():
    """(version, release page) of this app's newest release; raises if there is
    none or GitHub cannot be reached."""
    request = urllib.request.Request(
        f"https://api.github.com/repos/{REPO}/releases",
        headers={"User-Agent": "LiveDesktop",
                 "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(request, timeout=15) as r:
        releases = json.load(r)
    ours = [r for r in releases if not r["draft"] and not r["prerelease"]
            and r["tag_name"].startswith(TAG_PREFIX)]
    return ours[0]["tag_name"][len(TAG_PREFIX):], ours[0]["html_url"]


def newer(version, than):
    """Is version (e.g. "0.2") later than the other one?"""
    try:
        return ([int(x) for x in version.split(".")]
                > [int(x) for x in than.split(".")])
    except ValueError:
        return False


def is_git_copy():
    """Was the app installed with git clone? (ROOT is a folder inside the clone.)"""
    return subprocess.run(["git", "-C", ROOT, "rev-parse", "--git-dir"],
                          capture_output=True, stdin=subprocess.DEVNULL
                          ).returncode == 0


def pull():
    """Brings the git copy up to date; returns the error text, or None."""
    out = subprocess.run(["git", "-C", ROOT, "pull", "--ff-only"],
                         capture_output=True, text=True,
                         stdin=subprocess.DEVNULL)
    if out.returncode:
        return out.stderr.strip() or "git pull failed"
    return None
