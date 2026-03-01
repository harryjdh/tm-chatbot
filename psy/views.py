import os
import logging

from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from analysis.models import AnalysisResult, EgogramType
from analysis.ctx_builder import build_analysis_ctx
from core.sqs_publisher import get_publisher, resolve_publish_queue_url
from core.services import get_current_local_user
from psy.egogram_scoring import score_answers
from psy.models import PsyAnswer, PsyQuestion, PsyTestSession
from psy.serializers import PsyQuestionSerializer, PsySubmitRequestSerializer

logger = logging.getLogger(__name__)


class PsyQuestionsView(APIView):
    def get(self, request):
        qs = PsyQuestion.objects.all().order_by("order_index")
        return Response(PsyQuestionSerializer(qs, many=True).data)


class PsySubmitView(APIView):
    def post(self, request):
        user = get_current_local_user(request)
        serializer = PsySubmitRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        session = None
        session_id = data.get("sessionId")
        if session_id:
            session = PsyTestSession.objects.filter(id=session_id, user=user).first()
        if session is None:
            session = PsyTestSession.objects.create(user=user, status="completed", completed_at=timezone.now())

        answers = data.get("answers", [])
        scoring_answers: list[dict[str, object]] = []
        for item in answers:
            q = PsyQuestion.objects.filter(id=item["questionId"]).first()
            if not q:
                continue
            PsyAnswer.objects.create(user=user, session=session, question=q, answer_value=item["value"])

            dim = ""
            if q.code and ":" in q.code:
                dim = q.code.split(":", 1)[0]

            scoring_answers.append(
                {
                    "questionId": item["questionId"],
                    "value": item["value"],
                    "orderIndex": q.order_index,
                    "dimension": dim,
                    "reverseScored": q.reverse_scored,
                }
            )

        score = score_answers(answers=scoring_answers, gender=user.gender)
        ego = EgogramType.objects.filter(code=score.type_code).first()
        summary = ego.interpretation if ego else ""

        result = AnalysisResult.objects.create(
            user=user,
            character_name=score.type_code,
            character_image_url="",
            summary=summary,
            tendency_personality="",
            tendency_behavior_pattern="",
            preference_likes="",
            preference_dislikes="",
            coaching_tips="",
            llm_status="pending",
            llm_requested_at=timezone.now(),
            source_type="psy_test",
            source_id=session.id,
        )

        publish_enabled = os.getenv("SQS_PUBLISH_ENABLED", "0") == "1"
        queue_url = resolve_publish_queue_url()
        if publish_enabled and not queue_url:
            logger.error("psy submit enqueue failed: publish queue URL is not set (analysisResultId=%s)", result.id)
            return Response({"detail": "SQS_PUBLISH_QUEUE_URL is not set"}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

        if publish_enabled and queue_url:
            payload = {
                "schemaVersion": "1",
                "eventType": "analysis.requested.v1",
                "analysisResultId": result.id,
                "userId": user.id,
                "sourceType": "psy_test",
                "sourceId": session.id,
                "egogram": {
                    "typeCode": score.type_code,
                    "scores": score.scores,
                    "grades": score.grades,
                },
                "requestedAt": timezone.now().isoformat(),
            }

            payload["ctx"] = build_analysis_ctx(user=user, analysis_result=result)
            group_id = f"analysisResult:{result.id}"
            dedup_id = f"analysisResult:{result.id}:v1"
            publisher = get_publisher()
            publish_result = publisher.publish_fifo(
                queue_url=queue_url,
                message_group_id=group_id,
                message_deduplication_id=dedup_id,
                payload=payload,
            )
            logger.info(
                "psy enqueue published: analysisResultId=%s messageId=%s groupId=%s dedupId=%s",
                result.id,
                publish_result.message_id,
                group_id,
                dedup_id,
            )

        return Response(
            {
                "analysisResultId": result.id,
                "redirectPath": f"/analysis-result?resultId={result.id}",
            }
        )
