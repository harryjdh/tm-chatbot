from django.urls import path

from apps.rag.views import IngestAPIView

urlpatterns = [
    path("ingest", IngestAPIView.as_view(), name="ingest"),
]
