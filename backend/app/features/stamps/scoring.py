"""Which places of an area are its stamps (pure functions, no SQL; docs/API.md "stamps").

Score: a Bayesian average of a place's reviews in which a local's review counts
LOCAL_WEIGHT times and a traveler's TRAVELER_WEIGHT times, pulled towards PRIOR_MEAN
by PRIOR_WEIGHT votes, so a single 5-star review does not beat a place many people
love. Places without reviews have no score and rank after every reviewed place.

Pick: walk the places by score (ties: smaller id first); take the best place of each
category not taken yet until there are STAMPS_PER_AREA, then fill the free slots with
the best remaining places. Fully deterministic for the same input.
"""
from typing import Any, Iterable, List, Mapping, Optional

STAMPS_PER_AREA = 6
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


def _score_of(place: Mapping[str, Any]) -> Optional[float]:
    return place_score(place["local_count"], place["local_sum"],
                       place["traveler_count"], place["traveler_sum"])


def rank_places(places: Iterable[Mapping[str, Any]]) -> List[Mapping[str, Any]]:
    """Places best first: reviewed before unreviewed, higher score first, then smaller id.

    Each place needs id, local_count, local_sum, traveler_count and traveler_sum.
    """
    def key(place):
        score = _score_of(place)
        return (score is None, -(score or 0.0), place["id"])
    return sorted(places, key=key)


def pick_stamps(places: Iterable[Mapping[str, Any]], count: int = STAMPS_PER_AREA) -> List[Mapping[str, Any]]:
    """The stamps among `places` (each also needs a category), in pick order.

    First the best place of every category (best categories first) until `count`, then
    the best of the rest. Fewer than `count` places: all of them.
    """
    ranked = rank_places(places)
    picked: List[Mapping[str, Any]] = []
    picked_ids, categories = set(), set()
    for place in ranked:
        if len(picked) >= count:
            break
        if place["category"] not in categories:
            categories.add(place["category"])
            picked_ids.add(place["id"])
            picked.append(place)
    for place in ranked:
        if len(picked) >= count:
            break
        if place["id"] not in picked_ids:
            picked_ids.add(place["id"])
            picked.append(place)
    return picked
