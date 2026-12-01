import json
import base64
import time
import uuid
from datetime import timedelta
from urllib.parse import parse_qs, urlparse
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ImproperlyConfigured
from django.contrib.auth.tokens import default_token_generator
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, utils

from .serializers import CustomTokenObtainPairSerializer
from .models import Device, LoginRateLimit, OfflineAuthorization, UserSession
from .email_tokens import email_verification_token, send_password_reset
from .phone_verification import (
    normalize_kenyan_phone,
    hash_phone_otp,
)

User = get_user_model()


def _b64url(value):
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def _device_login_data(user, password, sync_id, name, platform, private_key):
    timestamp = str(int(time.time()))
    nonce = str(uuid.uuid4())
    public_key = private_key.public_key().public_bytes(
        serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    canonical = (
        f"LOGIN\n{user.username}\n{sync_id}\n"
        f"{timestamp}\n{nonce}"
    )
    der_signature = private_key.sign(
        canonical.encode("utf-8"),
        ec.ECDSA(hashes.SHA256()),
    )
    r, s = utils.decode_dss_signature(der_signature)
    signature = r.to_bytes(32, "big") + s.to_bytes(32, "big")
    return {
        "username": user.username,
        "password": password,
        "device_sync_id": str(sync_id),
        "device_name": name,
        "device_platform": platform,
        "device_public_key": _b64url(public_key),
        "device_timestamp": timestamp,
        "device_nonce": nonce,
        "device_proof": _b64url(signature),
    }


def _device_request_headers(private_key, method, path):
    timestamp = str(int(time.time()))
    nonce = str(uuid.uuid4())
    canonical = f"{method.upper()}\n{path}\n{timestamp}\n{nonce}"
    der_signature = private_key.sign(
        canonical.encode("utf-8"),
        ec.ECDSA(hashes.SHA256()),
    )
    r, s = utils.decode_dss_signature(der_signature)
    signature = _b64url(r.to_bytes(32, "big") + s.to_bytes(32, "big"))
    return {
        "HTTP_X_DEVICE_TIMESTAMP": timestamp,
        "HTTP_X_DEVICE_NONCE": nonce,
        "HTTP_X_DEVICE_PROOF": signature,
    }


@override_settings(STORAGES={
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
    },
})
class EmailVerificationAdminTests(TestCase):
    def test_selected_user_displays_email_verification_status(self):
        admin_user = User.objects.create_superuser(
            username="admin",
            email="admin@example.com",
            password="SecureAdminPassword123!",
        )
        selected_user = User.objects.create_user(
            username="verified-user",
            email="verified@example.com",
            password="SecureUserPassword123!",
            email_verified=True,
        )
        self.client.force_login(admin_user)

        response = self.client.get(
            reverse("admin:accounts_user_change", args=[selected_user.pk])
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Email Verification")
        self.assertIn(
            "email_verified",
            response.context["adminform"].readonly_fields,
        )


class CustomTokenObtainPairSerializerTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="cashier",
            email="cashier@example.com",
            password="SecurePassword123!",
            role=User.Role.CASHIER,
        )
        self.device_sync_id = uuid.uuid4()
        self.private_key = ec.generate_private_key(ec.SECP256R1())
        self.device_fields = _device_login_data(
            self.user,
            "SecurePassword123!",
            self.device_sync_id,
            "Test device",
            Device.Platform.DESKTOP,
            self.private_key,
        )
        self.request = RequestFactory().post("/", REMOTE_ADDR="127.0.0.1")

    def test_authenticates_with_username(self):
        serializer = CustomTokenObtainPairSerializer(data={
            "username": "cashier",
            "password": "SecurePassword123!",
            **self.device_fields,
        }, context={"request": self.request})

        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(
            serializer.validated_data["user"]["id"],
            self.user.id,
        )
        access = AccessToken(serializer.validated_data["access"])
        self.assertEqual(
            access["device_sync_id"],
            str(self.device_sync_id),
        )
        self.assertIn(access["exp"] - access["iat"], (899, 900))
        self.assertEqual(
            serializer.validated_data["device"]["sync_id"],
            str(self.device_sync_id),
        )

    def test_rejects_email_as_login(self):
        serializer = CustomTokenObtainPairSerializer(data={
            "email": "cashier@example.com",
            "password": "SecurePassword123!",
            **{
                key: value
                for key, value in self.device_fields.items()
                if key != "username"
            },
        }, context={"request": self.request})

        self.assertFalse(serializer.is_valid())
        self.assertIn("username", serializer.errors)

    def test_rejects_login_from_deactivated_device(self):
        Device.objects.create(
            sync_id=self.device_sync_id,
            name="Test device",
            platform=Device.Platform.DESKTOP,
            is_active=False,
        )
        serializer = CustomTokenObtainPairSerializer(data={
            "username": "cashier",
            "password": "SecurePassword123!",
            **self.device_fields,
        })

        self.assertFalse(serializer.is_valid())
        self.assertIn("non_field_errors", serializer.errors)


class AdministratorModelPermissionTests(TestCase):
    def test_administrator_role_has_all_model_permissions(self):
        admin = User.objects.create_user(
            username="permission-admin",
            email="permission-admin@example.com",
            password="SecurePassword123!",
            role=User.Role.ADMINISTRATOR,
            is_staff=True,
        )

        self.assertTrue(admin.has_perm("sales.change_sale"))
        self.assertTrue(admin.has_perm("sales.delete_salereturn"))
        self.assertTrue(admin.has_module_perms("inventory"))

    def test_other_roles_do_not_receive_administrator_permissions(self):
        cashier = User.objects.create_user(
            username="permission-cashier",
            email="permission-cashier@example.com",
            password="SecurePassword123!",
            role=User.Role.CASHIER,
        )

        self.assertFalse(cashier.has_perm("sales.change_sale"))
        self.assertFalse(cashier.has_module_perms("inventory"))


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    FRONTEND_URL="https://pos.example.test",
)
class StoreManagerUserManagementTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.manager = User.objects.create_user(
            username="manager",
            email="manager@example.com",
            password="Secure-manager-password-928!",
            role=User.Role.STORE_MANAGER,
        )
        self.client.force_authenticate(user=self.manager)

    def test_manager_can_register_cashier(self):
        response = self.client.post(
            reverse("users-list"),
            {
                "username": "new-cashier",
                "email": "cashier@example.com",
                "password": "Secure-cashier-password-928!",
                "role": User.Role.CASHIER,
            },
        )

        self.assertEqual(response.status_code, 201)
        self.assertFalse(response.data["email_verification_sent"])
        self.assertIn("RESEND_API_KEY", response.data["email_verification_error"])
        cashier = User.objects.get(username="new-cashier")
        self.assertEqual(cashier.role, User.Role.CASHIER)
        self.assertFalse(cashier.is_staff)
        self.assertTrue(cashier.check_password("Secure-cashier-password-928!"))
        self.assertFalse(cashier.email_verified)

    @patch("apps.accounts.views.send_email_verification")
    def test_manager_registration_reports_successful_email_delivery(self, send_email):
        response = self.client.post(
            reverse("users-list"),
            {
                "username": "email-cashier",
                "email": "email-cashier@example.com",
                "password": "Secure-cashier-password-928!",
                "role": User.Role.CASHIER,
            },
        )

        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.data["email_verification_sent"])
        send_email.assert_called_once()

    def test_manager_can_register_accountants_and_auditors(self):
        for role, username in (
            (User.Role.ACCOUNTANT, "new-accountant"),
            (User.Role.AUDITOR, "new-auditor"),
        ):
            with self.subTest(role=role):
                response = self.client.post(
                    reverse("users-list"),
                    {
                        "username": username,
                        "email": f"{username}@example.com",
                        "password": "Secure-role-password-928!",
                        "role": role,
                    },
                )
                self.assertEqual(response.status_code, 201)
                self.assertEqual(User.objects.get(username=username).role, role)

    def test_manager_cannot_register_privileged_role(self):
        response = self.client.post(
            reverse("users-list"),
            {
                "username": "new-manager",
                "email": "new-manager@example.com",
                "password": "Secure-new-manager-password-928!",
                "role": User.Role.STORE_MANAGER,
            },
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(User.objects.filter(username="new-manager").exists())

        response = self.client.post(
            reverse("users-list"),
            {
                "username": "new-admin",
                "email": "new-admin@example.com",
                "password": "Secure-new-admin-password-928!",
                "role": User.Role.ADMINISTRATOR,
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(User.objects.filter(username="new-admin").exists())

    def test_manager_list_includes_only_roles_they_can_create(self):
        for role in (
            User.Role.CASHIER,
            User.Role.ACCOUNTANT,
            User.Role.AUDITOR,
            User.Role.ADMINISTRATOR,
        ):
            User.objects.create_user(
                username=role.lower(),
                email=f"{role.lower()}@example.com",
                password="Secure-list-password-928!",
                role=role,
            )

        response = self.client.get(reverse("users-list"))

        self.assertEqual(response.status_code, 200)
        self.assertCountEqual(
            [user["role"] for user in response.data],
            [
                User.Role.CASHIER,
                User.Role.ACCOUNTANT,
                User.Role.AUDITOR,
            ],
        )

    def test_manager_cannot_update_cashier(self):
        cashier = User.objects.create_user(
            username="cashier",
            email="cashier@example.com",
            password="Secure-cashier-password-928!",
            role=User.Role.CASHIER,
        )

        response = self.client.patch(
            reverse("users-detail", args=[cashier.pk]),
            {"first_name": "Updated"},
        )

        self.assertEqual(response.status_code, 403)

    def test_manager_and_cashier_can_load_their_own_profile(self):
        cashier = User.objects.create_user(
            username="cashier",
            email="cashier@example.com",
            password="Secure-cashier-password-928!",
            role=User.Role.CASHIER,
        )

        for user in (self.manager, cashier):
            with self.subTest(role=user.role):
                self.client.force_authenticate(user=user)
                response = self.client.get(reverse("users-me"))

                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.data["role"], user.role)


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    FRONTEND_URL="https://pos.example.test",
)
class AccountEmailTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            username="reset-cashier",
            email="reset-cashier@example.com",
            password="Secure-original-password-928!",
            role=User.Role.CASHIER,
        )

    @patch("apps.accounts.email_tokens._send_resend_email")
    def test_existing_users_can_request_a_verification_link(self, send_email):
        response = self.client.post(
            reverse("email-verification-request"),
            {"email": self.user.email},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(send_email.call_count, 1)
        self.assertIn("verify-email", send_email.call_args.args[1])
        html_message = send_email.call_args.kwargs["html_message"]
        self.assertIn("ELECTRONICS POS", html_message)
        self.assertIn("Verify my email", html_message)
        self.user.refresh_from_db()
        self.assertIn(self.user.email_verification_otp, html_message)

    @patch(
        "apps.accounts.views.send_email_verification",
        side_effect=ImproperlyConfigured("RESEND_API_KEY is missing."),
    )
    def test_verification_request_reports_resend_configuration_failure(
        self, send_email
    ):
        response = self.client.post(
            reverse("email-verification-request"),
            {"email": self.user.email},
        )

        self.assertEqual(response.status_code, 503)
        self.assertIn("try again later", response.data["detail"])
        send_email.assert_called_once_with(self.user)

    @patch("apps.accounts.email_tokens._send_resend_email")
    def test_password_reset_is_sent_only_to_verified_email(self, send_email):
        response = self.client.post(
            reverse("password-reset"),
            {"email": self.user.email},
        )
        self.assertEqual(response.status_code, 200)
        send_email.assert_not_called()

        self.user.email_verified = True
        self.user.save(update_fields=["email_verified"])
        response = self.client.post(
            reverse("password-reset"),
            {"email": self.user.email},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(send_email.call_count, 1)
        html_message = send_email.call_args.kwargs["html_message"]
        self.assertIn("Reset your password", html_message)
        self.assertIn("Reset my password", html_message)
        link = next(
            line for line in send_email.call_args.args[1].splitlines()
            if line.startswith("https://")
        )
        query = parse_qs(urlparse(link).query)
        confirm_response = self.client.post(
            reverse("password-reset-confirm"),
            {
                "uid": query["uid"][0],
                "token": query["token"][0],
                "password": "New-Reset-Password-92847!",
            },
        )

        self.assertEqual(confirm_response.status_code, 200)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("New-Reset-Password-92847!"))

    @override_settings(
        RESEND_API_KEY="re_test_api_key",
        DEFAULT_FROM_EMAIL="Electronics POS <noreply@example.test>",
    )
    @patch("apps.accounts.email_tokens.urlopen")
    def test_password_reset_resend_request_uses_descriptive_user_agent(
        self, urlopen
    ):
        urlopen.return_value.__enter__.return_value.read.return_value = (
            b'{"id":"email-id"}'
        )

        send_password_reset(self.user)

        request = urlopen.call_args.args[0]
        self.assertEqual(
            request.get_header("User-agent"),
            "ElectronicsPOS/1.0",
        )
        payload = json.loads(request.data)
        self.assertIn("<html", payload["html"])
        self.assertIn("Reset my password", payload["html"])
        self.assertIn("Reset your password", payload["text"])

    @patch(
        "apps.accounts.views.send_password_reset",
        side_effect=RuntimeError("Resend email delivery failed."),
    )
    def test_password_reset_email_delivery_failure_returns_service_unavailable(
        self, send_password_reset
    ):
        self.user.email_verified = True
        self.user.save(update_fields=["email_verified"])

        response = self.client.post(
            reverse("password-reset"),
            {"email": self.user.email},
        )

        self.assertEqual(response.status_code, 503)
        self.assertEqual(
            response.data["detail"],
            "We could not send the password reset email right now. "
            "Please try again later.",
        )
        send_password_reset.assert_called_once_with(self.user)

    def test_email_verification_requires_valid_token(self):
        uid = urlsafe_base64_encode(force_bytes(self.user.pk))
        token = email_verification_token.make_token(self.user)
        response = self.client.post(
            reverse("email-verification"),
            {"uid": uid, "token": "invalid"},
        )
        self.assertEqual(response.status_code, 400)
        self.user.refresh_from_db()
        self.assertFalse(self.user.email_verified)

        response = self.client.post(
            reverse("email-verification"),
            {"uid": uid, "token": token},
        )
        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertTrue(self.user.email_verified)

    @patch("apps.accounts.email_tokens._send_resend_email")
    def test_email_verification_accepts_valid_otp(self, send_email):
        self.client.post(
            reverse("email-verification-request"),
            {"email": self.user.email},
        )
        self.user.refresh_from_db()

        response = self.client.post(
            reverse("email-verification-otp"),
            {"email": self.user.email, "otp": self.user.email_verification_otp},
        )

        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertTrue(self.user.email_verified)
        self.assertEqual(self.user.email_verification_otp, "")


@override_settings(PHONE_VERIFICATION_ENABLED=True)
class PhoneVerificationTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            username="phone-user",
            email="phone-user@example.com",
            phone_number="0712345678",
            password="Secure-phone-password-928!",
            role=User.Role.CASHIER,
        )
        self.client.force_authenticate(user=self.user)

    def test_normalizes_kenyan_phone_numbers(self):
        self.assertEqual(
            normalize_kenyan_phone("0712345678"),
            "+254712345678",
        )
        self.assertEqual(
            normalize_kenyan_phone("+254712345678"),
            "+254712345678",
        )
        self.assertEqual(
            normalize_kenyan_phone("712345678"),
            "+254712345678",
        )

    def test_valid_phone_otp_is_hashed_and_marks_verified(self):
        otp = "123456"
        self.user.phone_verification_otp_hash = hash_phone_otp(otp)
        self.user.phone_verification_otp_expires_at = (
            timezone.now() + timedelta(minutes=5)
        )
        self.user.save(update_fields=[
            "phone_verification_otp_hash",
            "phone_verification_otp_expires_at",
        ])

        response = self.client.post(
            reverse("phone-verification-verify"),
            {"otp": otp},
        )

        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertTrue(self.user.phone_verified)
        self.assertEqual(self.user.phone_verification_otp_hash, "")

    def test_expired_phone_otp_is_rejected(self):
        self.user.phone_verification_otp_hash = hash_phone_otp("123456")
        self.user.phone_verification_otp_expires_at = (
            timezone.now() - timedelta(seconds=1)
        )
        self.user.save(update_fields=[
            "phone_verification_otp_hash",
            "phone_verification_otp_expires_at",
        ])

        response = self.client.post(
            reverse("phone-verification-verify"),
            {"otp": "123456"},
        )

        self.assertEqual(response.status_code, 400)
        self.user.refresh_from_db()
        self.assertFalse(self.user.phone_verified)

    def test_five_incorrect_phone_attempts_are_limited(self):
        self.user.phone_verification_otp_hash = hash_phone_otp("123456")
        self.user.phone_verification_otp_expires_at = (
            timezone.now() + timedelta(minutes=5)
        )
        self.user.phone_verification_attempts = 4
        self.user.save(update_fields=[
            "phone_verification_otp_hash",
            "phone_verification_otp_expires_at",
            "phone_verification_attempts",
        ])

        response = self.client.post(
            reverse("phone-verification-verify"),
            {"otp": "654321"},
        )

        self.assertEqual(response.status_code, 400)
        self.user.refresh_from_db()
        self.assertFalse(self.user.phone_verified)
        self.assertEqual(self.user.phone_verification_attempts, 5)


@override_settings(PHONE_VERIFICATION_ENABLED=False)
class DisabledPhoneVerificationTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            username="disabled-phone-user",
            email="disabled-phone@example.com",
            phone_number="0712345678",
            password="Secure-disabled-phone-928!",
            role=User.Role.CASHIER,
        )
        self.client.force_authenticate(user=self.user)

    def test_phone_send_is_disabled(self):
        response = self.client.post(
            reverse("phone-verification-send"),
        )
        self.assertEqual(response.status_code, 503)

    def test_phone_verify_is_disabled(self):
        response = self.client.post(
            reverse("phone-verification-verify"),
            {"otp": "123456"},
        )
        self.assertEqual(response.status_code, 503)


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    FRONTEND_URL="https://pos.example.test",
)
class AdministratorUserManagementTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = User.objects.create_user(
            username="user-admin",
            email="user-admin@example.com",
            password="Secure-user-admin-password-928!",
            role=User.Role.ADMINISTRATOR,
        )
        self.client.force_authenticate(user=self.admin)

    @patch("apps.accounts.views.send_email_verification")
    def test_administrator_can_register_manager(self, send_email):
        response = self.client.post(
            reverse("users-list"),
            {
                "username": "new-manager",
                "email": "new-manager@example.com",
                "password": "Secure-new-manager-password-928!",
                "role": User.Role.STORE_MANAGER,
            },
        )

        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.data["email_verification_sent"])
        self.assertEqual(
            User.objects.get(username="new-manager").role,
            User.Role.STORE_MANAGER,
        )
        send_email.assert_called_once()


class AccountantAuditorAccessTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_accountant_and_auditor_can_read_sales_but_cannot_create_them(self):
        for role in (User.Role.ACCOUNTANT, User.Role.AUDITOR):
            user = User.objects.create_user(
                username=role.lower(),
                email=f"{role.lower()}@example.com",
                password="Secure-readonly-password-928!",
                role=role,
            )
            self.client.force_authenticate(user=user)
            with self.subTest(role=role):
                read_response = self.client.get(reverse("sales-list"))
                create_response = self.client.post(reverse("sales-list"), {})
                self.assertEqual(read_response.status_code, 200)
                self.assertEqual(create_response.status_code, 403)


class DeviceManagementTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.cashier = User.objects.create_user(
            username="device-cashier",
            email="device-cashier@example.com",
            password="Secure-device-cashier-password-928!",
            role=User.Role.CASHIER,
        )
        self.admin = User.objects.create_user(
            username="device-admin",
            email="device-admin@example.com",
            password="Secure-device-admin-password-928!",
            role=User.Role.ADMINISTRATOR,
        )

    def test_authenticated_user_registers_unique_device_identity(self):
        self.client.force_authenticate(user=self.cashier)

        first_response = self.client.post(
            reverse("devices-list"),
            {"name": "Front counter", "platform": Device.Platform.DESKTOP},
        )
        second_response = self.client.post(
            reverse("devices-list"),
            {"name": "Android tablet", "platform": Device.Platform.ANDROID},
        )

        self.assertEqual(first_response.status_code, 201)
        self.assertEqual(second_response.status_code, 201)
        first_device = Device.objects.get(name="Front counter")
        second_device = Device.objects.get(name="Android tablet")
        self.assertEqual(first_device.registered_by, self.cashier)
        self.assertNotEqual(first_device.sync_id, second_device.sync_id)
        self.assertTrue(first_device.is_active)

    def test_only_administrator_can_deactivate_device(self):
        device = Device.objects.create(
            name="Lost tablet",
            platform=Device.Platform.ANDROID,
            registered_by=self.cashier,
        )
        deactivate_url = reverse(
            "devices-deactivate",
            args=[device.sync_id],
        )

        self.client.force_authenticate(user=self.cashier)
        response = self.client.post(deactivate_url)

        self.assertEqual(response.status_code, 403)
        device.refresh_from_db()
        self.assertTrue(device.is_active)
        self.assertIsNone(device.deactivated_at)

        self.client.force_authenticate(user=self.admin)
        response = self.client.post(deactivate_url)

        self.assertEqual(response.status_code, 200)
        device.refresh_from_db()
        self.assertFalse(device.is_active)
        self.assertIsNotNone(device.deactivated_at)
        self.assertEqual(device.deactivated_by, self.admin)

    def test_users_only_list_their_devices_and_admin_lists_all(self):
        own_device = Device.objects.create(
            name="Cashier device",
            platform=Device.Platform.DESKTOP,
            registered_by=self.cashier,
        )
        Device.objects.create(
            name="Admin device",
            platform=Device.Platform.WEB,
            registered_by=self.admin,
        )

        self.client.force_authenticate(user=self.cashier)
        response = self.client.get(reverse("devices-list"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [device["sync_id"] for device in response.data],
            [str(own_device.sync_id)],
        )

        self.client.force_authenticate(user=self.admin)
        response = self.client.get(reverse("devices-list"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 2)


class DeviceAuthenticationTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.cashier = User.objects.create_user(
            username="bound-cashier",
            email="bound-cashier@example.com",
            password="Secure-bound-cashier-password-928!",
            role=User.Role.CASHIER,
        )
        self.device_sync_id = uuid.uuid4()
        self.private_key = ec.generate_private_key(ec.SECP256R1())

    def login_data(self):
        return _device_login_data(
            self.cashier,
            "Secure-bound-cashier-password-928!",
            self.device_sync_id,
            "Bound desktop",
            Device.Platform.DESKTOP,
            self.private_key,
        )

    def test_device_deactivation_rejects_access_refresh_and_new_login(self):
        login_response = self.client.post(
            reverse("login"),
            self.login_data(),
        )
        self.assertEqual(login_response.status_code, 200)

        device = Device.objects.get(sync_id=self.device_sync_id)
        administrator = User.objects.create_user(
            username="bound-admin",
            email="bound-admin@example.com",
            password="Secure-bound-admin-password-928!",
            role=User.Role.ADMINISTRATOR,
        )
        admin_client = APIClient()
        admin_client.force_authenticate(user=administrator)
        response = admin_client.post(
            reverse("devices-deactivate", args=[device.sync_id])
        )
        self.assertEqual(response.status_code, 200)

        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {login_response.data['access']}",
            **_device_request_headers(
                self.private_key,
                "GET",
                reverse("users-me"),
            ),
        )
        response = self.client.get(reverse("users-me"))
        self.assertEqual(response.status_code, 401)

        response = self.client.post(
            reverse("token_refresh"),
            {"refresh": login_response.data["refresh"]},
            **_device_request_headers(
                self.private_key,
                "POST",
                reverse("token_refresh"),
            ),
        )
        self.assertEqual(response.status_code, 400)

        response = self.client.post(reverse("login"), self.login_data())
        self.assertEqual(response.status_code, 400)
        self.assertIn("non_field_errors", response.data)

    def test_rejects_legacy_unbound_access_tokens(self):
        token = RefreshToken.for_user(self.cashier).access_token
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

        response = self.client.get(reverse("users-me"))

        self.assertEqual(response.status_code, 401)

    def test_authenticated_requests_require_fresh_device_signatures(self):
        response = self.client.post(reverse("login"), self.login_data())
        self.assertEqual(response.status_code, 200)
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {response.data['access']}"
        )

        unsigned_response = self.client.get(reverse("users-me"))
        self.assertEqual(unsigned_response.status_code, 401)

        headers = _device_request_headers(
            self.private_key,
            "GET",
            reverse("users-me"),
        )
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {response.data['access']}",
            **headers,
        )
        signed_response = self.client.get(reverse("users-me"))
        self.assertEqual(signed_response.status_code, 200)
        replay_response = self.client.get(reverse("users-me"))
        self.assertEqual(replay_response.status_code, 401)

    def test_logout_revokes_the_server_session(self):
        response = self.client.post(reverse("login"), self.login_data())
        session_id = response.data["session_id"]
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {response.data['access']}",
            **_device_request_headers(
                self.private_key,
                "POST",
                reverse("logout"),
            ),
        )

        logout_response = self.client.post(reverse("logout"))

        self.assertEqual(logout_response.status_code, 200)
        session = UserSession.objects.get(pk=session_id)
        self.assertIsNotNone(session.revoked_at)

    def test_refresh_rotates_the_session_token_and_requires_device_proof(self):
        response = self.client.post(reverse("login"), self.login_data())
        session_id = response.data["session_id"]
        refresh_path = reverse("token_refresh")
        proof_headers = _device_request_headers(
            self.private_key,
            "POST",
            refresh_path,
        )
        refresh_response = self.client.post(
            refresh_path,
            {"refresh": response.data["refresh"]},
            format="json",
            **proof_headers,
        )

        self.assertEqual(refresh_response.status_code, 200, refresh_response.data)
        rotated = RefreshToken(refresh_response.data["refresh"])
        session = UserSession.objects.get(pk=session_id)
        self.assertEqual(session.refresh_jti, rotated["jti"])

class LoginWithoutMfaTests(TestCase):
    def test_privileged_login_returns_tokens_without_email_code(self):
        admin = User.objects.create_user(
            username="mfa-admin",
            email="mfa-admin@example.com",
            password="Secure-mfa-admin-password-928!",
            role=User.Role.ADMINISTRATOR,
            email_verified=False,
        )
        private_key = ec.generate_private_key(ec.SECP256R1())
        sync_id = uuid.uuid4()
        client = APIClient()

        login_response = client.post(
            reverse("login"),
            _device_login_data(
                admin,
                "Secure-mfa-admin-password-928!",
                sync_id,
                "Admin login test device",
                Device.Platform.DESKTOP,
                private_key,
            ),
            format="json",
        )

        self.assertEqual(login_response.status_code, 200, login_response.data)
        self.assertIn("access", login_response.data)
        self.assertIn("refresh", login_response.data)
        self.assertIn("session_id", login_response.data)
        self.assertEqual(login_response.data["user"]["id"], admin.id)
        self.assertNotIn("mfa_required", login_response.data)


class DeviceProofCorsTests(TestCase):
    def test_preflight_allows_device_proof_headers(self):
        response = self.client.options(
            "/api/inventory/locations/",
            HTTP_ORIGIN="https://www.electronicspos.shop",
            HTTP_ACCESS_CONTROL_REQUEST_METHOD="GET",
            HTTP_ACCESS_CONTROL_REQUEST_HEADERS=(
                "authorization,x-device-timestamp,"
                "x-device-nonce,x-device-proof"
            ),
        )

        self.assertEqual(response.status_code, 200)
        allowed_headers = response["Access-Control-Allow-Headers"].lower()
        self.assertIn("x-device-timestamp", allowed_headers)
        self.assertIn("x-device-nonce", allowed_headers)
        self.assertIn("x-device-proof", allowed_headers)


class LoginRateLimitTests(TestCase):
    def test_repeated_bad_passwords_are_temporarily_blocked(self):
        cashier = User.objects.create_user(
            username="rate-limited-cashier",
            email="rate-limited-cashier@example.com",
            password="Secure-rate-limited-password-928!",
            role=User.Role.CASHIER,
        )
        private_key = ec.generate_private_key(ec.SECP256R1())
        sync_id = uuid.uuid4()
        client = APIClient()

        for _ in range(5):
            response = client.post(
                reverse("login"),
                _device_login_data(
                    cashier,
                    "incorrect-password",
                    sync_id,
                    "Rate limit test device",
                    Device.Platform.DESKTOP,
                    private_key,
                ),
                format="json",
            )
            self.assertEqual(response.status_code, 401)

        limits = list(
            LoginRateLimit.objects.values_list("attempts", "blocked_until")
        )
        self.assertEqual(len(limits), 2)
        self.assertTrue(
            any(
                attempts == 5 and blocked_until
                for attempts, blocked_until in limits
            )
        )
        blocked_response = client.post(
            reverse("login"),
            _device_login_data(
                cashier,
                "Secure-rate-limited-password-928!",
                sync_id,
                "Rate limit test device",
                Device.Platform.DESKTOP,
                private_key,
            ),
            format="json",
        )
        self.assertEqual(blocked_response.status_code, 429)


class OfflineAuthorizationTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = User.objects.create_user(
            username="grant-admin",
            email="grant-admin@example.com",
            password="Secure-grant-admin-password-928!",
            role=User.Role.ADMINISTRATOR,
        )
        self.cashier = User.objects.create_user(
            username="grant-cashier",
            email="grant-cashier@example.com",
            password="Secure-grant-cashier-password-928!",
            role=User.Role.CASHIER,
        )
        self.device = Device.objects.create(
            name="Grant test device",
            platform=Device.Platform.DESKTOP,
            registered_by=self.admin,
        )
        self.device_private_key = ec.generate_private_key(ec.SECP256R1())
        self.grant_payload = {
            "user": self.cashier.id,
            "device": self.device.id,
            "operation": OfflineAuthorization.Operation.CASH_SALE,
        }

    def test_administrator_issues_twelve_hour_device_bound_grant(self):
        self.client.force_authenticate(user=self.admin)

        response = self.client.post(
            reverse("offline-authorizations-list"),
            self.grant_payload,
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        grant = OfflineAuthorization.objects.get(pk=response.data["id"])
        self.assertEqual(grant.authorized_by, self.admin)
        self.assertEqual(grant.user, self.cashier)
        self.assertEqual(grant.device, self.device)
        self.assertEqual(
            (grant.expires_at - grant.granted_at).total_seconds(),
            12 * 60 * 60,
        )

    def test_issuing_grant_revokes_previous_active_grant(self):
        self.client.force_authenticate(user=self.admin)
        first_response = self.client.post(
            reverse("offline-authorizations-list"),
            self.grant_payload,
            format="json",
        )
        second_response = self.client.post(
            reverse("offline-authorizations-list"),
            self.grant_payload,
            format="json",
        )

        self.assertEqual(first_response.status_code, 201)
        self.assertEqual(second_response.status_code, 201)
        first_grant = OfflineAuthorization.objects.get(
            pk=first_response.data["id"]
        )
        self.assertIsNotNone(first_grant.revoked_at)
        self.assertEqual(first_grant.revoked_by, self.admin)

    def test_cashier_cannot_issue_or_revoke_grants(self):
        self.client.force_authenticate(user=self.cashier)
        issue_response = self.client.post(
            reverse("offline-authorizations-list"),
            self.grant_payload,
            format="json",
        )
        self.assertEqual(issue_response.status_code, 403)

        grant = OfflineAuthorization.objects.create(
            user=self.cashier,
            device=self.device,
            operation=OfflineAuthorization.Operation.CASH_SALE,
            authorized_by=self.admin,
            granted_at=timezone.now(),
            expires_at=timezone.now() + timedelta(hours=12),
        )
        revoke_response = self.client.post(
            reverse("offline-authorizations-revoke", args=[grant.id])
        )
        self.assertEqual(revoke_response.status_code, 403)
        grant.refresh_from_db()
        self.assertIsNone(grant.revoked_at)

    def test_login_and_profile_return_current_device_grants(self):
        self.client.force_authenticate(user=self.admin)
        grant_response = self.client.post(
            reverse("offline-authorizations-list"),
            self.grant_payload,
            format="json",
        )
        self.assertEqual(grant_response.status_code, 201)
        grant_id = grant_response.data["id"]

        login_response = self.client.post(
            reverse("login"),
            _device_login_data(
                self.cashier,
                "Secure-grant-cashier-password-928!",
                self.device.sync_id,
                self.device.name,
                self.device.platform,
                self.device_private_key,
            ),
            format="json",
        )
        self.assertEqual(login_response.status_code, 200)
        self.assertEqual(
            [grant["id"] for grant in login_response.data["offline_authorizations"]],
            [grant_id],
        )

        self.client.force_authenticate(user=None)
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {login_response.data['access']}",
            **_device_request_headers(
                self.device_private_key,
                "GET",
                reverse("users-me"),
            ),
        )
        profile_response = self.client.get(reverse("users-me"))
        self.assertEqual(profile_response.status_code, 200)
        self.assertEqual(
            [grant["id"] for grant in profile_response.data["offline_authorizations"]],
            [grant_id],
        )
