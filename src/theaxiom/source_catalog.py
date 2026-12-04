"""Read the packaged starter source catalog."""
from copy import deepcopy
from importlib.resources import files
import json
import re
from urllib.parse import urlsplit

_CATALOG = json.loads(files(__package__).joinpath("config.json").read_text(encoding="utf-8"))
SEED_CATALOG_VERSION = _CATALOG["version"]


def builtin_sources():
    """Return a detached copy of the starter catalog."""
    return deepcopy(_CATALOG["sources"])


def seed_catalog_manifest():
    return deepcopy(_CATALOG)


def planned_sources():
    return deepcopy([entry for entry in _CATALOG["sources"] if entry["kind"] == "planned"])


# Legacy fixture consumers use these aliases.
_BY_ID = {entry["source_id"]: entry for entry in builtin_sources()}
WIKIPEDIA_SOURCE = _BY_ID["wikipedia-en"]
READY_GOV_SOURCE = _BY_ID["fema-ready"]
CONFIGURED_PDFS = {sid: entry["setup"] for sid, entry in _BY_ID.items()
                   if entry.get("setup", {}).get("format") == "pdf"}


def source_defaults():
    return deepcopy(_BY_ID)


def default_group_artwork(kind, group_id):
    """Return packaged artwork for a starter group or its kind."""
    artwork = _CATALOG["group_artwork"].get(kind, {})
    return artwork.get(group_id) or artwork.get("fallback", "")


def source_artwork_notices(cards, *, visible=None):
    """Return credits by actual artwork; optionally select by notice visibility."""
    icons = {card.get("icon_png") for card in cards if card.get("tile_kind") != "group"}
    always_visible = set(_CATALOG.get("artwork_visible_notices", ()))
    return [notice for sid, notice in _CATALOG["artwork_notices"].items()
            if _BY_ID[sid]["icon_png"] in icons
            and (visible is None or (sid in always_visible) == visible)]


def compact_artwork_notices(cards):
    """Short required public notices for actual displayed marks; full credits stay in Notices."""
    icons = {card.get("icon_png") for card in cards if card.get("tile_kind") != "group"}
    return [notice for sid, notice in _CATALOG.get("artwork_compact_notices", {}).items()
            if _BY_ID[sid]["icon_png"] in icons]


def _artwork_identity(config):
    """Match configured publisher endpoints, not display titles or generated IDs.

    This is artwork selection only, not evidence of acquisition or publication.
    Never fetch the endpoint or infer trust in an archive from this match.
    """
    from . import kiwix_opds, versioned_archive_catalog

    kind = config.get("format")
    url = config.get("source_url")
    if not isinstance(url, str) or not url or not kind:
        return None
    try:
        parsed = urlsplit(url)
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username
                or parsed.password or parsed.port not in (None, 443)
                or parsed.query or parsed.fragment):
            return None
        if kind == "zim" and parsed.hostname in kiwix_opds.DOWNLOAD_HOSTS:
            match = re.fullmatch(r"(/zim/[a-zA-Z0-9._/-]+/)([a-zA-Z0-9._-]+)_20[0-9]{2}-(?:0[1-9]|1[0-2])\.zim", parsed.path)
            if match and ".." not in parsed.path:
                return ("kiwix", *match.groups())
        if kind == "zim":
            archive = versioned_archive_catalog.internet_archive_identity(url)
            if archive:
                return ("archive", archive["endpoint"], archive["family"])
        if kind == "pmtiles" and versioned_archive_catalog.protomaps_identity(url):
            return ("protomaps",)
        return ("url", kind, parsed.hostname, parsed.path)
    except ValueError:
        return None


def artwork_default(record, defaults=None):
    """Find an unambiguous bundled artwork source for a persistent record."""
    defaults = _BY_ID if defaults is None else defaults
    sid = record["source_id"]
    if sid in defaults:
        return defaults[sid]
    config = record["configuration"]
    identity = _artwork_identity(config)
    matches = []
    for entry in defaults.values():
        setup = entry.get("setup", {})
        kind = setup.get("format", entry["kind"])
        if kind != config.get("format") or not entry.get("icon_png"):
            continue
        # Explicit, owner-confirmed historical IDs are catalog data, not
        # special cases in the lifecycle or rendering code.
        alias = sid in entry.get("artwork_aliases", ())
        candidate = _artwork_identity({
            "format": kind,
            "source_url": setup.get("source_url", entry.get("source_url")),
        })
        if alias or (identity is not None and candidate == identity):
            matches.append(entry)
    return matches[0] if len(matches) == 1 else None


def rights_defaults(record):
    """Packaged evidence follows the displayed bytes, not a source's title or ID."""
    icon = record["profile"].get("icon_png", "")
    candidate = artwork_default(record)
    matching = next((entry for entry in _BY_ID.values()
                     if icon and entry.get("icon_png") == icon
                     and entry["source_id"] in _CATALOG.get("artwork_rights", {})), None)
    artwork = deepcopy(_CATALOG.get("artwork_rights", {}).get(matching["source_id"], {})) if matching else {}
    if not icon:
        artwork = {"artwork_holder": "The Axiom", "artwork_license": "Apache-2.0 (project fallback symbol)",
                   "artwork_license_url": "https://www.apache.org/licenses/LICENSE-2.0",
                   "permission_status": "not_applicable",
                   "artwork_restrictions": "Generic fallback, not a publisher mark."}
    sid = candidate["source_id"] if candidate else None
    setup = candidate.get("setup", {}) if candidate else {}
    source_url = setup.get("source_url", candidate.get("source_url", "")) if candidate else ""
    expected = {"format": setup.get("format", candidate["kind"]), "source_url": source_url} if candidate else {}
    if candidate and _artwork_identity(expected) is not None and _artwork_identity(record["configuration"]) == _artwork_identity(expected):
        artwork["content_policy_url"] = _CATALOG.get("content_policy_links", {}).get(sid, "")
    return artwork
