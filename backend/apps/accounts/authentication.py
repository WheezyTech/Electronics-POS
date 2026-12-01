import uuid

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.authentication import JWTAuthentication
from django.utils import timezone

from .models import Device, UserSession
from .security import verify_request_device_proof


def get_active_device(sync_id):
    if not sync_id:
        raise AuthenticationFailed("Token is not bound to a device.")

    try:
        device_id = uuid.UUID(str(sync_id))
        device = Device.objects.only(
            "id",
            "is_active",
            "public_key",
            "proof_nonce_cleanup_at",
        ).get(sync_id=device_id)
    except (ValueError, TypeError, DjangoValidationError, Device.DoesNotExist):
        raise AuthenticationFailed("Device identity is invalid or unknown.")

    if not device.is_active:
        raise AuthenticationFailed("This device has been deactivated.")

    return device


class DeviceJWTAuthentication(JWTAuthentication):
    def get_user(self, validated_token):
        user = super().get_user(validated_token)
        get_active_device(validated_token.get("device_sync_id"))
        return user

    def authenticate(self, request):
        authenticated = super().authenticate(request)
        if authenticated is None:
            return None

        user, validated_token = authenticated
        device = get_active_device(validated_token.get("device_sync_id"))
        if not device.public_key:
            raise AuthenticationFailed(
                "This device must sign in again to complete secure enrollment."
            )
        verify_request_device_proof(request, device)

        try:
            session = UserSession.objects.get(
                pk=validated_token.get("session_id"),
                user=user,
                device=device,
                revoked_at__isnull=True,
                expires_at__gt=timezone.now(),
            )
        except (UserSession.DoesNotExist, TypeError, ValueError) as exc:
            raise AuthenticationFailed(
                "This session is revoked or expired. Sign in again."
            ) from exc
        session.save(update_fields=["last_seen_at"])
        return authenticated
