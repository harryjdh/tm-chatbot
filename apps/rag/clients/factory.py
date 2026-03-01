from __future__ import annotations

from django.conf import settings

from apps.rag.clients.bedrock import BedrockClient
from apps.rag.clients.mock import MockBedrockClient


def get_llm_client():
    if getattr(settings, "MOCK_BEDROCK", False):
        return MockBedrockClient()
    return BedrockClient()
