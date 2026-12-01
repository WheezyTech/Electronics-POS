import logging

from django.db import DatabaseError

from .models import SecurityEvent
from .security import record_security_event

logger = logging.getLogger(__name__)


class SecurityEventMiddleware:
    sensitive_prefixes = (
        "/api/sales/",
        "/api/inventory/",
        "/api/gas/",
        "/api/purchases/",
        "/api/auth/users/",
        "/api/auth/devices/",
        "/api/auth/offline-authorizations/",
    )
    sensitive_methods = {"POST", "PUT", "PATCH", "DELETE"}

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        path = request.path
        method = request.method.upper()
        status_code = response.status_code
        event_type = None
        severity = SecurityEvent.Severity.INFO
        details = {}

        if path == "/api/auth/login/":
            if status_code == 200:
                response_data = getattr(response, "data", None)
                event_type = (
                    "MFA_CHALLENGE"
                    if isinstance(response_data, dict)
                    and response_data.get("mfa_required")
                    else "LOGIN_SUCCESS"
                )
            else:
                event_type = "LOGIN_FAILED"
                severity = SecurityEvent.Severity.WARNING
        elif path == "/api/auth/mfa/verify/":
            event_type = "MFA_SUCCESS" if status_code == 200 else "MFA_FAILED"
            if status_code != 200:
                severity = SecurityEvent.Severity.WARNING
        elif status_code in (401, 403):
            event_type = "ACCESS_DENIED"
            severity = SecurityEvent.Severity.WARNING
        elif (
            method in self.sensitive_methods
            and path.startswith(self.sensitive_prefixes)
            and not path.startswith("/api/auth/security/")
        ):
            event_type = "SENSITIVE_ACTION"
            details = {"result": "success" if status_code < 400 else "failed"}
            if status_code >= 400:
                severity = SecurityEvent.Severity.WARNING

        if event_type:
            user = getattr(request, "user", None)
            if not getattr(user, "is_authenticated", False):
                user = None
            try:
                record_security_event(
                    event_type=event_type,
                    request=request,
                    user=user,
                    severity=severity,
                    status_code=status_code,
                    details=details,
                )
            except DatabaseError:
                logger.exception(
                    "Could not persist security event type=%s path=%s",
                    event_type,
                    path,
                )
        return response
