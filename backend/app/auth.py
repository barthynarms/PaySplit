"""Verify Supabase access tokens and map them to a local User row.

Supabase projects sign tokens either with asymmetric keys (ES256/RS256, verified with the
public keys published at <project>/auth/v1/.well-known/jwks.json) or, on older projects,
with a shared secret (HS256). We support both.
"""
from functools import lru_cache
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWKClient
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.models import User

ASYMMETRIC_ALGS = ("ES256", "RS256", "EdDSA")
bearer = HTTPBearer(auto_error=False)


class AuthError(Exception):
    pass


def _issuer() -> str | None:
    url = settings.supabase_url.strip().rstrip("/")
    return f"{url}/auth/v1" if url else None


@lru_cache(maxsize=1)
def _jwks() -> PyJWKClient:
    issuer = _issuer()
    if issuer is None:
        raise AuthError("SUPABASE_URL is not configured")
    return PyJWKClient(f"{issuer}/.well-known/jwks.json")


def decode_token(token: str) -> dict:
    try:
        alg = jwt.get_unverified_header(token).get("alg")
        if alg == "HS256":
            if not settings.supabase_jwt_secret:
                raise AuthError("HS256 tokens are not enabled")
            key, algorithms = settings.supabase_jwt_secret, ["HS256"]
        elif alg in ASYMMETRIC_ALGS:
            key, algorithms = _jwks().get_signing_key_from_jwt(token).key, [alg]
        else:
            raise AuthError("unsupported token algorithm")
        return jwt.decode(
            token,
            key,
            algorithms=algorithms,
            audience="authenticated",
            issuer=_issuer(),
            options={"require": ["exp", "sub"]},
        )
    except jwt.PyJWTError as exc:
        raise AuthError("invalid token") from exc


def _unauthorized(detail: str = "Not authenticated") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    if creds is None:
        raise _unauthorized()
    try:
        claims = decode_token(creds.credentials)
        user_id = UUID(str(claims["sub"]))
    except (AuthError, ValueError, KeyError):
        raise _unauthorized("Invalid or expired token") from None

    user = db.get(User, user_id)
    if user is None:
        email = claims.get("email")
        if not email:
            raise _unauthorized("Token has no email")
        meta = claims.get("user_metadata") or {}
        user = User(id=user_id, email=email, full_name=meta.get("full_name"))
        db.add(user)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            user = db.get(User, user_id)
            if user is None:
                raise HTTPException(status.HTTP_409_CONFLICT, "Account conflict") from None
    return user
