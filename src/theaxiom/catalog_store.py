"""Versioned persistent source catalog; candidate URLs are data, never fetched."""
from __future__ import annotations

import base64
import binascii
import fcntl
import json
from hashlib import sha256
import os
import re
import tempfile
import threading
from collections.abc import Set
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from . import source_catalog, source_activity, starter_groups, source_rights
from .starter_groups import DEFAULT_CATEGORIES
from .starter_groups import DEFAULT_TAGS as DEFAULT_TAGS
from .starter_groups import DEFAULT_COLLECTIONS as DEFAULT_COLLECTIONS

SCHEMA_VERSION = 2
PROFILE_FIELDS = {"title", "description", "publisher", "edition", "language", "author", "icon_png"}
CANDIDATE_FIELDS = {"source_url", "expected_size_bytes", "sha256", "publisher_sha1", "publisher_md5", "provenance", "license"}
KOLIBRI_FIELDS = {"kolibri_channel_id"}
ITEM_CATALOG_FIELDS = {"catalog_provider"}
DATA_FIELDS = {"data_record_path", "data_columns", "data_title_field", "data_range_labels", "data_index"}
MAP_FIELDS = {"map_overlay", "map_overlay_layer", "map_input_layer", "map_etag", "map_region"}
ARTIFACT_CONFIG_FIELDS = CANDIDATE_FIELDS | DATA_FIELDS | MAP_FIELDS | KOLIBRI_FIELDS | ITEM_CATALOG_FIELDS | {"format"}
DISCOVERY_FIELDS = {"update_method", "update_endpoint", "update_periodic"}
UPDATE_POLICY_FIELDS = {"update_policy", "update_window_start", "update_window_end"}
CONFIG_FIELDS = ARTIFACT_CONFIG_FIELDS | DISCOVERY_FIELDS | UPDATE_POLICY_FIELDS | {"search_enabled"}
V1_FIELDS = PROFILE_FIELDS | CANDIDATE_FIELDS
EDITABLE = PROFILE_FIELDS | CONFIG_FIELDS
HEADER_FIELDS = {"schema_version", "revision", "updated_at"}
ID_RE = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\Z")
MAX_ICON_FIELD = 12 * 1024
MAX_ICON_DIMENSION = 96
MAX_CATALOG_BYTES = 4 * 1024 * 1024
MAX_ENTRIES = 100
MAX_FIELD = 512
GROUP_KINDS = frozenset({'categories', 'collections', 'tags'})
LIBRARY_GROUP_MODES = ("none", "categories", "collections", "tags")
HOMEPAGE_MODES = ("sources", "categories", "collections", "tags")
HOMEPAGE_SORTS = ("alphabetical", "date-added", "custom")
MAX_GROUPS = 100
MAX_GROUP_NAME = 100
LOCK = threading.RLock()
# Single bounded read-only item-catalog cache, protected by LOCK.
_ITEM_READ_CACHE = None


class CatalogError(ValueError):
    pass


class RevisionConflict(CatalogError):
    pass


class CatalogStore:
    def __init__(self, path: str | Path, *, seed_defaults=True, max_entries=MAX_ENTRIES, max_bytes=MAX_CATALOG_BYTES):
        self.seed_defaults = seed_defaults
        self.max_entries = max_entries
        self.max_bytes = max_bytes
        self.path = Path(path)
        self.lock_path = self.path.with_suffix(self.path.suffix + ".lock")

    def _file_lock(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.lock_path, os.O_CREAT | os.O_RDWR, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
        except BaseException:
            os.close(fd)
            raise
        return fd

    def _read(self, *, initialize=False, reuse_validated=False) -> dict[str, Any]:
        global _ITEM_READ_CACHE
        # Both locks are held. A mutation persists seeding or conversion only
        # if the revision check and the requested change also succeed.
        existing_v2 = False
        try:
            with self.path.open("rb") as stream:
                raw = stream.read(self.max_bytes + 1)
        except FileNotFoundError:
            if self.path.is_symlink():
                raise CatalogError("catalog cannot be read safely")
            sources = [self._seed_record(entry) for entry in source_catalog.builtin_sources()] if self.seed_defaults else []
            state = {"schema_version": SCHEMA_VERSION, "revision": 0, "updated_at": None,
                     "sources": sources,
                     "groups": self._default_groups(record["source_id"] for record in sources) if self.seed_defaults else [],
                     "starter_groups_initialized": True,
                     "seed_version": source_catalog.SEED_CATALOG_VERSION}
        except OSError as exc:
            raise CatalogError("catalog cannot be read safely") from exc
        else:
            if len(raw) > self.max_bytes:
                raise CatalogError("catalog exceeds size limit")
            cache_key = (self.path, self.max_entries, raw)
            if (reuse_validated and not self.seed_defaults and _ITEM_READ_CACHE is not None
                    and _ITEM_READ_CACHE[0] == cache_key):
                return deepcopy(_ITEM_READ_CACHE[1])
            try:
                state = json.loads(raw, object_pairs_hook=self._unique_object)
            except CatalogError:
                raise
            except (ValueError, RecursionError) as exc:
                raise CatalogError("catalog cannot be read safely") from exc
            self._validate_header(state)
            if state["schema_version"] == SCHEMA_VERSION:
                self._validate_collection(state)
                if not any("seeded" in record for record in state["sources"] if isinstance(record, dict)):
                    self._validate_v2(state)
                    existing_v2 = state.get("starter_groups_initialized") is True
                else:
                    state = self._convert_draft_v2(state)
            elif state["schema_version"] == 1:
                entries = {entry["source_id"]: entry for entry in source_catalog.builtin_sources()}
                self._validate_v1(state, entries)
                state = self._convert_v1(state, entries)
            else:
                raise CatalogError("invalid catalog schema")

        if not self.seed_defaults:
            # Item records use the same validated source format but no starter
            # sources, organization, or versioned source seeding.
            if initialize and not existing_v2:
                self._atomic_write(self._validated_payload(state))
            if reuse_validated and existing_v2:
                # Only fully validated current-schema bytes from this read.
                # Never cache a mutation, migration, or caller-owned dictionary.
                _ITEM_READ_CACHE = (cache_key, deepcopy(state))
            return state
        if not state.get("starter_groups_initialized"):
            self._merge_starter_groups(state)
            state["starter_groups_initialized"] = True
        changed = self._add_versioned_seeds(state)
        changed = self._configure_planned_sources(state) or changed
        defaults = source_catalog.source_defaults()
        from . import update_discovery_config
        for record in state["sources"]:
            normalized = update_discovery_config.migrate_periodic(record["configuration"])
            if normalized != record["configuration"]:
                record["configuration"] = normalized
                changed = True
            artwork = source_catalog.artwork_default(record, defaults)
            if artwork is not None and "icon_png" in artwork and "icon_png" not in record["profile"]:
                record["profile"]["icon_png"] = artwork["icon_png"]
                changed = True
            if record["source_id"] in defaults:
                changed = self._initialize_discovery(record) or changed
        if not changed and existing_v2:
            return state
        if changed and existing_v2:
            state["revision"] += 1
            state["updated_at"] = datetime.now(timezone.utc).isoformat()
        payload = self._validated_payload(state)
        if initialize:
            self._atomic_write(payload)
        return state

    def _add_versioned_seeds(self, state):
        previous = state.get("seed_version", 3)
        version = source_catalog.SEED_CATALOG_VERSION
        if previous >= version:
            return False
        records = {record["source_id"]: record for record in state["sources"]}
        ids = set(records)
        changed = False
        defaults = {entry["source_id"]: entry for entry in source_catalog.builtin_sources()}
        for record in records.values():
            entry = source_catalog.artwork_default(record, defaults)
            if entry is None:
                continue
            # Apply a versioned policy default only to the exact shipped
            # source and endpoint using the former default. Preserve custom
            # endpoints, other policies, installed pins and deleted records.
            policy_change = entry.get("update_policy_change", {})
            setup = entry.get("setup", {})
            config = record["configuration"]
            if (previous < policy_change.get("introduced_in", 0) <= version
                    and record["source_id"] == entry["source_id"]
                    and config.get("format") == setup.get("format")
                    and config.get("source_url") == setup.get("source_url")
                    and config.get("update_method") == setup.get("update_method")
                    and config.get("update_endpoint") == setup.get("update_endpoint")
                    and config.get("update_policy") == policy_change.get("previous")):
                config["update_policy"] = setup["update_policy"]
                changed = True
            # Update only explicitly eligible shipped hashes, once per release.
            # Matching artwork does not change the persistent source identity.
            icon_update = entry.get("icon_update", {})
            if previous < icon_update.get("introduced_in", 0) <= version:
                old_icon = record["profile"].get("icon_png", "")
                shipped_hashes = {icon_update.get("previous_sha256"), *icon_update.get("additional_previous_sha256s", ())}
                if sha256(old_icon.encode("ascii")).hexdigest() in shipped_hashes:
                    record["profile"]["icon_png"] = entry["icon_png"]
                    changed = True
        for entry in defaults.values():
            introduced = entry.get("introduced_in", 0)
            prerequisite = entry.get("add_when_source_present")
            if (previous < introduced <= version and entry["source_id"] not in ids
                    and (prerequisite in ids or (prerequisite is None and ids and "seed_version" in state))
                    and len(state["sources"]) < MAX_ENTRIES):
                state["sources"].append(self._seed_record(entry))
                state.setdefault("added_at", {})["source:" + entry["source_id"]] = datetime.now(timezone.utc).isoformat()
                if entry.get("assign_default_groups"):
                    memberships = {(group["kind"], group["group_id"])
                                   for group in self._default_groups([entry["source_id"]])
                                   if group["source_ids"]}
                    for group in state.get("groups", []):
                        if (group["kind"], group["group_id"]) in memberships:
                            group["source_ids"].append(entry["source_id"])
                changed = True
        state["seed_version"] = version
        return changed or "seed_version" in state and previous >= 4

    def _configure_planned_sources(self, state):
        defaults = {entry["source_id"]: entry for entry in source_catalog.planned_sources() if "setup" in entry}
        changed = False
        for record in state["sources"]:
            sid = record["source_id"]
            entry = defaults.get(sid)
            config = record["configuration"]
            if (entry is None or config["format"] not in {"unspecified", entry["setup"]["format"]}
                    or any(config.get(key) for key in ("source_url", "expected_size_bytes", "sha256"))):
                continue
            default = self._seed_record(entry)
            fields = {
                key: value for key, value in entry["setup"].items()
                if key == "format"
                or (key in PROFILE_FIELDS and (
                    key not in record["profile"] or record["profile"][key] == default["profile"].get(key)
                ))
                or (key not in PROFILE_FIELDS and not config.get(key))
            }
            self._apply_fields(record, fields)
            self._initialize_discovery(record)
            changed = True
        return changed

    @staticmethod
    def _initialize_discovery(record):
        from . import update_discovery_config

        config = record["configuration"]
        if not config.get("source_url") or DISCOVERY_FIELDS & config.keys():
            return False
        discovery = update_discovery_config.settings(config)
        if discovery["method"] != "manual":
            config.update(update_method=discovery["method"], update_endpoint=discovery["endpoint"],
                          update_policy=config.get("update_policy") or update_discovery_config.policy(config)[0])
            return True
        return False

    @staticmethod
    def _default_groups(source_ids=()):
        return starter_groups.default_groups(source_ids)

    @classmethod
    def _merge_starter_groups(cls, state, *, populate=False):
        groups = state.setdefault("groups", [])
        keys = {(g["kind"], g["group_id"]) for g in groups}
        names = {(g["kind"], g["name"].casefold()) for g in groups}
        known = (record["source_id"] for record in state["sources"]) if populate else ()
        for default in cls._default_groups(known):
            if len(groups) >= MAX_GROUPS:
                break
            if ((default["kind"], default["group_id"]) not in keys
                    and (default["kind"], default["name"].casefold()) not in names):
                groups.append(default)

    @staticmethod
    def _unique_object(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise CatalogError("duplicate catalog key")
            result[key] = value
        return result

    @staticmethod
    def _validate_header(state):
        if (not isinstance(state, dict) or type(state.get("schema_version")) is not int
                or type(state.get("revision")) is not int or state["revision"] < 0):
            raise CatalogError("invalid catalog schema")
        timestamp = state.get("updated_at")
        if timestamp is not None:
            try:
                if not isinstance(timestamp, str) or datetime.fromisoformat(timestamp).utcoffset() is None:
                    raise ValueError
                timestamp.encode("utf-8")
            except ValueError as exc:
                raise CatalogError("invalid catalog timestamp") from exc

    def _validate_v1(self, state, entries):
        legacy_fields = {"custom", "overrides", "tombstones"}
        if not legacy_fields <= state.keys() or state.keys() - (HEADER_FIELDS | legacy_fields):
            raise CatalogError("invalid catalog schema")
        custom, overrides, tombstones = state["custom"], state["overrides"], state["tombstones"]
        if not isinstance(custom, dict) or not isinstance(overrides, dict) or not isinstance(tombstones, list):
            raise CatalogError("invalid catalog schema")
        if len(custom) + len(overrides) > MAX_ENTRIES:
            raise CatalogError("catalog entry limit exceeded")
        for sid, fields in custom.items():
            self._validate_id(sid)
            self._validate_fields(fields, V1_FIELDS, required={"title"})
            if sid in entries:
                raise CatalogError("invalid custom source entry")
        for sid, fields in overrides.items():
            self._validate_id(sid)
            self._validate_fields(fields, V1_FIELDS)
            if sid not in entries:
                raise CatalogError("invalid built-in source override")
        deleted = set()
        for sid in tombstones:
            self._validate_id(sid)
            if sid not in entries or sid in deleted:
                raise CatalogError("invalid source tombstones")
            deleted.add(sid)

    def _validate_collection(self, state):
        required = HEADER_FIELDS | {"sources"}
        if (not required <= state.keys() or state.keys() - (required | {"groups", "starter_groups_initialized", "library_layout", "seed_version", "added_at"})
                or not isinstance(state["sources"], list)
                or ("seed_version" in state and (type(state["seed_version"]) is not int or state["seed_version"] < 0))
                or ("starter_groups_initialized" in state and state["starter_groups_initialized"] is not True)):
            raise CatalogError("invalid catalog schema")
        if len(state["sources"]) > self.max_entries:
            raise CatalogError("catalog entry limit exceeded")

    def _validate_v2(self, state):
        self._validate_collection(state)
        ids = set()
        for record in state["sources"]:
            if not isinstance(record, dict) or record.keys() != {"source_id", "profile", "configuration"}:
                raise CatalogError("invalid catalog source")
            sid = record["source_id"]
            self._validate_id(sid)
            if sid in ids:
                raise CatalogError("duplicate source ID")
            ids.add(sid)
            profile = record["profile"]
            if not isinstance(profile, dict):
                raise CatalogError("invalid source profile")
            self._validate_fields({k: v for k, v in profile.items() if k != source_rights.FIELD},
                                  PROFILE_FIELDS, required={"title"})
            if source_rights.FIELD in profile:
                try:
                    source_rights.validate(profile[source_rights.FIELD])
                except ValueError as exc:
                    raise CatalogError(str(exc)) from exc
            self._validate_fields(record["configuration"], CONFIG_FIELDS, required={"format"})
            if record["configuration"].get("format") == "kolibri" or (DISCOVERY_FIELDS | UPDATE_POLICY_FIELDS) & record["configuration"].keys():
                from . import update_discovery_config
                try:
                    update_discovery_config.settings(record["configuration"])
                except ValueError as exc:
                    raise CatalogError(str(exc)) from exc
        if "groups" in state:
            self._validate_groups(state["groups"], ids)
        if "library_layout" in state:
            self._validate_library_layout(state["library_layout"], ids, state.get("groups", []))
        if "added_at" in state:
            self._validate_added_at(state["added_at"], ids, state.get("groups", []))

    def _validate_library_layout(self, layout, known, groups=()):
        if (not isinstance(layout, dict)
                or layout.keys() - {"preserve_source_order", "homepage"} != {"source_order", "group_by"}
                or type(layout.get("preserve_source_order", False)) is not bool):
            raise CatalogError("invalid library layout")
        order = layout["source_order"]
        if not isinstance(order, list) or len(order) > MAX_ENTRIES or layout["group_by"] not in LIBRARY_GROUP_MODES:
            raise CatalogError("invalid library layout order or grouping")
        for sid in order:
            self._validate_id(sid)
        if len(set(order)) != len(order) or not set(order) <= known:
            raise CatalogError("library layout contains duplicate or unknown source IDs")
        if "homepage" in layout:
            self._validate_homepage(layout["homepage"], known, groups)

    def _validate_homepage(self, homepage, known, groups):
        if (not isinstance(homepage, dict) or set(homepage) != {"mode", "modes"}
                or homepage["mode"] not in HOMEPAGE_MODES
                or not isinstance(homepage["modes"], dict)
                or not set(homepage["modes"]) <= set(HOMEPAGE_MODES)):
            raise CatalogError("invalid homepage configuration")
        for mode, config in homepage["modes"].items():
            required = {"sort"} if mode == "sources" else {"sort", "standalone", "order"}
            if not isinstance(config, dict) or set(config) != required or config["sort"] not in HOMEPAGE_SORTS:
                raise CatalogError("invalid homepage mode configuration")
            if mode == "sources":
                continue
            standalone, order = config["standalone"], config["order"]
            if not isinstance(standalone, list) or len(standalone) > MAX_ENTRIES:
                raise CatalogError("invalid standalone source selection")
            for sid in standalone:
                self._validate_id(sid)
            if len(set(standalone)) != len(standalone) or not set(standalone) <= known:
                raise CatalogError("duplicate or unknown standalone source")
            valid = {"source:" + sid for sid in standalone}
            valid.update("group:" + group["group_id"] for group in groups if group["kind"] == mode)
            if (not isinstance(order, list) or len(order) > MAX_ENTRIES + MAX_GROUPS
                    or any(not isinstance(key, str) or key not in valid for key in order)
                    or len(set(order)) != len(order)):
                raise CatalogError("invalid homepage tile order")

    def _validate_added_at(self, dates, known, groups):
        valid = {"source:" + sid for sid in known}
        valid.update(group["kind"] + ":" + group["group_id"] for group in groups)
        if not isinstance(dates, dict) or not set(dates) <= valid:
            raise CatalogError("invalid library creation dates")
        for stamp in dates.values():
            try:
                if not isinstance(stamp, str) or len(stamp) > 64 or datetime.fromisoformat(stamp).utcoffset() is None:
                    raise ValueError
            except ValueError as exc:
                raise CatalogError("invalid library creation date") from exc

    @staticmethod
    def _prune_homepage(state, kind, item_id):
        state.get("added_at", {}).pop(kind + ":" + item_id, None)
        modes = state.get("library_layout", {}).get("homepage", {}).get("modes", {})
        for mode, config in modes.items():
            if mode == "sources":
                continue
            if kind == "source":
                config["standalone"] = [sid for sid in config["standalone"] if sid != item_id]
                key = "source:" + item_id
            elif kind == mode:
                key = "group:" + item_id
            else:
                continue
            config["order"] = [entry for entry in config["order"] if entry != key]

    def _validated_payload(self, state):
        self._validate_v2(state)
        payload = json.dumps(state, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        if len(payload) > self.max_bytes:
            raise CatalogError("catalog exceeds size limit")
        return payload

    @staticmethod
    def _validate_id(sid):
        if not isinstance(sid, str) or not ID_RE.fullmatch(sid):
            raise CatalogError("invalid source ID")

    def _validate_fields(self, fields, allowed, *, required: Set[str] = frozenset()):
        if not isinstance(fields, dict) or fields.keys() - allowed or not required <= fields.keys():
            raise CatalogError("invalid source fields")
        for key, value in fields.items():
            self._validate_field(key, value)

    @staticmethod
    def _validate_field(key, value):
        if key == "icon_png" and value != "":
            try:
                if not isinstance(value, str) or len(value) > MAX_ICON_FIELD:
                    raise ValueError
                image = base64.b64decode(value, validate=True)
                if base64.b64encode(image).decode("ascii") != value:
                    raise ValueError
                if not image.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"):
                    raise ValueError
                if any(not 1 <= int.from_bytes(image[offset:offset + 4], "big") <= MAX_ICON_DIMENSION
                       for offset in (16, 20)):
                    raise ValueError
                if not image.endswith(b"\x00\x00\x00\x00IEND\xaeB\x60\x82"):
                    raise ValueError
            except (ValueError, binascii.Error) as exc:
                raise CatalogError("invalid source icon PNG") from exc
            return
        if (not isinstance(value, str) or len(value) > MAX_FIELD
                or any(ord(c) < 32 or 0xD800 <= ord(c) <= 0xDFFF for c in value)):
            raise CatalogError("invalid source field")
        if key == "title" and not value.strip():
            raise CatalogError("title is required")
        if key == "search_enabled" and value not in {"", "yes", "no"}:
            raise CatalogError("search_enabled must be yes or no")
        if key == "catalog_provider" and value and not ID_RE.fullmatch(value):
            raise CatalogError("invalid catalog provider")
        if key == "format" and not ID_RE.fullmatch(value):
            raise CatalogError("invalid source format")
        if key == "expected_size_bytes" and value and not re.fullmatch(r"[1-9][0-9]{0,19}", value):
            raise CatalogError("expected size must be a positive decimal byte count")
        if key == "kolibri_channel_id" and value and not re.fullmatch(r"[a-f0-9]{32}", value):
            raise CatalogError("Kolibri channel ID must contain 32 lowercase hexadecimal characters")
        if key == "publisher_md5" and value and not re.fullmatch(r"[a-fA-F0-9]{32}", value):
            raise CatalogError("Publisher MD5 must contain exactly 32 hexadecimal characters")
        if key == "publisher_sha1" and value and not re.fullmatch(r"[a-fA-F0-9]{40}", value):
            raise CatalogError("Publisher SHA-1 must contain exactly 40 hexadecimal characters")
        if key == "sha256" and value and not re.fullmatch(r"[a-fA-F0-9]{64}", value):
            raise CatalogError("SHA-256 must contain exactly 64 hexadecimal characters")
        if key == "source_url" and value:
            try:
                parsed = urlsplit(value)
                if (parsed.scheme not in {"http", "https"} or not parsed.hostname
                        or parsed.username is not None or parsed.password is not None or parsed.path.startswith("//")):
                    raise ValueError
                if any(part in {".", ".."} for part in parsed.path.split("/")):
                    raise ValueError
                parsed.port
            except ValueError as exc:
                raise CatalogError("source URL must be a safe HTTP(S) URL") from exc

    @staticmethod
    def _snapshot(state):
        return {key: state[key] for key in ("revision", "updated_at", "sources", "groups", "library_layout", "added_at") if key in state}

    @staticmethod
    def _apply_fields(record, fields):
        for key, value in fields.items():
            record["profile" if key in PROFILE_FIELDS else "configuration"][key] = value

    def _record(self, sid, fields):
        record = {"source_id": sid, "profile": {}, "configuration": {"format": "unspecified"}}
        self._apply_fields(record, fields)
        return record

    def _seed_record(self, entry):
        fields = {key: entry[key] for key in V1_FIELDS & entry.keys()}
        if entry["kind"] != "planned":
            fields["format"] = entry["kind"]
        if "bytes" in entry:
            fields["expected_size_bytes"] = str(entry["bytes"])
        return self._record(entry["source_id"], fields)

    def _convert_v1(self, value, entries):
        custom, overrides, tombstones = value["custom"], value["overrides"], set(value["tombstones"])
        records = []
        for sid, entry in entries.items():
            if sid in tombstones:
                continue
            record = self._seed_record(entry)
            self._apply_fields(record, overrides.get(sid, {}))
            records.append(record)
        records.extend(self._record(sid, custom[sid]) for sid in sorted(custom))
        return {"schema_version": SCHEMA_VERSION, "revision": value["revision"],
                "updated_at": value.get("updated_at"), "sources": records}

    def _convert_draft_v2(self, state):
        # The unfinished implementation wrote this shape during development.
        # Recognize only its exact shape; reject unexpected data instead of
        # silently dropping it. The old marker has no role after importing.
        entries = {entry["source_id"]: entry for entry in source_catalog.builtin_sources()}
        records = []
        for record in state["sources"]:
            if (not isinstance(record, dict)
                    or record.keys() != {"source_id", "profile", "configuration", "candidate", "seeded"}
                    or type(record["seeded"]) is not bool or record["configuration"] != {}):
                raise CatalogError("invalid draft catalog source")
            sid, profile, candidate = record["source_id"], record["profile"], record["candidate"]
            self._validate_id(sid)
            if not isinstance(profile, dict):
                raise CatalogError("invalid draft catalog profile")
            seed = entries.get(sid) if record["seeded"] else None
            if record["seeded"] and seed is None:
                raise CatalogError("unknown draft seed")
            static = {k: v for k, v in (seed or {}).items() if k not in V1_FIELDS | {"source_id"}}
            if (profile.keys() - V1_FIELDS != static.keys()
                    or any(type(profile[k]) is not type(v) or profile[k] != v for k, v in static.items())):
                raise CatalogError("invalid draft catalog metadata")
            fields = {k: v for k, v in profile.items() if k in V1_FIELDS}
            self._validate_fields(fields, V1_FIELDS, required={"title"})
            self._validate_fields(candidate, CANDIDATE_FIELDS)
            if seed is not None:
                defaults = self._seed_record(seed)["configuration"]
                fields = defaults | fields
            records.append(self._record(sid, fields | candidate))
        return dict(state, sources=records)

    def get(self, *, initialize=True):
        with LOCK:
            fd = self._file_lock()
            try:
                return self._snapshot(self._read(initialize=initialize, reuse_validated=not self.seed_defaults))
            finally:
                os.close(fd)

    def mutate(self, operation, source_id, fields, revision, busy=False, *, activity_action=None, activity_trigger="manual"):
        self._validate_id(source_id)
        if type(revision) is not int or revision < 0:
            raise CatalogError("revision precondition required")
        if busy:
            raise CatalogError("source has active or unresolved acquisition")
        if operation not in ("add", "edit", "remove"):
            raise CatalogError("unknown operation")
        self._validate_fields(fields, EDITABLE, required={"title"} if operation == "add" else frozenset())
        if operation == "remove" and fields:
            raise CatalogError("remove does not accept source fields")
        with LOCK:
            fd = self._file_lock()
            try:
                state = self._read()
                if state["revision"] != revision:
                    raise RevisionConflict("catalog revision changed")
                records = {record["source_id"]: record for record in state["sources"]}
                prior = records.get(source_id)
                old = json.loads(json.dumps(prior)) if prior else None
                if operation == "add":
                    if source_id in records:
                        raise CatalogError("source ID already exists")
                    if self.seed_defaults and source_id.startswith("catalog-item-"):
                        raise CatalogError("Reserved managed item ID")
                    record = self._record(source_id, fields)
                    artwork = source_catalog.artwork_default(record)
                    if artwork is not None and "icon_png" in artwork and "icon_png" not in record["profile"]:
                        record["profile"]["icon_png"] = artwork["icon_png"]
                    state["sources"].append(record)
                    state.setdefault("added_at", {})["source:" + source_id] = datetime.now(timezone.utc).isoformat()
                else:
                    if source_id not in records:
                        raise CatalogError("source not found")
                    if operation == "edit":
                        self._apply_fields(records[source_id], fields)
                    else:
                        state["sources"].remove(records[source_id])
                        self._prune_homepage(state, "source", source_id)
                        for group in state.get("groups", []):
                            group["source_ids"] = [sid for sid in group["source_ids"] if sid != source_id]
                        if layout := state.get("library_layout"):
                            layout["source_order"] = [sid for sid in layout["source_order"] if sid != source_id]
                if operation != "remove":
                    from . import update_discovery_config
                    current_record = next(r for r in state["sources"] if r["source_id"] == source_id)
                    current_record["configuration"] = update_discovery_config.migrate_periodic(current_record["configuration"])
                state["revision"] += 1
                state["updated_at"] = datetime.now(timezone.utc).isoformat()
                payload = self._validated_payload(state)
                current = next((r for r in state["sources"] if r["source_id"] == source_id), None)
                if old != current:
                    source_activity.prepare_write(self.path, payload, sid=source_id,
                        action={"add":"added","edit":"edited","remove":"removed"}[operation],
                        name=(current or old)["profile"]["title"],
                        old_edition=(old or {}).get("profile", {}).get("edition"),
                        new_edition=(current or {}).get("profile", {}).get("edition"),
                        trigger=activity_trigger,
                        key=source_activity.event_id(str(self.path), state["revision"], source_id, operation),
                        target=self.path.with_name("source-activity.sqlite3"))
                if activity_action:
                    source_activity.prepare_write(self.path, payload, sid=source_id,
                        action=activity_action, name=current["profile"]["title"],
                        old_edition=(old or {}).get("profile", {}).get("edition"),
                        new_edition=current["profile"].get("edition"),
                        trigger=activity_trigger, append=old != current,
                        key=source_activity.event_id(str(self.path), state["revision"], source_id, activity_action),
                        target=self.path.with_name("source-activity.sqlite3"))
                self._atomic_write(payload)
                if old != current or activity_action:
                    source_activity.reconcile_write(self.path, target=self.path.with_name("source-activity.sqlite3"))
                return self._snapshot(state)
            finally:
                os.close(fd)


    def set_license_permissions(self, source_id, revision, permissions):
        """Edit evidence only; never touch acquisition configuration or publication."""
        self._validate_id(source_id)
        if type(revision) is not int or revision < 0:
            raise CatalogError("revision precondition required")
        try:
            source_rights.validate(permissions)
        except ValueError as exc:
            raise CatalogError(str(exc)) from exc
        with LOCK:
            fd = self._file_lock()
            try:
                state = self._read()
                if state["revision"] != revision:
                    raise RevisionConflict("catalog revision changed")
                record = next((row for row in state["sources"] if row["source_id"] == source_id), None)
                if record is None:
                    raise CatalogError("source not found")
                if permissions["artwork_sha256"] != source_rights.artwork_identity(record):
                    raise RevisionConflict("source artwork changed; review permission evidence")
                record["profile"][source_rights.FIELD] = permissions
                state["revision"] += 1
                state["updated_at"] = datetime.now(timezone.utc).isoformat()
                self._atomic_write(self._validated_payload(state))
                return {"revision": state["revision"], "rights": source_rights.describe(record)}
            finally:
                os.close(fd)

    def set_library_layout(self, revision, layout):
        if type(revision) is not int or revision < 0:
            raise CatalogError("revision precondition required")
        with LOCK:
            fd = self._file_lock()
            try:
                state = self._read()
                if state["revision"] != revision:
                    raise RevisionConflict("catalog revision changed")
                if layout is None:
                    state.pop("library_layout", None)
                else:
                    self._validate_library_layout(layout, {record["source_id"] for record in state["sources"]}, state.get("groups", []))
                    state["library_layout"] = layout
                state["revision"] += 1
                state["updated_at"] = datetime.now(timezone.utc).isoformat()
                self._atomic_write(self._validated_payload(state))
                return self._snapshot(state)
            finally:
                os.close(fd)

    def _validate_groups(self, groups, source_ids):
        if not isinstance(groups, list) or len(groups) > MAX_GROUPS:
            raise CatalogError("invalid groups or group limit exceeded")
        keys, names = set(), set()
        for group in groups:
            required = {"kind", "group_id", "name", "source_ids"}
            if not isinstance(group, dict) or not required <= group.keys() or group.keys() - (required | {"icon_png"}):
                raise CatalogError("invalid group")
            kind, gid, name, members = (group[k] for k in ("kind", "group_id", "name", "source_ids"))
            if not isinstance(kind, str) or kind not in GROUP_KINDS:
                raise CatalogError("invalid group kind")
            self._validate_id(gid)
            if "icon_png" in group:
                self._validate_field("icon_png", group["icon_png"])
            self._validate_field("title", name)
            if len(name) > MAX_GROUP_NAME or name != name.strip():
                raise CatalogError("invalid group name")
            if (kind, gid) in keys or (kind, name.casefold()) in names:
                raise CatalogError("duplicate group ID or name")
            keys.add((kind, gid))
            names.add((kind, name.casefold()))
            if not isinstance(members, list) or len(members) > MAX_ENTRIES:
                raise CatalogError("invalid group memberships")
            for sid in members:
                self._validate_id(sid)
            if len(set(members)) != len(members) or not set(members) <= source_ids:
                raise CatalogError("duplicate or unknown source membership")

    def mutate_group(self, operation, kind, group_id, revision, *, name=None, source_ids=None, group_ids=None, icon_png=None):
        if not isinstance(kind, str) or kind not in GROUP_KINDS:
            raise CatalogError("invalid group kind")
        self._validate_id(group_id)
        if type(revision) is not int or revision < 0:
            raise CatalogError("revision precondition required")
        bulk = operation in ("bulk-add", "bulk-remove", "bulk-replace")
        if bulk:
            if group_id != "bulk" or name is not None or not isinstance(group_ids, list) or len(group_ids) > MAX_GROUPS:
                raise CatalogError("invalid bulk grouping request")
            for gid in group_ids:
                self._validate_id(gid)
            if len(set(group_ids)) != len(group_ids) or (not group_ids and operation != "bulk-replace"):
                raise CatalogError("invalid bulk grouping IDs")
        elif group_ids is not None:
            raise CatalogError("unexpected grouping IDs")
        if operation not in ("bulk-add", "bulk-remove", "bulk-replace", "create", "create-and-assign", "rename", "set-icon", "delete", "add-members", "remove-members", "reorder-members", "initialize-categories", "merge-defaults"):
            raise CatalogError("unknown group operation")
        if operation == "set-icon":
            self._validate_field("icon_png", icon_png)
        elif icon_png is not None:
            raise CatalogError("unexpected grouping icon")
        if operation in ("create", "create-and-assign", "rename"):
            self._validate_field("title", name)
            if len(name) > MAX_GROUP_NAME or name != name.strip() or (operation != "create-and-assign" and source_ids is not None):
                raise CatalogError("invalid group name or fields")
        if bulk or operation in ("add-members", "remove-members", "reorder-members", "create-and-assign"):
            if (name is not None and operation != "create-and-assign") or not isinstance(source_ids, list) or not 0 < len(source_ids) <= MAX_ENTRIES:
                raise CatalogError("invalid membership request")
            for sid in source_ids:
                self._validate_id(sid)
            if len(set(source_ids)) != len(source_ids):
                raise CatalogError("duplicate source IDs")
        elif operation not in ("create", "rename") and (name is not None or source_ids is not None):
            raise CatalogError("operation does not accept group fields")
        if operation in ("initialize-categories", "merge-defaults") and (kind != "categories" or group_id != "defaults"):
            raise CatalogError("invalid default category request")
        with LOCK:
            fd = self._file_lock()
            try:
                state = self._read()
                if state["revision"] != revision:
                    raise RevisionConflict("catalog revision changed")
                groups = state.setdefault("groups", [])
                known = {record["source_id"] for record in state["sources"]}
                group = next((g for g in groups if (g["kind"], g["group_id"]) == (kind, group_id)), None)
                if bulk:
                    selected = set(source_ids)
                    targets = set(group_ids)
                    available = {g["group_id"] for g in groups if g["kind"] == kind}
                    if not selected <= known or not targets <= available:
                        raise CatalogError("unknown source or grouping ID")
                    for item in groups:
                        if item["kind"] != kind:
                            continue
                        members = set(item["source_ids"])
                        if item["group_id"] in targets and operation in ("bulk-add", "bulk-replace"):
                            members.update(selected)
                        elif operation == "bulk-replace" or (operation == "bulk-remove" and item["group_id"] in targets):
                            members.difference_update(selected)
                        item["source_ids"] = [sid for sid in item["source_ids"] if sid in members] + sorted(members - set(item["source_ids"]))
                elif operation == "merge-defaults":
                    self._merge_starter_groups(state, populate=True)
                elif operation == "initialize-categories":
                    if any(g["kind"] == "categories" for g in groups):
                        raise CatalogError("categories already exist; manage them individually")
                    groups.extend(dict(kind="categories", group_id=gid, name=label, source_ids=[])
                                  for gid, label in DEFAULT_CATEGORIES)
                elif operation in ("create", "create-and-assign"):
                    if group is not None:
                        raise CatalogError("group ID already exists")
                    if source_ids is not None and not set(source_ids) <= known:
                        raise CatalogError("unknown source ID")
                    groups.append(dict(kind=kind, group_id=group_id, name=name, source_ids=list(source_ids or [])))
                    state.setdefault("added_at", {})[kind + ":" + group_id] = datetime.now(timezone.utc).isoformat()
                else:
                    if group is None:
                        raise CatalogError("group not found")
                    if operation == "rename":
                        group["name"] = name
                    elif operation == "set-icon":
                        if icon_png:
                            group["icon_png"] = icon_png
                        else:
                            group.pop("icon_png", None)
                    elif operation == "delete":
                        groups.remove(group)
                        self._prune_homepage(state, kind, group_id)
                    else:
                        if not set(source_ids) <= known:
                            raise CatalogError("unknown source ID")
                        if operation == "reorder-members":
                            if set(source_ids) != set(group["source_ids"]):
                                raise CatalogError("member order must contain exactly the current memberships")
                            group["source_ids"] = list(source_ids)
                        elif operation == "add-members":
                            group["source_ids"].extend(sorted(set(source_ids) - set(group["source_ids"])))
                        else:
                            removed = set(source_ids)
                            group["source_ids"] = [sid for sid in group["source_ids"] if sid not in removed]
                state["revision"] += 1
                state["updated_at"] = datetime.now(timezone.utc).isoformat()
                self._atomic_write(self._validated_payload(state))
                return self._snapshot(state)
            finally:
                os.close(fd)

    def _atomic_write(self, payload):
        # The active mutation may have prepared an intent for this exact payload;
        # do not discard it. Recover earlier committed events before replacement.
        journal = self.path.with_name("source-activity.sqlite3")
        if journal.exists():
            source_activity.reconcile_write(self.path, target=journal)
        fd, name = tempfile.mkstemp(prefix="." + self.path.name + ".", dir=self.path.parent)
        try:
            with os.fdopen(fd, "wb") as stream:
                os.fchmod(stream.fileno(), 0o600)
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(name, self.path)
            try:
                dfd = os.open(self.path.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
                try:
                    os.fsync(dfd)
                finally:
                    os.close(dfd)
            except OSError:
                pass
        except BaseException:
            try:
                os.unlink(name)
            except OSError:
                pass
            raise
