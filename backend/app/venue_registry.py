"""Venue registry - a fixed catalog, not user-generated data, so this is a
plain Python constant rather than a database table (docs/phase-4-design.md
§11). Sourced from inspecting brycewang-stanford/Awesome-Journal-Skills at
commit 36b2bbb357fa51c258311028af66721b5cf99347 (2026-08-27, MIT license).

Only `writing_skill`/`review_skill` set to a real skill name have a locally
authored SKILL.md under backend/.claude/skills/ - every other entry is
still a *recognized* venue (so venue_selected is meaningful and audited),
but routes to the "skill unavailable, using generic" fallback (spec §51)
rather than pretending compliance rules exist for it.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class VenueInfo:
    key: str
    display_name: str
    type: str
    field: str
    writing_skill: str | None
    review_skill: str | None
    source: str


_SOURCE = "Awesome-Journal-Skills @ 36b2bbb (2026-08-27)"

VENUE_REGISTRY: dict[str, VenueInfo] = {
    "cvpr": VenueInfo(
        key="cvpr",
        display_name="CVPR",
        type="conference",
        field="computer_vision",
        writing_skill="venue-cvpr",
        review_skill="venue-cvpr",
        source=_SOURCE,
    ),
    "nature": VenueInfo(
        key="nature",
        display_name="Nature",
        type="journal",
        field="general_science",
        writing_skill="venue-nature",
        review_skill="venue-nature",
        source=_SOURCE,
    ),
    # Recognized (present in the upstream registry's 744 venues) but no
    # locally-authored skill this phase - see docs/phase-4-design.md §12.
    "eccv": VenueInfo("eccv", "ECCV", "conference", "computer_vision", None, None, _SOURCE),
    "iccv": VenueInfo("iccv", "ICCV", "conference", "computer_vision", None, None, _SOURCE),
    "neurips": VenueInfo("neurips", "NeurIPS", "conference", "machine_learning", None, None, _SOURCE),
    "icml": VenueInfo("icml", "ICML", "conference", "machine_learning", None, None, _SOURCE),
    "acl": VenueInfo("acl", "ACL", "conference", "nlp", None, None, _SOURCE),
    "aaai": VenueInfo("aaai", "AAAI", "conference", "artificial_intelligence", None, None, _SOURCE),
}


def resolve_venue(target_venue: str | None) -> VenueInfo | None:
    if not target_venue:
        return None
    key = target_venue.strip().lower()
    return VENUE_REGISTRY.get(key)


def list_venues() -> list[VenueInfo]:
    return list(VENUE_REGISTRY.values())


__all__ = ["VenueInfo", "VENUE_REGISTRY", "resolve_venue", "list_venues"]
