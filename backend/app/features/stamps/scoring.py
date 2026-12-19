"""Which places of an area are its stamps (pure functions, no SQL; docs/API.md "stamps").

Score: a Bayesian average of a place's reviews in which a local's review counts
LOCAL_WEIGHT times and a traveler's TRAVELER_WEIGHT times, pulled towards PRIOR_MEAN
by PRIOR_WEIGHT votes, so a single 5-star review does not beat a place many people
love. Places without reviews have no score and are never picked: a stamp (and hidden
gem) is earned through reviews, so an area with few reviewed places gets fewer picks.

Pick: walk the places by score (ties: smaller id first); take the best place of each
category not taken yet until there are STAMPS_PER_AREA, then fill the free slots with
the best remaining places whose category has only one pick so far: a category never
has more than MAX_PER_CATEGORY picks, so an area with few categories gets fewer than
STAMPS_PER_AREA. Fully deterministic for the same input.

The picks are computed once a day and stored (service.ensure_today); they are the day's
stamps and its hidden gems (docs/ARCHITECTURE.md §1 "Hidden gems & stamps").
"""
from typing import Any, Dict, Iterable, List, Mapping, Optional

STAMPS_PER_AREA = 6
MAX_PER_CATEGORY = 2
LOCAL_WEIGHT = 2
TRAVELER_WEIGHT = 1
PRIOR_MEAN = 3.5
PRIOR_WEIGHT = 2
_SCORE_DIGITS = 9  # rounding makes equal scores compare equal, so ties reach the id


def place_score(local_count: int, local_sum: int, traveler_count: int, traveler_sum: int) -> Optional[float]:
    """Weighted Bayesian average rating, or None without local or traveler reviews.

    local_sum / traveler_sum are the sums of the ratings (1-5) of each group.
    """
    weight = LOCAL_WEIGHT * local_count + TRAVELER_WEIGHT * traveler_count
    if weight <= 0:
        return None
    total = PRIOR_WEIGHT * PRIOR_MEAN + LOCAL_WEIGHT * local_sum + TRAVELER_WEIGHT * traveler_sum
    return round(total / (PRIOR_WEIGHT + weight), _SCORE_DIGITS)


def score_of(place: Mapping[str, Any]) -> Optional[float]:
    """place_score of a candidate row (local_count, local_sum, traveler_count, traveler_sum)."""
    return place_score(place["local_count"], place["local_sum"],
                       place["traveler_count"], place["traveler_sum"])


def rank_places(places: Iterable[Mapping[str, Any]]) -> List[Mapping[str, Any]]:
    """Places best first: reviewed before unreviewed, higher score first, then smaller id.

    Each place needs id, local_count, local_sum, traveler_count and traveler_sum.
    """
    def key(place):
        score = score_of(place)
        return (score is None, -(score or 0.0), place["id"])
    return sorted(places, key=key)


def pick_stamps(places: Iterable[Mapping[str, Any]], count: int = STAMPS_PER_AREA) -> List[Mapping[str, Any]]:
    """The stamps among `places` (each also needs a category), in pick order.

    Only reviewed places count (the candidate query already leaves the others out). First
    the best place of every category (best categories first) until `count`, then the best
    of the rest whose category has fewer than MAX_PER_CATEGORY picks. Fewer reviewed
    places or categories: fewer than `count` picks.
    """
    ranked = [place for place in rank_places(places) if score_of(place) is not None]
    picked: List[Mapping[str, Any]] = []
    picked_ids = set()
    per_category: Dict[str, int] = {}

    def take(place: Mapping[str, Any]) -> None:
        picked_ids.add(place["id"])
        per_category[place["category"]] = per_category.get(place["category"], 0) + 1
        picked.append(place)

    for place in ranked:
        if len(picked) >= count:
            break
        if place["category"] not in per_category:
            take(place)
    for place in ranked:
        if len(picked) >= count:
            break
        if place["id"] not in picked_ids and per_category.get(place["category"], 0) < MAX_PER_CATEGORY:
            take(place)
    return picked
