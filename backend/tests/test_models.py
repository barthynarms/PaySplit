import uuid

import pytest
from sqlalchemy.exc import IntegrityError

from app.models import SplitRuleItem, SplitRun, Transfer


def test_rule_item_cannot_have_both_fixed_and_percent(session):
    session.add(
        SplitRuleItem(
            rule_id=uuid.uuid4(), position=1, destination="savings",
            kind="fixed", amount_kobo=100, basis_points=500,
        )
    )
    with pytest.raises(IntegrityError):
        session.flush()


def test_percent_item_needs_valid_basis_points(session):
    session.add(
        SplitRuleItem(
            rule_id=uuid.uuid4(), position=1, destination="savings",
            kind="percent", basis_points=20_000,
        )
    )
    with pytest.raises(IntegrityError):
        session.flush()


def test_beneficiary_item_requires_beneficiary(session):
    session.add(
        SplitRuleItem(
            rule_id=uuid.uuid4(), position=1, destination="beneficiary",
            kind="fixed", amount_kobo=100,
        )
    )
    with pytest.raises(IntegrityError):
        session.flush()


def test_a_cycle_cannot_run_twice_for_the_same_user(session):
    user, rule = uuid.uuid4(), uuid.uuid4()
    session.add(SplitRun(user_id=user, rule_id=rule, cycle_key="2026-12", trigger="auto", input_kobo=100))
    session.flush()
    session.add(SplitRun(user_id=user, rule_id=rule, cycle_key="2026-12", trigger="manual", input_kobo=100))
    with pytest.raises(IntegrityError):
        session.flush()


def test_a_rule_item_cannot_be_paid_twice_in_one_run(session):
    run, item = uuid.uuid4(), uuid.uuid4()
    session.add(Transfer(split_run_id=run, rule_item_id=item, amount_kobo=100))
    session.flush()
    session.add(Transfer(split_run_id=run, rule_item_id=item, amount_kobo=100))
    with pytest.raises(IntegrityError):
        session.flush()
