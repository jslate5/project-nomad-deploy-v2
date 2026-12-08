"""Shared content choices and capacity calculation for the live installer and staging."""

import upstream

GROUPS = {
    "wikipedia": "Wikipedia",
    "maps": "Worldwide Maps",
    "khan": "Khan Academy",
    "library": "Curated Library (all six subjects)",
    "ai": "Local AI (all four models)",
    "drug": "Drug Reference",
}
EDITIONS = {
    "all-mini": "Compact",
    "all-nopic": "No Images",
    "all-maxi": "Full Illustrated",
}


def default_selection():
    return {"groups": list(GROUPS), "wikipedia": "all-maxi"}


def payload_group(item):
    method = item.get("import_method", "")
    if method == "kiwix-library":
        return upstream.wikipedia_edition(item) or "library"
    if item["id"].startswith("maps:"):
        return "maps"
    if method.startswith("kolibri-"):
        return "khan"
    if method == "ollama-model-store":
        return "ai"
    if method == "drug-label-ingest":
        return "drug"
    return "core"


def chosen_groups(selection):
    groups = selection["groups"]
    edition = selection["wikipedia"]
    if (not isinstance(groups, list) or groups != [group for group in GROUPS if group in groups]
            or (edition not in upstream.WIKIPEDIA_EDITIONS if "wikipedia" in groups else edition is not None)):
        raise ValueError("Invalid content selection")
    return ["core", *[edition if group == "wikipedia" else group for group in groups]]


def space(catalog, selection):
    groups = chosen_groups(selection)
    staged = sum(catalog["staged_bytes"][group] for group in groups)
    temporary = sum(catalog["temporary_bytes"].get(group, 0) for group in groups)
    return staged + temporary + catalog["docker_expansion_bytes"] + catalog["ubuntu_and_margin_bytes"]
