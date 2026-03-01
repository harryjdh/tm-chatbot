import os
import uuid

import boto3
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from core.services import get_current_local_user
from selfcheck.models import SelfCheckEntry
from selfcheck.serializers import (
    SelfCheckEntryResponseSerializer,
    SelfCheckSubmitRequestSerializer,
)


class SelfCheckInitView(APIView):
    def get(self, request):
        user = get_current_local_user(request)
        last = SelfCheckEntry.objects.filter(user=user).order_by("-created_at").first()
        return Response(
            {
                "user": {"id": user.id, "name": user.name, "age": user.age, "gender": user.gender},
                "lastSelfCheck": SelfCheckEntryResponseSerializer(last).data if last else None,
            }
        )


class SelfCheckSubmitView(APIView):
    def post(self, request):
        user = get_current_local_user(request)
        serializer = SelfCheckSubmitRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        entry = SelfCheckEntry.objects.create(
            user=user,
            hobby=data.get("hobby", ""),
            sleep_pattern=data.get("sleepPattern", ""),
            exercise_flag=data.get("exerciseFlag", False),
            exercise_per_week=data.get("exercisePerWeek"),
            exercise_type=data.get("exerciseType", ""),
            pet_type=data.get("petType", ""),
            mbti=data.get("mbti", ""),
            outing_per_week=data.get("outingPerWeek"),
            speech_audio_path=data.get("speechAudioPath"),
            self_intro_doc_path=data.get("selfIntroDocPath"),
        )

        return Response({"selfCheckId": entry.id, "message": "셀프 체크 정보가 저장되었습니다."})


def _bucket_name_from_arn(value: str) -> str:
    v = (value or "").strip()
    if not v:
        return ""
    # Common bucket ARN format: arn:aws:s3:::bucket-name
    # Note: Bucket parameter must be a bucket name (or an access point ARN),
    # so for bucket ARNs we must extract the bucket name.
    if v.startswith("arn:"):
        marker = ":s3:::"
        if marker in v:
            return v.split(marker, 1)[1].strip()
    return v


class SelfCheckUploadView(APIView):
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        user = get_current_local_user(request)

        kind = (request.data.get("kind") or "").strip()
        if kind not in {"voice", "doc"}:
            return Response({"detail": "kind must be 'voice' or 'doc'"}, status=400)

        f = request.FILES.get("file")
        if f is None:
            return Response({"detail": "file is required"}, status=400)

        bucket_raw = os.getenv("S3_BUCKET_NAME") or os.getenv("S3_BUCKET_ARN", "")
        bucket_name = _bucket_name_from_arn(bucket_raw)
        if not bucket_name:
            return Response({"detail": "S3_BUCKET_NAME (or S3_BUCKET_ARN) is not set"}, status=500)

        region_name = os.getenv("AWS_REGION") or os.getenv("AWS_DEFAULT_REGION") or "ap-northeast-2"
        s3 = boto3.client("s3", region_name=region_name)

        original_name = getattr(f, "name", "file") or "file"
        safe_name = original_name.replace("/", "_").replace("\\", "_")
        key = f"selfcheck/{user.id}/{kind}/{uuid.uuid4().hex}_{safe_name}"

        extra_args = {}
        content_type = getattr(f, "content_type", None)
        if content_type:
            extra_args["ContentType"] = content_type

        s3.upload_fileobj(f, bucket_name, key, ExtraArgs=extra_args or None)

        uri = f"s3://{bucket_name}/{key}"
        return Response({"uri": uri})
