"""VenueRouter: resolves a project's target_venue against the registry and
reports whether a real venue skill is loaded - never pretends compliance
rules exist for a venue this app didn't author a skill for (spec §51).
"""

from app.venue_registry import VenueInfo, resolve_venue


def venue_status(target_venue: str | None) -> dict:
    if not target_venue:
        return {"venue": None, "recognized": False, "writing_skill": None, "review_skill": None, "status": "no_venue_selected"}

    info = resolve_venue(target_venue)
    if info is None:
        return {
            "venue": target_venue,
            "recognized": False,
            "writing_skill": None,
            "review_skill": None,
            "status": "unrecognized_venue",
            "message": (
                f"'{target_venue}' is not in the venue registry. Venue requirements not available - "
                "using generic academic writing/review."
            ),
        }
    if info.writing_skill is None:
        return {
            "venue": info.display_name,
            "recognized": True,
            "writing_skill": None,
            "review_skill": None,
            "status": "skill_unavailable",
            "message": (
                f"Venue skill unavailable for '{info.display_name}' - it is recognized, but no "
                "venue-specific skill has been authored for it yet. The system will continue using "
                "generic academic writing, generic review, and research integrity checks."
            ),
        }
    return {
        "venue": info.display_name,
        "recognized": True,
        "writing_skill": info.writing_skill,
        "review_skill": info.review_skill,
        "status": "loaded",
        "message": f"Venue-specific skills loaded for {info.display_name} (source: {info.source}).",
    }


def get_venue_info(target_venue: str | None) -> VenueInfo | None:
    return resolve_venue(target_venue)


__all__ = ["venue_status", "get_venue_info"]
