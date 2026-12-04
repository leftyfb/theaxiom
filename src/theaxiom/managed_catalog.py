"""Shared administrative interface for registered multi-item catalog adapters."""
import logging
import threading

from . import item_catalog, nps_catalog

LOG = logging.getLogger(__name__)
PROVIDERS = {nps_catalog.PROVIDER: nps_catalog}
_LOCK = threading.Lock()
_REFRESH = {}
FILTERS = {"query", "place", "format", "selected_only", "page", "count"}


def provider_for(config):
    if config.get("format") != "catalog":
        return None
    provider = config.get("catalog_provider")
    return provider if isinstance(provider, str) and provider in PROVIDERS else None


def _refresh(provider):
    try:
        PROVIDERS[provider].refresh()
        result = "complete"
    except Exception:
        LOG.exception("Managed catalog refresh failed")
        result = "failed"
    with _LOCK:
        _REFRESH[provider] = result


def _start(provider):
    with _LOCK:
        if _REFRESH.get(provider) == "running":
            return
        _REFRESH[provider] = "running"
        worker = threading.Thread(target=_refresh, args=(provider,), daemon=True)
        worker.start()


def request(config, data):
    provider = provider_for(config)
    if provider is None:
        raise ValueError("Source has no supported catalog provider")
    action = data.get("action")
    fields = {k: v for k, v in data.items() if k not in {"action", "source_id"}}
    if action == "refresh" and not fields:
        _start(provider)
    elif action == "browse" and fields.keys() <= FILTERS:
        pass
    elif action == "select" and set(fields) == {"revision", "ids", "enabled"}:
        item_catalog.select(provider, **fields)
        fields = {}
    elif action == "select-matching" and set(fields) == {"revision", "enabled", "filters"}:
        filters = fields["filters"]
        if (not isinstance(filters, dict) or filters.keys() - (FILTERS - {"page", "count"})
                or type(fields["enabled"]) is not bool or type(fields["revision"]) is not int):
            raise ValueError("Invalid catalog filter selection")
        item_catalog.select_matching(provider, fields["revision"], fields["enabled"], **filters)
        fields = {}
    else:
        raise ValueError("Invalid catalog action")
    result = item_catalog.browse(provider, **fields)
    with _LOCK:
        result["refresh"] = _REFRESH.get(provider, "idle")
    return result
