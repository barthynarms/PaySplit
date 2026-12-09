"""Pure split calculator. No database, no floats, easy to test.

Design choices:
- Percentages are taken from the FULL pay-in amount (basis points: 10% = 1000).
- Percent amounts are rounded DOWN to a whole kobo, so we never pay out more than we hold.
- Anything not allocated (rounding dust, or income the rules don't cover) is returned as
  `unallocated_kobo` and simply stays in the user's collection account. Nothing is lost
  or created: sum(allocations) + unallocated == amount.
- If the rules need more than the pay-in, we raise SplitError instead of paying partially.
"""
from collections.abc import Iterable
from dataclasses import dataclass


class SplitError(ValueError):
    """The rules cannot be applied to this amount."""


@dataclass(frozen=True)
class RuleItem:
    id: str
    position: int
    kind: str  # "fixed" | "percent"
    amount_kobo: int | None = None
    basis_points: int | None = None


@dataclass(frozen=True)
class Allocation:
    item_id: str
    amount_kobo: int


@dataclass(frozen=True)
class SplitResult:
    allocations: tuple[Allocation, ...]
    unallocated_kobo: int


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def calculate_split(amount_kobo: int, items: Iterable[RuleItem]) -> SplitResult:
    if not _is_int(amount_kobo) or amount_kobo <= 0:
        raise SplitError("amount_kobo must be a positive integer")

    ordered = sorted(items, key=lambda i: i.position)
    ids = [i.id for i in ordered]
    if len(ids) != len(set(ids)):
        raise SplitError("duplicate rule item ids")

    total_bp = 0
    allocations: list[Allocation] = []
    for item in ordered:
        if item.kind == "fixed":
            if not _is_int(item.amount_kobo) or item.amount_kobo <= 0 or item.basis_points is not None:
                raise SplitError(f"invalid fixed item {item.id}")
            value = item.amount_kobo
        elif item.kind == "percent":
            if (
                not _is_int(item.basis_points)
                or not 1 <= item.basis_points <= 10_000
                or item.amount_kobo is not None
            ):
                raise SplitError(f"invalid percent item {item.id}")
            total_bp += item.basis_points
            value = amount_kobo * item.basis_points // 10_000  # floor
        else:
            raise SplitError(f"unknown kind {item.kind!r} on item {item.id}")
        if value > 0:
            allocations.append(Allocation(item.id, value))

    if total_bp > 10_000:
        raise SplitError("percentages add up to more than 100%")

    total = sum(a.amount_kobo for a in allocations)
    if total > amount_kobo:
        raise SplitError(
            f"rules need {total} kobo but only {amount_kobo} kobo was received"
        )
    return SplitResult(tuple(allocations), amount_kobo - total)
