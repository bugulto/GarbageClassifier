from types import SimpleNamespace
from unittest.mock import patch

from rest_framework.test import APITestCase

from results.models import Job
from .models import RAGDocument


class ChatAPITests(APITestCase):
    @patch("chatbot.services.answer_service.ChatGoogleGenerativeAI.invoke")
    @patch("chatbot.services.embedding_service.genai.Client")
    def test_gemini_generation_failure_returns_502(self, gemini, invoke):
        job = Job.objects.create(job_id="chat-job", input_type="image", model_type="ssd")
        RAGDocument.objects.create(
            job=job, title="Empty result", text="No waste detected.", embedding=[0.1] * 768,
        )
        gemini.return_value.models.embed_content.return_value = SimpleNamespace(
            embeddings=[SimpleNamespace(values=[0.1] * 768)]
        )
        invoke.side_effect = RuntimeError("Gemini unavailable")

        response = self.client.post("/api/chat/", {
            "question": "Summarize this result.", "job_id": job.job_id,
        }, format="json")

        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.data["error"], "Failed to generate chatbot response.")
        self.assertEqual(response.data["detail"], "Gemini unavailable")
        self.assertTrue(Job.objects.filter(pk=job.pk).exists())
        self.assertEqual(RAGDocument.objects.count(), 1)
        invoke.assert_called_once()

