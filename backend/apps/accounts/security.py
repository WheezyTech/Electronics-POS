import base64
import hashlib
import hmac
import ipaddress
import time
import uuid
from datetime import timedelta

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, utils
from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.tokens import RefreshToken

from .models import (
    Device,
    DeviceProofNonce,
    LoginRateLimit,
    SecurityEvent,
    UserSession,
)


def request_ip(request):
    value = request.META.get("REMOTE_ADDR")
    if not value:
        return None
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        return None


def record_security_event(
    *,
    event_type,
    request=None,
    user=None,
    severity=SecurityEvent.Severity.INFO,
    status_code=None,
    details=None,
):
    path = request.path[:500] if request else ""
    method = request.method[:10] if request else ""
    user_agent = request.META.get("HTTP_USER_AGENT", "")[:255] if request else ""
    username = (
        getattr(user, "username", "")
        if user
        else getattr(request, "security_username", "")
    )
    return SecurityEvent.objects.create(
        event_type=event_type,
        severity=severity,
        user=user,
        username=username,
        ip_address=request_ip(request) if request else None,
        user_agent=user_agent,
        path=path,
        method=method,
        status_code=status_code,
        details=details or {},
    )


def _decode_b64(value):
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def _verify_device_signature(public_key_value, message, signature_value):
    try:
        public_key = serialization.load_der_public_key(_decode_b64(public_key_value))
        if (
            not isinstance(public_key, ec.EllipticCurvePublicKey)
            or public_key.curve.name != "secp256r1"
        ):
            raise ValueError("Unsupported device key.")
        signature = _decode_b64(signature_value)
        if len(signature) != 64:
            raise ValueError("Invalid device signature.")
        der_signature = utils.encode_dss_signature(
            int.from_bytes(signature[:32], "big"),
            int.from_bytes(signature[32:], "big"),
        )
        public_key.verify(
            der_signature,
            message.encode("utf-8"),
            ec.ECDSA(hashes.SHA256()),
        )
    except (ValueError, TypeError, InvalidSignature) as exc:
        raise AuthenticationFailed("Device proof is invalid.") from exc


def validate_login_device(data, user):
    sync_id = data["device_sync_id"]
    timestamp = str(data["device_timestamp"])
    nonce = str(data["device_nonce"])
    public_key = data["device_public_key"]
    try:
        timestamp_value = int(timestamp)
        nonce_value = uuid.UUID(nonce)
    except (TypeError, ValueError) as exc:
        raise AuthenticationFailed("Device proof is invalid.") from exc
    if abs(int(time.time()) - timestamp_value) > 60:
        raise AuthenticationFailed("Device proof has expired. Try signing in again.")

    canonical = (
        f"LOGIN\n{data['username'].strip()}\n{sync_id}\n"
        f"{timestamp}\n{nonce}"
    )
    _verify_device_signature(public_key, canonical, data["device_proof"])

    with transaction.atomic():
        device = Device.objects.select_for_update().filter(sync_id=sync_id).first()
        if device and not device.is_active:
            raise AuthenticationFailed("This device has been deactivated.")
        if device and device.public_key and not hmac.compare_digest(
            device.public_key,
            public_key,
        ):
            raise AuthenticationFailed(
                "This device identity is already bound to another device key."
            )
        if device is None:
            device = Device.objects.create(
                sync_id=sync_id,
                name=data["device_name"],
                platform=data["device_platform"],
                registered_by=user,
                public_key=public_key,
                last_seen_at=timezone.now(),
            )
        else:
            updates = []
            if not device.public_key:
                device.public_key = public_key
                updates.append("public_key")
            if device.registered_by_id is None:
                device.registered_by = user
                updates.append("registered_by")
            device.last_seen_at = timezone.now()
            updates.append("last_seen_at")
            device.save(update_fields=updates)
        try:
            DeviceProofNonce.objects.create(device=device, nonce=nonce_value)
        except IntegrityError as exc:
            raise AuthenticationFailed("Device proof has already been used.") from exc
    return device


def verify_request_device_proof(request, device):
    timestamp = request.META.get("HTTP_X_DEVICE_TIMESTAMP", "")
    nonce_value = request.META.get("HTTP_X_DEVICE_NONCE", "")
    signature = request.META.get("HTTP_X_DEVICE_PROOF", "")
    try:
        timestamp_value = int(timestamp)
        nonce = uuid.UUID(nonce_value)
    except (TypeError, ValueError) as exc:
        raise AuthenticationFailed("A valid device proof is required.") from exc
    now = timezone.now()
    if abs(int(now.timestamp()) - timestamp_value) > 60:
        raise AuthenticationFailed("Device proof has expired. Retry the request.")

    canonical = (
        f"{request.method.upper()}\n{request.path}\n"
        f"{timestamp}\n{nonce}"
    )
    _verify_device_signature(device.public_key, canonical, signature)

    try:
        with transaction.atomic():
            DeviceProofNonce.objects.create(device=device, nonce=nonce)
    except IntegrityError as exc:
        raise AuthenticationFailed("Device proof has already been used.") from exc

    if (
        device.proof_nonce_cleanup_at is None
        or device.proof_nonce_cleanup_at < now - timedelta(minutes=1)
    ):
        DeviceProofNonce.objects.filter(
            device=device,
            created_at__lt=now - timedelta(minutes=5),
        ).delete()
        Device.objects.filter(pk=device.pk).update(proof_nonce_cleanup_at=now)


def issue_user_tokens(*, user, device, request):
    refresh = RefreshToken.for_user(user)
    session_id = uuid.uuid4()
    refresh["username"] = user.username
    refresh["email"] = user.email
    refresh["role"] = user.role
    refresh["device_sync_id"] = str(device.sync_id)
    refresh["session_id"] = str(session_id)
    session = UserSession.objects.create(
        id=session_id,
        user=user,
        device=device,
        refresh_jti=refresh["jti"],
        expires_at=timezone.now() + settings.SIMPLE_JWT["REFRESH_TOKEN_LIFETIME"],
        ip_address=request_ip(request),
        user_agent=request.META.get("HTTP_USER_AGENT", "")[:255],
    )
    access = refresh.access_token
    data = {
        "access": str(access),
        "refresh": str(refresh),
        "device": {
            "sync_id": str(device.sync_id),
            "name": device.name,
            "platform": device.platform,
        },
        "session_id": str(session.id),
    }
    return data, session


def login_limit_key(kind, value):
    digest = hashlib.sha256(f"{kind}:{value}".encode("utf-8")).hexdigest()
    return digest


def login_is_blocked(username, ip):
    now = timezone.now()
    keys = [
        login_limit_key("account-ip", f"{username.casefold()}:{ip or 'unknown'}"),
        login_limit_key("ip", ip or "unknown"),
    ]
    for key in keys:
        limit = LoginRateLimit.objects.filter(key=key).first()
        if limit and limit.blocked_until and limit.blocked_until > now:
            return True
    return False


def record_login_failure(username, ip):
    now = timezone.now()
    limits = [
        (
            login_limit_key("account-ip", f"{username.casefold()}:{ip or 'unknown'}"),
            5,
        ),
        (login_limit_key("ip", ip or "unknown"), 20),
    ]
    with transaction.atomic():
        for key, threshold in limits:
            limit, _ = LoginRateLimit.objects.select_for_update().get_or_create(
                key=key,
                defaults={"window_started_at": now},
            )
            if limit.window_started_at <= now - timedelta(minutes=15):
                limit.window_started_at = now
                limit.attempts = 0
                limit.blocked_until = None
            limit.attempts += 1
            if limit.attempts >= threshold:
                limit.blocked_until = now + timedelta(minutes=15)
            limit.save(update_fields=[
                "window_started_at",
                "attempts",
                "blocked_until",
                "updated_at",
            ])


def clear_login_failures(username, ip):
    LoginRateLimit.objects.filter(key__in=[
        login_limit_key("account-ip", f"{username.casefold()}:{ip or 'unknown'}"),
        login_limit_key("ip", ip or "unknown"),
    ]).delete()
