import random

import pytest

from app.services.split import RuleItem, SplitError, calculate_split

NAIRA = 100  # kobo per naira


def test_example_from_the_brief():
    # 600,000 salary: 10%, 100,000 fixed, 50,000 fixed, save 200,000 fixed
    items = [
        RuleItem("a", 1, "percent", basis_points=1000),
        RuleItem("mother", 2, "fixed", amount_kobo=100_000 * NAIRA),
        RuleItem("brother", 3, "fixed", amount_kobo=50_000 * NAIRA),
        RuleItem("savings", 4, "fixed", amount_kobo=200_000 * NAIRA),
    ]
    result = calculate_split(600_000 * NAIRA, items)
    got = {a.item_id: a.amount_kobo for a in result.allocations}
    assert got == {
        "a": 60_000 * NAIRA,
        "mother": 100_000 * NAIRA,
        "brother": 50_000 * NAIRA,
        "savings": 200_000 * NAIRA,
    }
    assert result.unallocated_kobo == 190_000 * NAIRA


def test_rounding_dust_stays_unallocated_and_totals_add_up():
    items = [RuleItem(str(i), i, "percent", basis_points=3333) for i in range(3)]
    result = calculate_split(1001, items)
    assert [a.amount_kobo for a in result.allocations] == [333, 333, 333]
    assert result.unallocated_kobo == 2
    assert sum(a.amount_kobo for a in result.allocations) + result.unallocated_kobo == 1001


def test_rules_exceeding_amount_raise():
    items = [RuleItem("x", 1, "fixed", amount_kobo=2_000)]
    with pytest.raises(SplitError):
        calculate_split(1_000, items)


def test_percentages_over_100_raise():
    items = [
        RuleItem("a", 1, "percent", basis_points=6000),
        RuleItem("b", 2, "percent", basis_points=5000),
    ]
    with pytest.raises(SplitError):
        calculate_split(1_000_000, items)


def test_exactly_100_percent_is_allowed():
    items = [
        RuleItem("a", 1, "percent", basis_points=7000),
        RuleItem("b", 2, "percent", basis_points=3000),
    ]
    result = calculate_split(1_000_000, items)
    assert [a.amount_kobo for a in result.allocations] == [700_000, 300_000]
    assert result.unallocated_kobo == 0


@pytest.mark.parametrize(
    "item",
    [
        RuleItem("a", 1, "fixed", amount_kobo=-5),
        RuleItem("a", 1, "fixed", amount_kobo=0),
        RuleItem("a", 1, "fixed", amount_kobo=100, basis_points=500),
        RuleItem("a", 1, "percent", basis_points=0),
        RuleItem("a", 1, "percent", basis_points=10_001),
        RuleItem("a", 1, "percent", basis_points=500, amount_kobo=100),
        RuleItem("a", 1, "weird", amount_kobo=100),
        RuleItem("a", 1, "fixed", amount_kobo=10.5),  # floats are rejected
    ],
)
def test_invalid_items_are_rejected(item):
    with pytest.raises(SplitError):
        calculate_split(1_000_000, [item])


@pytest.mark.parametrize("amount", [0, -1, 10.5, True])
def test_invalid_amounts_are_rejected(amount):
    with pytest.raises(SplitError):
        calculate_split(amount, [RuleItem("a", 1, "fixed", amount_kobo=1)])


def test_duplicate_ids_rejected():
    items = [RuleItem("a", 1, "fixed", amount_kobo=1), RuleItem("a", 2, "fixed", amount_kobo=1)]
    with pytest.raises(SplitError):
        calculate_split(100, items)


def test_money_is_conserved_for_random_rules():
    rng = random.Random(42)
    for _ in range(1000):
        amount = rng.randint(1, 10**9)
        items = []
        bp_left = 10_000
        for pos in range(rng.randint(1, 5)):
            if rng.random() < 0.5 and bp_left > 1:
                bp = rng.randint(1, bp_left)
                bp_left -= bp
                items.append(RuleItem(f"i{pos}", pos, "percent", basis_points=bp))
            else:
                items.append(RuleItem(f"i{pos}", pos, "fixed", amount_kobo=rng.randint(1, amount)))
        try:
            result = calculate_split(amount, items)
        except SplitError:
            continue  # rules needed more than the pay-in: rejected, nothing moves
        assert all(a.amount_kobo > 0 for a in result.allocations)
        assert result.unallocated_kobo >= 0
        assert sum(a.amount_kobo for a in result.allocations) + result.unallocated_kobo == amount
