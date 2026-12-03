"""Resolve homepage tiles from the catalog and *published* library records."""
from datetime import datetime, timezone

from .source_catalog import default_group_artwork


GROUP_QUERY = {"categories": "category", "collections": "collection", "tags": "tag"}
_MIN_DATE = datetime.min.replace(tzinfo=timezone.utc)


def tiles(catalog, sources, groups):
    """Return ordered, publication-gated tiles without rewriting existing settings."""
    layout = catalog.get("library_layout", {})
    homepage = layout.get("homepage")
    if homepage is None:
        mode = layout.get("group_by", "none")
        if mode == "none":
            mode = "sources"
        assigned = {sid for group in catalog.get("groups", []) if group["kind"] == mode
                    for sid in group["source_ids"]}
        config = {"sort": "custom", "standalone": [source["source_id"] for source in sources
                                                  if source["source_id"] not in assigned]}
    else:
        mode = homepage["mode"]
        config = homepage["modes"].get(mode, {})
    sort = config.get("sort", "custom")
    sources_by_id = {source["source_id"]: source for source in sources}
    source_rank = {sid: index for index, sid in enumerate(layout.get("source_order", []))}
    source_insertion = {record["source_id"]: index for index, record in enumerate(catalog["sources"])}
    group_insertion = {group["group_id"]: index for index, group in enumerate(catalog.get("groups", []))
                       if group["kind"] == mode}
    entries = []
    for source in sources:
        sid = source["source_id"]
        if mode == "sources" or sid in config.get("standalone", []):
            entries.append(dict(source, tile_kind="source", tile_key="source:" + sid,
                                date_key="source:" + sid, insertion=source_insertion.get(sid, 0)))
    if mode != "sources":
        for group in groups:
            if group["kind"] != mode:
                continue
            members = [sid for sid in group["source_ids"] if sid in sources_by_id]
            if not members:
                continue
            gid = group["group_id"]
            entries.append(dict(tile_kind="group", tile_key="group:" + gid,
                                date_key=mode + ":" + gid, insertion=group_insertion.get(gid, 0),
                                name=group["name"], entry_path="/?" + GROUP_QUERY[mode] + "=" + gid,
                                category=GROUP_QUERY[mode].capitalize(), source_count=len(members),
                                icon_png=group.get("icon_png") or default_group_artwork(mode, gid),
                                **({"members": [sources_by_id[sid] for sid in members]}
                                   if mode == "collections" else {})))
    def alphabetical(entry):
        return entry["name"].casefold(), entry["tile_key"]
    if sort == "alphabetical":
        return sorted(entries, key=alphabetical)
    if sort == "date-added":
        dates = catalog.get("added_at", {})
        def added(entry):
            stamp = dates.get(entry["date_key"])
            return (datetime.fromisoformat(stamp) if stamp else _MIN_DATE, entry["insertion"])
        return sorted(sorted(entries, key=alphabetical), key=added, reverse=True)
    if mode == "sources":
        return sorted(entries, key=lambda entry: (source_rank.get(entry["source_id"], len(source_rank)),
                       entry.get("homepage_rank", entry["insertion"]), entry["tile_key"]))
    rank = {key: index for index, key in enumerate(config.get("order", []))}
    return sorted(entries, key=lambda entry: (rank.get(entry["tile_key"], len(rank)), alphabetical(entry)))
