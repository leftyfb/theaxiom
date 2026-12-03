"""Generic private source rights evidence; never grants publication or trademark rights."""
from hashlib import sha256
import re
from urllib.parse import urlsplit

from . import source_catalog

FIELD = "license_permissions"
STATUS = {
    "unknown": "Unknown / not verified",
    "not_requested": "Not requested",
    "pending": "Requested / pending",
    "granted": "Granted / confirmed permitted",
    "conditional": "Conditional",
    "denied": "Denied",
    "not_applicable": "Not applicable (generic / project artwork)",
}
LABELS = {
    "content_license": "Content license / redistribution note",
    "content_policy_url": "Content license / policy URL",
    "content_attribution": "Content attribution / restrictions",
    "artwork_holder": "Artwork rights holder",
    "artwork_license": "Artwork copyright license",
    "artwork_license_url": "Artwork copyright license URL",
    "artwork_attribution": "Artwork attribution",
    "artwork_provenance": "Artwork provenance",
    "artwork_policy_url": "Artwork policy / license URL",
    "permission_status": "Logo / trademark permission",
    "artwork_restrictions": "Artwork conditions / non-endorsement",
    "outreach_issue": "Permission outreach issue number",
}
CONTENT_FIELDS = frozenset(key for key in LABELS if key.startswith("content_"))
ARTWORK_FIELDS = frozenset(LABELS) - CONTENT_FIELDS
MAX_TEXT = 512


def artwork_identity(record):
    return sha256(record["profile"].get("icon_png", "").encode("ascii")).hexdigest()


def validate(value):
    if (not isinstance(value, dict) or set(value) != {"artwork_sha256", "values"}
            or not isinstance(value["artwork_sha256"], str)
            or not re.fullmatch(r"[0-9a-f]{64}", value["artwork_sha256"])
            or not isinstance(value["values"], dict)
            or not set(value["values"]) <= set(LABELS)):
        raise ValueError("Invalid license / permissions record")
    for key, val in value["values"].items():
        if (not isinstance(val, str) or len(val) > MAX_TEXT
                or any(ord(ch) < 32 or 0xD800 <= ord(ch) <= 0xDFFF for ch in val)):
            raise ValueError("Invalid license / permissions field")
        if key == "permission_status" and val not in STATUS:
            raise ValueError("Invalid permission status")
        if key == "outreach_issue" and val and not re.fullmatch(r"[1-9][0-9]{0,9}", val):
            raise ValueError("Invalid outreach issue number")
        if key.endswith("_url") and val:
            try:
                url = urlsplit(val)
                if url.scheme not in {"http", "https"} or not url.hostname or url.username is not None or url.password is not None:
                    raise ValueError
                url.port
            except ValueError as exc:
                raise ValueError("Policy URL must be a safe HTTP(S) URL") from exc
    return value


def describe(record):
    identity = artwork_identity(record)
    defaults = source_catalog.rights_defaults(record)
    defaults["content_license"] = record["configuration"].get("license", "")
    defaults.setdefault("permission_status", "unknown")
    values = {key: defaults.get(key, "") for key in LABELS}
    saved = record["profile"].get(FIELD, {})
    overrides = saved.get("values", {})
    values.update({key: val for key, val in overrides.items()
                   if key in CONTENT_FIELDS or saved.get("artwork_sha256") == identity})
    return {"artwork_sha256": identity, "values": values,
            "publisher": record["profile"].get("publisher", ""),
            "content_provenance": record["configuration"].get("provenance", ""),
            "recorded_license": record["configuration"].get("license", ""),
            "artwork_changed": bool(saved and saved.get("artwork_sha256") != identity and ARTWORK_FIELDS & overrides.keys())}
