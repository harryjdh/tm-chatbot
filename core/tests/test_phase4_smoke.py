from django.core.management import call_command
from django.test import TestCase

from rest_framework.test import APIClient

from core.auth import CognitoUser
from quests.models import UserQuest


class Phase4SmokeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_quests", email="test@example.com")
        call_command("seed_psy_questions")
        call_command("load_egogram_types")

    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(user=CognitoUser(sub="test-sub", email="test@example.com"))

    def test_app_settings_public(self):
        client = APIClient()
        resp = client.get("/api/app-settings/public")
        self.assertEqual(resp.status_code, 200)

    def test_home(self):
        resp = self.client.get("/api/home")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("user", resp.data)
        self.assertIn("dailyQuests", resp.data)

    def test_quests_get(self):
        resp = self.client.get("/api/quests", {"date": "2026-02-12"})
        self.assertEqual(resp.status_code, 200)
        self.assertIn("daily", resp.data)
        self.assertIn("weekly", resp.data)

    def test_quests_patch_status(self):
        uq = UserQuest.objects.order_by("id").first()
        self.assertIsNotNone(uq)
        resp = self.client.patch(
            f"/api/quests/{uq.id}",
            {"status": "completed"},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data.get("status"), "completed")

    def test_psy_submit(self):
        payload = {
            "sessionId": None,
            "answers": [
                {"questionId": 1, "value": 3},
                {"questionId": 2, "value": 4},
                {"questionId": 3, "value": 2},
            ],
        }
        resp = self.client.post("/api/psy-test/submit", payload, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("analysisResultId", resp.data)
        self.assertIn("redirectPath", resp.data)

    def test_self_check_submit(self):
        payload = {
            "hobby": "reading",
            "sleepPattern": "night",
            "exerciseFlag": True,
            "exercisePerWeek": 3,
            "exerciseType": "run",
            "petType": "cat",
            "mbti": "INTJ",
            "outingPerWeek": 2,
            "speechAudioPath": None,
            "selfIntroDocPath": None,
        }
        resp = self.client.post("/api/self-check/submit", payload, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("selfCheckId", resp.data)
