"""SeatDesk algorithms toolkit (Part C1)."""
from typing import Callable, Iterable, TypeVar

T = TypeVar("T")


def merge_sorted(a: list[T], b: list[T], key: Callable[[T], object] = lambda x: x) -> list[T]:
    """Merge two pre-sorted lists in O(n + m) using two pointers (a wins ties)."""
    result: list[T] = []
    i, j = 0, 0
    len_a, len_b = len(a), len(b)
    while i < len_a and j < len_b:
        if key(a[i]) <= key(b[j]):
            result.append(a[i])
            i += 1
        else:
            result.append(b[j])
            j += 1
    if i < len_a:
        result.extend(a[i:])
    if j < len_b:
        result.extend(b[j:])
    return result


def second_highest_fare(fares: Iterable[int]) -> int | None:
    """Return the second-largest distinct fare in a single O(n) pass, or None."""
    first: int | None = None
    second: int | None = None
    for fare in fares:
        if first is None or fare > first:
            if first is not None and fare != first:
                second = first
            first = fare
        elif fare != first and (second is None or fare > second):
            second = fare
    return second


def duplicate_bookings(bookings: Iterable[dict]) -> list[tuple[int, int]]:
    """Return sorted (passenger_id, trip_id) pairs that occur more than once."""
    counts: dict[tuple[int, int], int] = {}
    for booking in bookings:
        pair = (booking["passenger_id"], booking["trip_id"])
        counts[pair] = counts.get(pair, 0) + 1
    return sorted(pair for pair, count in counts.items() if count > 1)


def pairs_for_budget_nested(fares: list[int], budget: int) -> tuple[list[tuple[int, int]], int]:
    """Find index pairs (i < j) summing to budget in O(n^2) with comparison count."""
    pairs: list[tuple[int, int]] = []
    comparisons = 0
    n = len(fares)
    for i in range(n):
        for j in range(i + 1, n):
            comparisons += 1
            if fares[i] + fares[j] == budget:
                pairs.append((i, j))
    return pairs, comparisons


def pairs_for_budget_hashed(fares: list[int], budget: int) -> tuple[list[tuple[int, int]], int]:
    """Find index pairs (i < j) summing to budget via hash map + final sort."""
    seen: dict[int, list[int]] = {}
    pairs: list[tuple[int, int]] = []
    lookups = 0
    for j, fare in enumerate(fares):
        lookups += 1
        complement = budget - fare
        if complement in seen:
            for i in seen[complement]:
                pairs.append((i, j))
        seen.setdefault(fare, []).append(j)
    pairs.sort()
    return pairs, lookups
