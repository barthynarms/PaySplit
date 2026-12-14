
import logging
from dataclasses import dataclass

import httpx

from app.config import settings


logger = logging.getLogger(__name__)


class DojahError(RuntimeError):
    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class LivenessResult:
    passed: bool
    probability: float


@dataclass(frozen=True)
class FaceMatchResult:
    match: bool
    confidence: float


class DojahClient:
    """Thin wrapper over Dojah. The secret key is sent as-is (no 'Bearer')."""

    def __init__(
        self,
        *,
        app_id: str | None = None,
        secret_key: str | None = None,
        base_url: str | None = None,
        transport=None,
    ):
        self._app_id = settings.dojah_app_id if app_id is None else app_id
        self._secret = settings.dojah_secret_key if secret_key is None else secret_key
        self._base = (base_url or settings.dojah_base_url).rstrip("/")
        self._transport = transport

    def _post(self, path: str, payload: dict) -> dict:
        if not (self._app_id and self._secret):
            logger.error("Dojah credentials are not configured.")
            raise DojahError("Dojah credentials are not configured")

        try:
            with httpx.Client(
                base_url=self._base,
                timeout=30,
                transport=self._transport,
            ) as client:
                resp = client.post(
                    path,
                    json=payload,
                    headers={
                        "Authorization": self._secret,
                        "AppId": self._app_id,
                    },
                )
        except httpx.HTTPError as exc:
            logger.warning(
                "Dojah connection failed: path=%s error_type=%s",
                path,
                type(exc).__name__,
            )
            raise DojahError("Could not reach Dojah") from exc

        if resp.status_code != 200:
            logger.warning(
                "Dojah rejected request: path=%s status_code=%s",
                path,
                resp.status_code,
            )
            raise DojahError(
                f"Dojah returned HTTP {resp.status_code}",
                resp.status_code,
            )

        try:
            return resp.json()
        except ValueError:
            logger.warning("Dojah returned invalid JSON: path=%s", path)
            raise DojahError("Dojah returned an invalid response") from None

    def check_liveness(self, image_b64: str) -> LivenessResult:
        entity = self._post(
            "/api/v1/ml/liveness",
            {"image": image_b64},
        ).get("entity") or {}

        face = entity.get("face") or {}
        live = entity.get("liveness") or {}

        probability = float(live.get("liveness_probability") or 0)

        passed = (
            face.get("face_detected") is True
            and not face.get("multiface_detected")
            and live.get("liveness_check") is True
            and probability > 50
        )

        logger.info(
            "Dojah liveness result: passed=%s probability=%s",
            passed,
            probability,
        )

        return LivenessResult(
            passed=passed,
            probability=probability,
        )

    def verify_selfie(
        self,
        id_type: str,
        id_number: str,
        image_b64: str,
    ) -> FaceMatchResult:
        if id_type == "NIN":
            path, key = "/api/v1/kyc/nin/verify", "nin"
        elif id_type == "BVN":
            path, key = "/api/v1/kyc/bvn/verify", "bvn"
        else:
            raise DojahError(f"Unsupported ID type: {id_type}")

        entity = self._post(
            path,
            {
                key: id_number,
                "selfie_image": image_b64,
            },
        ).get("entity") or {}

        verification = entity.get("selfie_verification") or {}

        result = FaceMatchResult(
            match=verification.get("match") is True,
            confidence=float(verification.get("confidence_value") or 0),
        )

        logger.info(
            "Dojah NIN/BVN face verification result: id_type=%s match=%s confidence=%s",
            id_type,
            result.match,
            result.confidence,
        )

        return result
