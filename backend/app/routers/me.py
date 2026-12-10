from fastapi import APIRouter, Depends

from app.auth import get_current_user
from app.models import User

router = APIRouter(tags=["me"])


@router.get("/me")
def me(user: User = Depends(get_current_user)) -> dict:
    return {
        "id": str(user.id),
        "email": user.email,
        "full_name": user.full_name,
        "kyc_status": user.kyc_status,
    }
