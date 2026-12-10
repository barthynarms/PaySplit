from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.db import get_db
from app.models import User

router = APIRouter(tags=["me"])


class UpdateProfileRequest(BaseModel):
    full_name: str = Field(min_length=1, max_length=200)


def _user_view(user: User) -> dict:
    return {
        "id": str(user.id),
        "email": user.email,
        "full_name": user.full_name,
        "kyc_status": user.kyc_status,
    }


@router.get("/me")
def me(user: User = Depends(get_current_user)) -> dict:
    return _user_view(user)


@router.patch("/me")
def update_me(
    body: UpdateProfileRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    user.full_name = body.full_name.strip()
    db.commit()
    db.refresh(user)
    return _user_view(user)
