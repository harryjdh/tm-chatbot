import base64
import hashlib
import hmac
import os

from django.utils import timezone
from jose import jwt
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import User
from accounts.serializers import (
    ConfirmSignupRequestSerializer,
    LoginRequestSerializer,
    ResendConfirmationRequestSerializer,
    SignupRequestSerializer,
    UserSummarySerializer,
)

from core.services import get_current_local_user, get_or_create_local_user_by_sub


class SignupView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = SignupRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        data = serializer.validated_data

        region = os.getenv("COGNITO_REGION", "")
        client_id = os.getenv("COGNITO_APP_CLIENT_ID", "")
        client_secret = os.getenv("COGNITO_APP_CLIENT_SECRET", "")
        if not region or not client_id:
            return Response({"detail": "Cognito is not configured"}, status=500)

        email = data["email"].strip()
        password = data["password"]
        raw_gender = str(data.get("gender") or "").strip()
        gender_value = raw_gender
        if raw_gender in {"남", "남자", "M", "m", "male", "Male"}:
            gender_value = "male"
        elif raw_gender in {"여", "여자", "F", "f", "female", "Female"}:
            gender_value = "female"
        secret_hash = None
        if client_secret:
            digest = hmac.new(
                client_secret.encode("utf-8"),
                msg=(email + client_id).encode("utf-8"),
                digestmod=hashlib.sha256,
            ).digest()
            secret_hash = base64.b64encode(digest).decode("utf-8")

        try:
            import boto3  # type: ignore
            from botocore.exceptions import BotoCoreError, ClientError  # type: ignore
        except Exception as exc:
            return Response({"detail": "boto3 is required for Cognito signup", "error": str(exc)}, status=500)

        try:
            client = boto3.client("cognito-idp", region_name=region)
            sign_up_kwargs = {
                "ClientId": client_id,
                "Username": email,
                "Password": password,
                "UserAttributes": [
                    {"Name": "email", "Value": email},
                    {"Name": "name", "Value": str(data.get("name") or "")},
                    {"Name": "gender", "Value": gender_value},
                ],
            }
            if secret_hash:
                sign_up_kwargs["SecretHash"] = secret_hash
            resp = client.sign_up(**sign_up_kwargs)
        except ClientError as exc:
            err = exc.response.get("Error", {}) if hasattr(exc, "response") else {}
            code = err.get("Code")
            msg = err.get("Message")
            status = 400
            if code in {"UsernameExistsException"}:
                status = 409
            return Response(
                {"detail": "Cognito signup failed", "cognito": {"code": code, "message": msg}},
                status=status,
            )
        except BotoCoreError as exc:
            return Response({"detail": "Cognito client error", "error": str(exc)}, status=502)

        sub = resp.get("UserSub") or ""
        user_confirmed = bool(resp.get("UserConfirmed"))
        if not isinstance(sub, str) or not sub:
            return Response({"detail": "Cognito signup response missing UserSub"}, status=502)

        user = User.objects.filter(cognito_sub=sub).first()
        if user is None:
            existing_by_email = User.objects.filter(email=email).first()
            if existing_by_email is not None:
                if existing_by_email.cognito_sub and existing_by_email.cognito_sub != sub:
                    return Response(
                        {
                            "detail": "Email already exists",
                            "error": "email_conflict",
                        },
                        status=409,
                    )
                user = existing_by_email
                user.cognito_sub = sub
            else:
                user = User(cognito_sub=sub, email=email)

        user.email = email
        user.name = data["name"]
        user.age = data["age"]
        user.gender = data["gender"]
        user.save()

        access_token = ""
        refresh_token = ""
        id_token = ""
        next_step = "confirmSignUp" if not user_confirmed else "done"

        if user_confirmed:
            auth_params: dict[str, str] = {"USERNAME": email, "PASSWORD": password}
            if secret_hash:
                auth_params["SECRET_HASH"] = secret_hash
            try:
                login_resp = client.initiate_auth(
                    AuthFlow="USER_PASSWORD_AUTH",
                    ClientId=client_id,
                    AuthParameters=auth_params,
                )
                auth = login_resp.get("AuthenticationResult")
                if isinstance(auth, dict):
                    access_token = auth.get("AccessToken") or ""
                    refresh_token = auth.get("RefreshToken") or ""
                    id_token = auth.get("IdToken") or ""
            except Exception:
                pass

        return Response(
            {
                "user": UserSummarySerializer(user).data,
                "accessToken": access_token,
                "refreshToken": refresh_token,
                "idToken": id_token,
                "userConfirmed": user_confirmed,
                "nextStep": next_step,
            },
            status=201,
        )


class LoginView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = LoginRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        data = serializer.validated_data
        username = data["email"].strip()
        password = data["password"]

        region = os.getenv("COGNITO_REGION", "")
        client_id = os.getenv("COGNITO_APP_CLIENT_ID", "")
        client_secret = os.getenv("COGNITO_APP_CLIENT_SECRET", "")
        if not region or not client_id:
            return Response({"detail": "Cognito is not configured"}, status=500)

        auth_params: dict[str, str] = {"USERNAME": username, "PASSWORD": password}
        if client_secret:
            digest = hmac.new(
                client_secret.encode("utf-8"),
                msg=(username + client_id).encode("utf-8"),
                digestmod=hashlib.sha256,
            ).digest()
            auth_params["SECRET_HASH"] = base64.b64encode(digest).decode("utf-8")

        try:
            import boto3  # type: ignore
            from botocore.exceptions import BotoCoreError, ClientError  # type: ignore
        except Exception as exc:
            return Response({"detail": "boto3 is required for Cognito login", "error": str(exc)}, status=500)

        try:
            client = boto3.client("cognito-idp", region_name=region)
            resp = client.initiate_auth(
                AuthFlow="USER_PASSWORD_AUTH",
                ClientId=client_id,
                AuthParameters=auth_params,
            )
        except ClientError as exc:
            err = exc.response.get("Error", {}) if hasattr(exc, "response") else {}
            code = err.get("Code")
            msg = err.get("Message")
            return Response(
                {"detail": "Cognito login failed", "cognito": {"code": code, "message": msg}},
                status=401,
            )
        except BotoCoreError as exc:
            return Response({"detail": "Cognito client error", "error": str(exc)}, status=502)

        auth = resp.get("AuthenticationResult")
        if not isinstance(auth, dict):
            challenge = resp.get("ChallengeName")
            return Response({"detail": "Cognito challenge required", "challenge": challenge}, status=400)

        access_token = auth.get("AccessToken") or ""
        refresh_token = auth.get("RefreshToken") or ""
        id_token = auth.get("IdToken") or ""
        if not isinstance(access_token, str) or not access_token:
            return Response({"detail": "Cognito response missing AccessToken"}, status=401)

        claims = {}
        try:
            if isinstance(id_token, str) and id_token:
                claims = jwt.get_unverified_claims(id_token)
            else:
                claims = jwt.get_unverified_claims(access_token)
        except Exception:
            claims = {}

        sub = claims.get("sub") or ""
        email = claims.get("email") or username
        if not sub:
            return Response({"detail": "Cognito token missing sub"}, status=401)

        local_user = get_or_create_local_user_by_sub(sub=sub, email=email)
        local_user.last_login_at = timezone.now()
        local_user.save(update_fields=["last_login_at", "updated_at"])

        return Response(
            {
                "user": UserSummarySerializer(local_user).data,
                "accessToken": access_token,
                "refreshToken": refresh_token,
                "idToken": id_token,
            }
        )


class ConfirmSignupView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = ConfirmSignupRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        data = serializer.validated_data

        region = os.getenv("COGNITO_REGION", "")
        client_id = os.getenv("COGNITO_APP_CLIENT_ID", "")
        client_secret = os.getenv("COGNITO_APP_CLIENT_SECRET", "")
        if not region or not client_id:
            return Response({"detail": "Cognito is not configured"}, status=500)

        email = data["email"].strip()
        code = str(data["code"]).strip()
        password = data["password"]

        secret_hash = None
        if client_secret:
            digest = hmac.new(
                client_secret.encode("utf-8"),
                msg=(email + client_id).encode("utf-8"),
                digestmod=hashlib.sha256,
            ).digest()
            secret_hash = base64.b64encode(digest).decode("utf-8")

        try:
            import boto3  # type: ignore
            from botocore.exceptions import BotoCoreError, ClientError  # type: ignore
        except Exception as exc:
            return Response({"detail": "boto3 is required for Cognito confirm signup", "error": str(exc)}, status=500)

        try:
            client = boto3.client("cognito-idp", region_name=region)
            confirm_kwargs = {
                "ClientId": client_id,
                "Username": email,
                "ConfirmationCode": code,
            }
            if secret_hash:
                confirm_kwargs["SecretHash"] = secret_hash
            client.confirm_sign_up(**confirm_kwargs)
        except ClientError as exc:
            err = exc.response.get("Error", {}) if hasattr(exc, "response") else {}
            code_ = err.get("Code")
            msg = err.get("Message")
            return Response(
                {"detail": "Cognito confirm signup failed", "cognito": {"code": code_, "message": msg}},
                status=400,
            )
        except BotoCoreError as exc:
            return Response({"detail": "Cognito client error", "error": str(exc)}, status=502)

        auth_params: dict[str, str] = {"USERNAME": email, "PASSWORD": password}
        if secret_hash:
            auth_params["SECRET_HASH"] = secret_hash

        try:
            login_resp = client.initiate_auth(
                AuthFlow="USER_PASSWORD_AUTH",
                ClientId=client_id,
                AuthParameters=auth_params,
            )
        except ClientError as exc:
            err = exc.response.get("Error", {}) if hasattr(exc, "response") else {}
            code_ = err.get("Code")
            msg = err.get("Message")
            return Response(
                {"detail": "Cognito login failed", "cognito": {"code": code_, "message": msg}},
                status=401,
            )
        except BotoCoreError as exc:
            return Response({"detail": "Cognito client error", "error": str(exc)}, status=502)

        auth = login_resp.get("AuthenticationResult")
        if not isinstance(auth, dict):
            return Response({"detail": "Cognito auth result missing"}, status=502)

        access_token = auth.get("AccessToken") or ""
        refresh_token = auth.get("RefreshToken") or ""
        id_token = auth.get("IdToken") or ""
        if not isinstance(access_token, str) or not access_token:
            return Response({"detail": "Cognito response missing AccessToken"}, status=401)

        claims = {}
        try:
            if isinstance(id_token, str) and id_token:
                claims = jwt.get_unverified_claims(id_token)
            else:
                claims = jwt.get_unverified_claims(access_token)
        except Exception:
            claims = {}

        sub = claims.get("sub") or ""
        if not sub:
            return Response({"detail": "Cognito token missing sub"}, status=401)

        local_user = get_or_create_local_user_by_sub(sub=sub, email=email)
        local_user.last_login_at = timezone.now()
        local_user.save(update_fields=["last_login_at", "updated_at"])

        return Response(
            {
                "user": UserSummarySerializer(local_user).data,
                "accessToken": access_token,
                "refreshToken": refresh_token,
                "idToken": id_token,
            }
        )


class ResendConfirmationView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = ResendConfirmationRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        data = serializer.validated_data

        region = os.getenv("COGNITO_REGION", "")
        client_id = os.getenv("COGNITO_APP_CLIENT_ID", "")
        client_secret = os.getenv("COGNITO_APP_CLIENT_SECRET", "")
        if not region or not client_id:
            return Response({"detail": "Cognito is not configured"}, status=500)

        email = data["email"].strip()
        secret_hash = None
        if client_secret:
            digest = hmac.new(
                client_secret.encode("utf-8"),
                msg=(email + client_id).encode("utf-8"),
                digestmod=hashlib.sha256,
            ).digest()
            secret_hash = base64.b64encode(digest).decode("utf-8")

        try:
            import boto3  # type: ignore
            from botocore.exceptions import BotoCoreError, ClientError  # type: ignore
        except Exception as exc:
            return Response({"detail": "boto3 is required for Cognito resend confirmation", "error": str(exc)}, status=500)

        try:
            client = boto3.client("cognito-idp", region_name=region)
            resend_kwargs = {
                "ClientId": client_id,
                "Username": email,
            }
            if secret_hash:
                resend_kwargs["SecretHash"] = secret_hash
            client.resend_confirmation_code(**resend_kwargs)
        except ClientError as exc:
            err = exc.response.get("Error", {}) if hasattr(exc, "response") else {}
            code_ = err.get("Code")
            msg = err.get("Message")
            return Response(
                {"detail": "Cognito resend confirmation failed", "cognito": {"code": code_, "message": msg}},
                status=400,
            )
        except BotoCoreError as exc:
            return Response({"detail": "Cognito client error", "error": str(exc)}, status=502)

        return Response({"success": True})


class LogoutView(APIView):
    def post(self, request):
        return Response({"success": True})


class MeView(APIView):
    def get(self, request):
        user = get_current_local_user(request)
        return Response(UserSummarySerializer(user).data)
