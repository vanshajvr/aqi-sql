"""The version in our scripts' and styles' URLs, used by build_dashboard.py and main.py."""
import hashlib


def asset_version(static):
    """One short hash of every script and style in static/. It goes in their
    URLs (?v=...), so a saved page never loads a newer version's files."""
    files = sorted(p for p in static.iterdir() if p.suffix in (".js", ".css"))
    return hashlib.sha256(b"".join(p.name.encode() + p.read_bytes() for p in files)).hexdigest()[:10]
