from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.db import get_db
from app.models import Beneficiary, SplitRule, SplitRuleItem, SplitRun, User
from app.services.split import RuleItem, SplitError, calculate_split

router = APIRouter(tags=["split-rules"])


class RuleItemInput(BaseModel):
    position: int | None = Field(default=None, ge=1)
    destination: Literal["beneficiary", "savings"]
    beneficiary_id: UUID | None = None
    kind: Literal["fixed", "percent"]
    amount_kobo: int | None = Field(default=None, gt=0)
    basis_points: int | None = Field(default=None, ge=1, le=10_000)

    @model_validator(mode="after")
    def validate_shape(self):
        if self.destination == "beneficiary" and self.beneficiary_id is None:
            raise ValueError("beneficiary_id is required when destination is beneficiary")
        if self.destination == "savings" and self.beneficiary_id is not None:
            raise ValueError("beneficiary_id must be omitted when destination is savings")
        if self.kind == "fixed" and (self.amount_kobo is None or self.basis_points is not None):
            raise ValueError("fixed items require amount_kobo and must not set basis_points")
        if self.kind == "percent" and (self.basis_points is None or self.amount_kobo is not None):
            raise ValueError("percent items require basis_points and must not set amount_kobo")
        return self


class CreateSplitRuleRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    cycle_day: int = Field(default=1, ge=1, le=28)
    active: bool = True
    items: list[RuleItemInput] = Field(min_length=1)


class UpdateSplitRuleRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    cycle_day: int | None = Field(default=None, ge=1, le=28)
    active: bool | None = None
    items: list[RuleItemInput] | None = Field(default=None, min_length=1)


class PreviewSplitRequest(BaseModel):
    amount_kobo: int = Field(gt=0)
    rule_id: UUID | None = None
    items: list[RuleItemInput] | None = None


def _serialize_rule(db: Session, rule: SplitRule) -> dict:
    items = list(
        db.scalars(
            select(SplitRuleItem)
            .where(SplitRuleItem.rule_id == rule.id)
            .order_by(SplitRuleItem.position)
        )
    )
    ben_ids = {item.beneficiary_id for item in items if item.beneficiary_id is not None}
    bens: dict[UUID, Beneficiary] = {}
    if ben_ids:
        bens = {
            b.id: b
            for b in db.scalars(select(Beneficiary).where(Beneficiary.id.in_(ben_ids)))
        }
    return {
        "id": str(rule.id),
        "name": rule.name,
        "active": rule.active,
        "cycle_day": rule.cycle_day,
        "items": [
            {
                "id": str(item.id),
                "position": item.position,
                "destination": item.destination,
                "beneficiary_id": str(item.beneficiary_id) if item.beneficiary_id else None,
                "beneficiary_name": bens[item.beneficiary_id].name
                if item.beneficiary_id and item.beneficiary_id in bens
                else None,
                "kind": item.kind,
                "amount_kobo": item.amount_kobo,
                "basis_points": item.basis_points,
            }
            for item in items
        ],
    }


def _validate_items(db: Session, user_id: UUID, items_in: list[RuleItemInput]) -> list[tuple[int, RuleItemInput]]:
    normalized: list[tuple[int, RuleItemInput]] = []
    seen_positions: set[int] = set()
    ben_ids = {item.beneficiary_id for item in items_in if item.beneficiary_id is not None}
    if ben_ids:
        active_bens = set(
            db.scalars(
                select(Beneficiary.id).where(
                    Beneficiary.id.in_(ben_ids),
                    Beneficiary.user_id == user_id,
                    Beneficiary.deleted_at.is_(None),
                )
            )
        )
        missing = ben_ids - active_bens
        if missing:
            raise HTTPException(422, "One or more selected beneficiaries do not exist")

    total_bp = 0
    for idx, item in enumerate(items_in, start=1):
        pos = item.position if item.position is not None else idx
        if pos in seen_positions:
            raise HTTPException(422, "Rule item positions must be unique")
        seen_positions.add(pos)
        if item.kind == "percent" and item.basis_points is not None:
            total_bp += item.basis_points
        normalized.append((pos, item))

    if total_bp > 10_000:
        raise HTTPException(422, "Percentages cannot add up to more than 100%")
    return normalized


def _add_rule_items(db: Session, rule_id: UUID, normalized: list[tuple[int, RuleItemInput]]) -> None:
    for pos, item in normalized:
        db.add(
            SplitRuleItem(
                rule_id=rule_id,
                position=pos,
                destination=item.destination,
                beneficiary_id=item.beneficiary_id,
                kind=item.kind,
                amount_kobo=item.amount_kobo,
                basis_points=item.basis_points,
            )
        )


def _deactivate_other_rules(db: Session, user_id: UUID, except_rule_id: UUID | None = None) -> None:
    stmt = select(SplitRule).where(SplitRule.user_id == user_id, SplitRule.active.is_(True))
    if except_rule_id is not None:
        stmt = stmt.where(SplitRule.id != except_rule_id)
    for other in db.scalars(stmt):
        other.active = False


def _ensure_beneficiaries_not_deleted(db: Session, rule: SplitRule) -> None:
    """Block activation while any existing rule item points at a deleted beneficiary."""
    stale = db.scalar(
        select(SplitRuleItem.id)
        .join(Beneficiary, Beneficiary.id == SplitRuleItem.beneficiary_id)
        .where(
            SplitRuleItem.rule_id == rule.id,
            SplitRuleItem.beneficiary_id.is_not(None),
            Beneficiary.deleted_at.is_not(None),
        )
    )
    if stale is not None:
        raise HTTPException(
            422,
            "This rule references a deleted beneficiary. "
            "Edit the rule items before activating it.",
        )


@router.get("/split-rules")
def list_split_rules(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    rules = list(
        db.scalars(
            select(SplitRule)
            .where(SplitRule.user_id == user.id)
            .order_by(SplitRule.active.desc(), SplitRule.name)
        )
    )
    return {"split_rules": [_serialize_rule(db, r) for r in rules]}


@router.get("/split-rules/{rule_id}")
def get_split_rule(
    rule_id: UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    rule = db.scalar(select(SplitRule).where(SplitRule.id == rule_id, SplitRule.user_id == user.id))
    if rule is None:
        raise HTTPException(404, "Split rule not found")
    return _serialize_rule(db, rule)


@router.post("/split-rules", status_code=201)
def create_split_rule(
    body: CreateSplitRuleRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    normalized = _validate_items(db, user.id, body.items)
    if body.active:
        _deactivate_other_rules(db, user.id)

    rule = SplitRule(
        user_id=user.id,
        name=body.name.strip(),
        active=body.active,
        cycle_day=body.cycle_day,
    )
    db.add(rule)
    db.flush()
    _add_rule_items(db, rule.id, normalized)
    db.commit()
    return _serialize_rule(db, rule)


def _apply_rule_update(
    rule_id: UUID,
    body: UpdateSplitRuleRequest,
    user: User,
    db: Session,
) -> dict:
    rule = db.scalar(select(SplitRule).where(SplitRule.id == rule_id, SplitRule.user_id == user.id))
    if rule is None:
        raise HTTPException(404, "Split rule not found")

    has_runs = db.scalar(select(SplitRun.id).where(SplitRun.rule_id == rule.id)) is not None

    if body.items is not None:
        normalized = _validate_items(db, user.id, body.items)
        if has_runs:
            # Preserve executed rule & items for audit history by creating a new rule version.
            new_active = rule.active if body.active is None else body.active
            if new_active:
                _deactivate_other_rules(db, user.id)
            else:
                rule.active = False
            new_rule = SplitRule(
                user_id=user.id,
                name=body.name.strip() if body.name is not None else rule.name,
                active=new_active,
                cycle_day=body.cycle_day if body.cycle_day is not None else rule.cycle_day,
            )
            db.add(new_rule)
            db.flush()
            _add_rule_items(db, new_rule.id, normalized)
            db.commit()
            return _serialize_rule(db, new_rule)

        db.execute(delete(SplitRuleItem).where(SplitRuleItem.rule_id == rule.id))
        _add_rule_items(db, rule.id, normalized)

    if body.name is not None:
        rule.name = body.name.strip()
    if body.cycle_day is not None:
        rule.cycle_day = body.cycle_day
    if body.active is not None:
        if body.active:
            if body.items is None:
                # New items are validated by _validate_items; existing ones are not.
                _ensure_beneficiaries_not_deleted(db, rule)
            _deactivate_other_rules(db, user.id, except_rule_id=rule.id)
        rule.active = body.active

    db.commit()
    return _serialize_rule(db, rule)


@router.put("/split-rules/{rule_id}")
def replace_split_rule(
    rule_id: UUID,
    body: UpdateSplitRuleRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return _apply_rule_update(rule_id, body, user, db)


@router.patch("/split-rules/{rule_id}")
def patch_split_rule(
    rule_id: UUID,
    body: UpdateSplitRuleRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return _apply_rule_update(rule_id, body, user, db)


@router.delete("/split-rules/{rule_id}")
def delete_split_rule(
    rule_id: UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    rule = db.scalar(select(SplitRule).where(SplitRule.id == rule_id, SplitRule.user_id == user.id))
    if rule is None:
        raise HTTPException(404, "Split rule not found")
    has_runs = db.scalar(select(SplitRun.id).where(SplitRun.rule_id == rule.id)) is not None
    if has_runs:
        raise HTTPException(409, "Cannot delete a split rule with past runs; deactivate it instead")
    db.execute(delete(SplitRuleItem).where(SplitRuleItem.rule_id == rule.id))
    db.delete(rule)
    db.commit()
    return {"status": "deleted", "id": str(rule_id)}


@router.post("/split-rules/preview")
def preview_split_rule(
    body: PreviewSplitRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    calc_items: list[RuleItem] = []
    meta: dict[str, dict] = {}

    if body.items is not None:
        if not body.items:
            raise HTTPException(422, "Provide at least one rule item")
        normalized = _validate_items(db, user.id, body.items)
        for idx, (pos, item) in enumerate(normalized):
            item_id = f"draft-{idx}"
            calc_items.append(
                RuleItem(
                    id=item_id,
                    position=pos,
                    kind=item.kind,
                    amount_kobo=item.amount_kobo,
                    basis_points=item.basis_points,
                )
            )
            meta[item_id] = {
                "destination": item.destination,
                "beneficiary_id": str(item.beneficiary_id) if item.beneficiary_id else None,
            }
    else:
        if body.rule_id is not None:
            rule = db.scalar(
                select(SplitRule).where(SplitRule.id == body.rule_id, SplitRule.user_id == user.id)
            )
        else:
            rule = db.scalar(
                select(SplitRule).where(SplitRule.user_id == user.id, SplitRule.active.is_(True))
            )
        if rule is None:
            raise HTTPException(404, "Split rule not found")
        db_items = list(
            db.scalars(
                select(SplitRuleItem)
                .where(SplitRuleItem.rule_id == rule.id)
                .order_by(SplitRuleItem.position)
            )
        )
        for item in db_items:
            item_id = str(item.id)
            calc_items.append(
                RuleItem(
                    id=item_id,
                    position=item.position,
                    kind=item.kind,
                    amount_kobo=item.amount_kobo,
                    basis_points=item.basis_points,
                )
            )
            meta[item_id] = {
                "destination": item.destination,
                "beneficiary_id": str(item.beneficiary_id) if item.beneficiary_id else None,
            }

    try:
        result = calculate_split(body.amount_kobo, calc_items)
    except SplitError as exc:
        raise HTTPException(422, str(exc)) from None

    return {
        "input_kobo": body.amount_kobo,
        "allocations": [
            {
                "item_id": a.item_id,
                "amount_kobo": a.amount_kobo,
                **meta[a.item_id],
            }
            for a in result.allocations
        ],
        "unallocated_kobo": result.unallocated_kobo,
    }
