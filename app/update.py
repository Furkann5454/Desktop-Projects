"""Finds out whether a newer release is on GitHub, and updates a git copy."""
import json
import os
import subprocess
import urllib.request

REPO = "Furkann5454/Desktop-Projects"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
with open(os.path.join(ROOT, "VERSION")) as f:
    VERSION = f.read().strip()


def latest():
    """(version, release page) of the latest release; raises if unreachable."""
    request = urllib.request.Request(
        f"https://api.github.com/repos/{REPO}/releases/latest",
        headers={"User-Agent": "LiveDesktop",
                 "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(request, timeout=15) as r:
        data = json.load(r)
    return data["tag_name"].lstrip("v"), data["html_url"]


def newer(version, than):
    """Is version (e.g. "0.2") later than the other one?"""
    try:
        return ([int(x) for x in version.split(".")]
                > [int(x) for x in than.split(".")])
    except ValueError:
        return False


def is_git_copy():
    return os.path.isdir(os.path.join(ROOT, ".git"))


def pull():
    """Brings the git copy up to date; returns the error text, or None."""
    out = subprocess.run(["git", "-C", ROOT, "pull", "--ff-only"],
                         capture_output=True, text=True,
                         stdin=subprocess.DEVNULL)
    if out.returncode:
        return out.stderr.strip() or "git pull failed"
    return None
