import logging

from django.conf import settings
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.chat.serializers import ChatRequestSerializer
from apps.chat.services import ChatService
from core.services import get_current_local_user

logger = logging.getLogger(__name__)


class ChatAPIView(APIView):
    if settings.CHAT_ALLOW_ANONYMOUS:
        authentication_classes: list = []
        permission_classes = [AllowAny]
    else:
        permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = ChatRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        if settings.CHAT_ALLOW_ANONYMOUS:
            resolved_user_id = serializer.validated_data.get("user_id", 1)
        else:
            local_user = get_current_local_user(request)
            request_user_id = serializer.validated_data.get("user_id")
            if request_user_id is not None and request_user_id != local_user.id:
                return Response(
                    {"detail": "요청 user_id와 인증 사용자 정보가 일치하지 않습니다."},
                    status=status.HTTP_403_FORBIDDEN,
                )
            resolved_user_id = local_user.id

        chat_service = ChatService()
        try:
            payload = chat_service.handle_message(
                user_id=resolved_user_id,
                message=serializer.validated_data["message"],
                session_id=serializer.validated_data.get("session_id"),
                debug=serializer.validated_data.get("debug", False),
            )
            return Response(payload, status=status.HTTP_200_OK)
        except Exception as exc:
            logger.exception("Failed to handle /api/chat request")
            payload = {
                "reply": (
                    "## \uc77c\uc2dc\uc801\uc778 \ucc98\ub9ac \uc624\ub958\n\n"
                    "\uc7a0\uc2dc \ud6c4 \ub2e4\uc2dc \uc2dc\ub3c4\ud574 \uc8fc\uc138\uc694."
                ),
                "quest_id": None,
                "current_step_no": None,
                "step_status": None,
                "citations": [],
                "actions": [],
            }
            if serializer.validated_data.get("debug", False):
                payload["debug"] = {
                    "error": str(exc),
                    "reason": "chat_service_exception",
                }
            return Response(payload, status=status.HTTP_200_OK)


class HealthAPIView(APIView):
    authentication_classes: list = []
    permission_classes: list = []

    def get(self, request):
        return Response({"status": "ok"}, status=status.HTTP_200_OK)
