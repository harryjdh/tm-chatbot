from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
import traceback
import uuid
from dataclasses import dataclass
from typing import Any, Optional

import boto3
import requests
from botocore.config import Config
from botocore.exceptions import ClientError


logger = logging.getLogger(__name__)


def _json_loads_maybe(value: str) -> Any:
    try:
        return json.loads(value)
    except Exception:
        return value


def _unwrap_message_body(body: str) -> dict[str, Any]:
    """Parse and unwrap common SQS/SNS message envelope formats.

    - Direct SQS: body is the JSON payload
    - SNS->SQS: body is JSON with a 'Message' field containing JSON
    """
    data = _json_loads_maybe(body)

    if isinstance(data, dict) and "Message" in data and isinstance(data["Message"], str):
        inner = _json_loads_maybe(data["Message"])
        if isinstance(inner, dict):
            return inner

    if not isinstance(data, dict):
        raise ValueError("SQS message body is not a JSON object")

    return data


def _safe_json_dumps(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, default=str)


def _resolve_consume_queue_url() -> str:
    consume_queue_url = os.getenv("SQS_CONSUME_QUEUE_URL", "").strip()
    if consume_queue_url:
        return consume_queue_url

    fallback_queue_url = os.getenv("SQS_QUEUE_URL", "").strip()
    if fallback_queue_url:
        logger.warning("SQS_CONSUME_QUEUE_URL is not set; falling back to legacy SQS_QUEUE_URL")
        return fallback_queue_url
    return ""


def _normalize_runtime_session_id(session_id: str) -> str:
    sid = (session_id or "").strip()
    if not sid:
        return str(uuid.uuid4())
    if len(sid) >= 33:
        return sid
    suffix = str(uuid.uuid5(uuid.NAMESPACE_URL, sid))
    return f"{sid}-{suffix}"


@dataclass(frozen=True)
class WorkerConfig:
    aws_region: str
    sqs_queue_url: str
    bedrock_region: str
    agent_runtime_arn: str

    backend_callback_url: str
    backend_callback_auth_header: str

    long_poll_seconds: int
    max_messages: int
    visibility_timeout: Optional[int]
    agentcore_connect_timeout: int
    agentcore_read_timeout: int
    agentcore_max_attempts: int
    callback_timeout_seconds: int


def load_config() -> WorkerConfig:
    aws_region = os.getenv("AWS_REGION", os.getenv("AWS_DEFAULT_REGION", "ap-northeast-2"))
    sqs_queue_url = _resolve_consume_queue_url()
    if not sqs_queue_url:
        raise RuntimeError("SQS_CONSUME_QUEUE_URL is required")

    bedrock_region = os.getenv("BEDROCK_REGION", aws_region)
    agent_runtime_arn = os.getenv("BEDROCK_AGENTCORE_ARN", "").strip()
    if not agent_runtime_arn:
        raise RuntimeError("BEDROCK_AGENTCORE_ARN is required")

    backend_callback_url = os.getenv("BACKEND_CALLBACK_URL", "").strip()
    if not backend_callback_url:
        raise RuntimeError("BACKEND_CALLBACK_URL is required")

    # Optional auth header for internal endpoint (ex: 'Bearer xxx' or 'X-Internal-Token: xxx')
    backend_callback_auth_header = os.getenv("BACKEND_CALLBACK_AUTH_HEADER", "").strip()

    long_poll_seconds = int(os.getenv("SQS_LONG_POLL_SECONDS", "20"))
    max_messages = int(os.getenv("SQS_MAX_MESSAGES", "5"))

    visibility_timeout_raw = os.getenv("SQS_VISIBILITY_TIMEOUT", "")
    visibility_timeout = int(visibility_timeout_raw) if visibility_timeout_raw else None
    agentcore_connect_timeout = int(os.getenv("AGENTCORE_CONNECT_TIMEOUT", "10"))
    agentcore_read_timeout = int(os.getenv("AGENTCORE_READ_TIMEOUT", "120"))
    agentcore_max_attempts = int(os.getenv("AGENTCORE_MAX_ATTEMPTS", "2"))
    callback_timeout_seconds = int(os.getenv("CALLBACK_TIMEOUT_SECONDS", "60"))

    return WorkerConfig(
        aws_region=aws_region,
        sqs_queue_url=sqs_queue_url,
        bedrock_region=bedrock_region,
        agent_runtime_arn=agent_runtime_arn,
        backend_callback_url=backend_callback_url,
        backend_callback_auth_header=backend_callback_auth_header,
        long_poll_seconds=long_poll_seconds,
        max_messages=max_messages,
        visibility_timeout=visibility_timeout,
        agentcore_connect_timeout=agentcore_connect_timeout,
        agentcore_read_timeout=agentcore_read_timeout,
        agentcore_max_attempts=agentcore_max_attempts,
        callback_timeout_seconds=callback_timeout_seconds,
    )


def _parse_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except Exception:
        return default


def _log(level: int, event: str, **fields: Any) -> None:
    logger.log(level, _safe_json_dumps({"event": event, **fields}))


def _build_common_log_ctx(
    *, event: dict[str, Any], msg: dict[str, Any], session_id: str, analysis_result_id: Any
) -> dict[str, Any]:
    attrs = msg.get("Attributes") or {}
    return {
        "analysisResultId": analysis_result_id,
        "session_id": session_id,
        "message_id": msg.get("MessageId"),
        "message_group_id": attrs.get("MessageGroupId"),
        "receive_count": _parse_int(attrs.get("ApproximateReceiveCount"), default=0),
        "sent_timestamp": _parse_int(attrs.get("SentTimestamp"), default=0),
        "event_type": event.get("eventType"),
    }


def _log_stage_error(stage: str, common: dict[str, Any], exc: Exception, level: int = logging.ERROR) -> None:
    _log(
        level,
        "stage_failed",
        stage=stage,
        error_class=exc.__class__.__name__,
        error_message=str(exc),
        traceback=traceback.format_exc(),
        **common,
    )


def invoke_agentcore(*, cfg: WorkerConfig, ctx: dict[str, Any], session_id: str) -> dict[str, Any]:
    client = boto3.client(
        "bedrock-agentcore",
        region_name=cfg.bedrock_region,
        config=Config(
            connect_timeout=cfg.agentcore_connect_timeout,
            read_timeout=cfg.agentcore_read_timeout,
            retries={"max_attempts": cfg.agentcore_max_attempts, "mode": "standard"},
        ),
    )

    runtime_session_id = _normalize_runtime_session_id(session_id)

    payload_bytes = _safe_json_dumps({"ctx": ctx}).encode("utf-8")

    resp = client.invoke_agent_runtime(
        agentRuntimeArn=cfg.agent_runtime_arn,
        runtimeSessionId=runtime_session_id,
        contentType="application/json",
        accept="application/json",
        payload=payload_bytes,
    )

    stream = resp.get("payload") or resp.get("Payload") or resp.get("response") or resp.get("Response")
    if stream is None:
        raise RuntimeError(
            f"invoke_agent_runtime response missing body stream. keys={sorted(resp.keys())}"
        )

    if hasattr(stream, "read"):
        raw_bytes = stream.read()
    elif isinstance(stream, (bytes, bytearray)):
        raw_bytes = bytes(stream)
    elif isinstance(stream, str):
        raw_bytes = stream.encode("utf-8")
    else:
        raise RuntimeError(
            f"invoke_agent_runtime response body has unsupported type={type(stream)!r}. keys={sorted(resp.keys())}"
        )

    raw_text = raw_bytes.decode("utf-8", errors="replace")

    parsed: Any = None
    try:
        parsed = json.loads(raw_text)
    except Exception:
        parsed = None

    return {
        "request": {
            "agentRuntimeArn": cfg.agent_runtime_arn,
            "runtimeSessionId": runtime_session_id,
            "contentType": "application/json",
            "accept": "application/json",
            "ctx": ctx,
        },
        "responseKeys": sorted(resp.keys()),
        "raw": raw_text,
        "parsed": parsed,
    }


def post_callback(*, cfg: WorkerConfig, event: dict[str, Any], result: dict[str, Any]) -> requests.Response:
    headers: dict[str, str] = {"Content-Type": "application/json"}

    # Allow passing arbitrary single header via 'Key: Value' format
    if cfg.backend_callback_auth_header:
        if ":" in cfg.backend_callback_auth_header:
            k, v = cfg.backend_callback_auth_header.split(":", 1)
            headers[k.strip()] = v.strip()
        else:
            headers["Authorization"] = cfg.backend_callback_auth_header

    payload = {
        "schemaVersion": "1",
        "eventType": "analysis.completed.v1",
        "sourceEvent": event,
        "agentRuntimeArn": cfg.agent_runtime_arn,
        "result": result,
        "completedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }

    r = requests.post(
        cfg.backend_callback_url,
        headers=headers,
        data=_safe_json_dumps(payload).encode("utf-8"),
        timeout=cfg.callback_timeout_seconds,
    )
    return r


def process_one_message(*, cfg: WorkerConfig, sqs_client: Any, msg: dict[str, Any]) -> None:
    attrs = msg.get("Attributes") or {}
    fallback_fields = {
        "message_id": msg.get("MessageId"),
        "message_group_id": attrs.get("MessageGroupId"),
        "receive_count": _parse_int(attrs.get("ApproximateReceiveCount"), default=0),
        "sent_timestamp": _parse_int(attrs.get("SentTimestamp"), default=0),
    }
    receipt_handle = msg.get("ReceiptHandle")
    if not receipt_handle:
        _log(
            logging.ERROR,
            "stage_failed",
            stage="validate",
            error_class="RuntimeError",
            error_message="ReceiptHandle missing",
            traceback="",
            **fallback_fields,
        )
        raise RuntimeError("ReceiptHandle missing")

    visibility_extended = False
    if cfg.visibility_timeout is not None:
        try:
            sqs_client.change_message_visibility(
                QueueUrl=cfg.sqs_queue_url,
                ReceiptHandle=receipt_handle,
                VisibilityTimeout=int(cfg.visibility_timeout),
            )
            visibility_extended = True
        except Exception as exc:
            _log_stage_error("change_visibility", fallback_fields, exc, level=logging.WARNING)

    body = msg.get("Body", "")
    try:
        event = _unwrap_message_body(body)
    except Exception as exc:
        _log_stage_error("parse", fallback_fields, exc)
        raise

    # backend가 현재 발행 중인 스키마(analysis.requested.v1)를 기본 지원
    analysis_result_id = event.get("analysisResultId")
    if analysis_result_id is None:
        # fallback: generic task id
        analysis_result_id = event.get("taskId")

    session_id = str(analysis_result_id) if analysis_result_id is not None else str(uuid.uuid4())
    common = _build_common_log_ctx(
        event=event,
        msg=msg,
        session_id=session_id,
        analysis_result_id=analysis_result_id,
    )

    # If pre-parse visibility extension failed, retry once with richer context fields.
    if cfg.visibility_timeout is not None and not visibility_extended:
        try:
            sqs_client.change_message_visibility(
                QueueUrl=cfg.sqs_queue_url,
                ReceiptHandle=receipt_handle,
                VisibilityTimeout=int(cfg.visibility_timeout),
            )
        except Exception as exc:
            _log_stage_error("change_visibility", common, exc, level=logging.WARNING)

    ctx: dict[str, Any]
    if isinstance(event.get("ctx"), dict):
        ctx = event["ctx"]
    else:
        ctx = event

    invoke_started = time.monotonic()
    _log(logging.INFO, "invoke_start", **common)
    try:
        result = invoke_agentcore(cfg=cfg, ctx=ctx, session_id=session_id)
    except Exception as exc:
        _log_stage_error("invoke", common, exc)
        raise
    _log(logging.INFO, "invoke_done", duration_ms=int((time.monotonic() - invoke_started) * 1000), **common)

    callback_started = time.monotonic()
    _log(logging.INFO, "callback_start", **common)
    try:
        callback_response = post_callback(cfg=cfg, event=event, result=result)
    except Exception as exc:
        _log_stage_error("callback", common, exc)
        raise
    callback_duration_ms = int((time.monotonic() - callback_started) * 1000)
    body_preview = (callback_response.text or "")[:500]
    if callback_response.status_code < 200 or callback_response.status_code >= 300:
        _log(
            logging.ERROR,
            "callback_done",
            stage="callback",
            status=callback_response.status_code,
            duration_ms=callback_duration_ms,
            body_preview=body_preview,
            **common,
        )
        _log(
            logging.ERROR,
            "stage_failed",
            stage="callback",
            error_class="RuntimeError",
            error_message=f"callback failed: status={callback_response.status_code}",
            traceback="",
            status=callback_response.status_code,
            body_preview=body_preview,
            **common,
        )
        raise RuntimeError(f"callback failed: status={callback_response.status_code}")
    _log(
        logging.INFO,
        "callback_done",
        status=callback_response.status_code,
        duration_ms=callback_duration_ms,
        **common,
    )

    _log(logging.INFO, "delete_start", **common)
    try:
        sqs_client.delete_message(QueueUrl=cfg.sqs_queue_url, ReceiptHandle=receipt_handle)
    except ClientError as exc:
        code = (((exc.response or {}).get("Error") or {}).get("Code")) if hasattr(exc, "response") else None
        message = (((exc.response or {}).get("Error") or {}).get("Message")) if hasattr(exc, "response") else None
        if code == "InvalidParameterValue" and message and "receipt handle" in message.lower() and "expired" in message.lower():
            _log(logging.WARNING, "delete_done", warning="receipt_handle_expired", **common)
        else:
            _log_stage_error("delete", common, exc)
            raise
    else:
        _log(logging.INFO, "delete_done", **common)


def _receive_messages(*, cfg: WorkerConfig, sqs_client: Any, once: bool) -> list[dict[str, Any]]:
    receive_kwargs: dict[str, Any] = {
        "QueueUrl": cfg.sqs_queue_url,
        "MaxNumberOfMessages": cfg.max_messages,
        "WaitTimeSeconds": min(cfg.long_poll_seconds, 5) if once else cfg.long_poll_seconds,
        "AttributeNames": ["All"],
        "MessageAttributeNames": ["All"],
    }
    if cfg.visibility_timeout is not None:
        receive_kwargs["VisibilityTimeout"] = cfg.visibility_timeout

    started = time.monotonic()
    _log(logging.INFO, "receive_start", once=once, wait_seconds=receive_kwargs["WaitTimeSeconds"])
    resp = sqs_client.receive_message(**receive_kwargs)
    messages = resp.get("Messages", [])
    _log(
        logging.INFO,
        "receive_done",
        once=once,
        message_count=len(messages),
        duration_ms=int((time.monotonic() - started) * 1000),
    )
    return messages


def run_forever(*, cfg: WorkerConfig) -> None:
    sqs_client = boto3.client("sqs", region_name=cfg.aws_region)

    while True:
        try:
            messages = _receive_messages(cfg=cfg, sqs_client=sqs_client, once=False)
            if not messages:
                continue

            for msg in messages:
                try:
                    process_one_message(cfg=cfg, sqs_client=sqs_client, msg=msg)
                except Exception:
                    # delete하지 않으면 visibility timeout 후 재시도 됨
                    logger.exception("failed to process message (will be retried)")

        except Exception:
            logger.exception("worker loop error")
            time.sleep(2)


def main() -> None:
    parser = argparse.ArgumentParser(description="SQS -> Bedrock AgentCore worker")
    parser.add_argument("--once", action="store_true", help="Process at most one receive batch and exit")
    args = parser.parse_args()

    log_level = os.getenv("LOG_LEVEL", "INFO").upper()
    logging.basicConfig(
        level=log_level,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%SZ",
        stream=sys.stdout,
        force=True,
    )
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(line_buffering=True)

    cfg = load_config()

    if args.once:
        sqs_client = boto3.client("sqs", region_name=cfg.aws_region)
        for msg in _receive_messages(cfg=cfg, sqs_client=sqs_client, once=True):
            process_one_message(cfg=cfg, sqs_client=sqs_client, msg=msg)
        return

    run_forever(cfg=cfg)


if __name__ == "__main__":
    main()
