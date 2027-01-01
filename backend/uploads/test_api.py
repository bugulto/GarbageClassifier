import base64
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

import cv2
import numpy as np
import requests
from botocore.exceptions import ClientError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from rest_framework.test import APITestCase

from chatbot.models import RAGDocument
from results.models import Detection, Job, ResultImage, ResultSummary


class UploadAPITests(APITestCase):
    def setUp(self):
        media = TemporaryDirectory()
        self.addCleanup(media.cleanup)
        self.media_root = Path(media.name)
        settings = override_settings(MEDIA_ROOT=media.name)
        settings.enable()
        self.addCleanup(settings.disable)

        modal = patch("inference.modal_client.requests.post")
        self.modal = modal.start()
        self.addCleanup(modal.stop)
        self.modal.side_effect = self.modal_response

        b2_save = patch("storages.backends.s3.S3Storage.save", autospec=True)
        self.b2_save = b2_save.start()
        self.addCleanup(b2_save.stop)
        self.b2_save.side_effect = lambda storage, name, content: name

        b2_url = patch("storages.backends.s3.S3Storage.url", autospec=True)
        self.b2_url = b2_url.start()
        self.addCleanup(b2_url.stop)
        self.b2_url.side_effect = lambda storage, name: f"https://storage.example/{name}"

        gemini = patch("chatbot.services.embedding_service.genai.Client")
        self.gemini = gemini.start()
        self.addCleanup(gemini.stop)
        self.embed = self.gemini.return_value.models.embed_content
        self.embed.return_value = SimpleNamespace(
            embeddings=[SimpleNamespace(values=[0.1] * 768)]
        )

    @staticmethod
    def modal_response(url, *, json, timeout):
        """Return a detection for each real image sent across the HTTP boundary."""
        results = []
        for image in json["images"]:
            decoded = cv2.imdecode(
                np.frombuffer(base64.b64decode(image["image_base64"]), dtype=np.uint8),
                cv2.IMREAD_COLOR,
            )
            height, width = decoded.shape[:2]
            results.append({
                "image_path": image["image_path"],
                "image_width": width,
                "image_height": height,
                "detections": [{
                    "class_name": "PLASTIC",
                    "class_id": 5,
                    "confidence": 0.9,
                    "bbox": {"x1": 2, "y1": 3, "x2": 12, "y2": 14},
                }],
            })
        response = Mock(spec=requests.Response)
        response.status_code = 200
        response.json.return_value = {"results": results}
        return response

    def image_upload(self, **overrides):
        success, image = cv2.imencode(".png", np.zeros((24, 32, 3), dtype=np.uint8))
        self.assertTrue(success)
        data = {
            "file": SimpleUploadedFile("plastic.png", image.tobytes(), "image/png"),
            "input_type": "image",
            "model_type": "ssd",
        }
        data.update(overrides)
        return self.client.post("/api/upload/", data, format="multipart")

    def video_upload(self):
        path = self.media_root / "sample.avi"
        writer = cv2.VideoWriter(
            str(path), cv2.VideoWriter_fourcc(*"MJPG"), 2, (32, 24)
        )
        self.assertTrue(writer.isOpened(), "The test environment needs the MJPEG codec.")
        try:
            for value in (0, 50, 100, 150):
                writer.write(np.full((24, 32, 3), value, dtype=np.uint8))
        finally:
            writer.release()
        video = path.read_bytes()
        path.unlink()
        return self.client.post("/api/upload/", {
            "file": SimpleUploadedFile("sample.avi", video, "video/x-msvideo"),
            "input_type": "video",
            "model_type": "yolo",
            "interval_seconds": 1,
            "crop_x": 4,
            "crop_y": 4,
            "crop_width": 16,
            "crop_height": 16,
        }, format="multipart")

    def assert_no_results(self):
        for model in (Job, ResultImage, Detection, ResultSummary, RAGDocument):
            self.assertFalse(model.objects.exists(), model.__name__)

    def assert_no_temporary_files(self):
        self.assertEqual([path for path in self.media_root.rglob("*") if path.is_file()], [])

    def test_image_upload_persists_results_and_cleans_source(self):
        response = self.image_upload()

        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["summary"], {"PLASTIC": 1})
        self.assertEqual(response.data["total_detections"], 1)
        self.assertEqual(response.data["total_result_images"], 1)
        job = Job.objects.get(job_id=response.data["job_id"])
        self.assertEqual((job.status, job.model_type), ("completed", "ssd"))
        self.assertEqual(job.original_filename, "plastic.png")
        image = job.result_images.get()
        self.assertEqual((image.image_width, image.image_height), (32, 24))
        detection = image.detections.get()
        self.assertEqual(detection.class_name, "PLASTIC")
        self.assertAlmostEqual(detection.confidence, 0.9)
        self.assertEqual(detection.bbox_x2, 12)
        self.assertEqual(job.summaries.get().count, 1)
        self.assertEqual(len(job.rag_document.embedding), 768)
        self.assertEqual(
            response.data["result_images"][0]["annotated_image_url"],
            f"https://storage.example/{image.annotated_image_path}",
        )
        self.b2_save.assert_called_once()
        payload = self.modal.call_args.kwargs["json"]
        self.assertEqual(payload["model_type"], "ssd")
        self.assertEqual(payload["job_id"], job.job_id)
        self.assertFalse((self.media_root / "images" / job.job_id).exists())

    def test_video_upload_extracts_crops_persists_and_cleans_frames(self):
        response = self.video_upload()

        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["summary"], {"PLASTIC": 2})
        self.assertEqual(response.data["total_result_images"], 2)
        job = Job.objects.get(job_id=response.data["job_id"])
        self.assertEqual((job.fps, job.total_frames, job.frame_interval), (2, 4, 2))
        self.assertEqual((job.crop_x, job.crop_y, job.crop_width, job.crop_height), (4, 4, 16, 16))
        images = list(job.result_images.all())
        self.assertEqual([image.timestamp_seconds for image in images], [0, 1])
        self.assertEqual([image.frame_index for image in images], [0, 2])
        self.assertTrue(all((image.image_width, image.image_height) == (16, 16) for image in images))
        self.assertEqual(Detection.objects.count(), 2)
        self.assertEqual(job.summaries.get().count, 2)
        self.assertEqual(self.b2_save.call_count, 2)
        self.assertFalse((self.media_root / "videos" / job.job_id).exists())
        self.assertFalse((self.media_root / "snapshots" / job.job_id).exists())

    def test_missing_file_returns_400_without_side_effects(self):
        response = self.client.post("/api/upload/", {
            "input_type": "image", "model_type": "ssd",
        }, format="multipart")

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["error"], "No file uploaded.")
        self.modal.assert_not_called()
        self.assert_no_results()
        self.assertEqual(list(self.media_root.iterdir()), [])

    def test_unsupported_video_content_returns_400_before_inference(self):
        response = self.client.post("/api/upload/", {
            "file": SimpleUploadedFile("notes.txt", b"not a video", "text/plain"),
            "input_type": "video", "model_type": "yolo", "interval_seconds": 1,
            "crop_x": 0, "crop_y": 0, "crop_width": 16, "crop_height": 16,
        }, format="multipart")

        self.assertEqual(response.status_code, 400)
        self.assertIn("Video preprocessing failed", response.data["error"])
        self.modal.assert_not_called()
        self.assert_no_results()
        self.assert_no_temporary_files()

    def test_invalid_model_returns_400_before_saving_file(self):
        response = self.image_upload(model_type="unknown")

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["error"], "Invalid model_type.")
        self.modal.assert_not_called()
        self.assert_no_results()
        self.assertEqual(list(self.media_root.iterdir()), [])

    def test_video_requires_interval_and_crop_parameters(self):
        for parameters, message in (
            ({}, "interval_seconds is required for video."),
            ({"interval_seconds": 1}, "Crop coordinates are required for video."),
            ({"interval_seconds": "invalid", "crop_x": 0, "crop_y": 0,
              "crop_width": 16, "crop_height": 16}, "Invalid video parameters."),
        ):
            with self.subTest(parameters=parameters):
                response = self.image_upload(input_type="video", **parameters)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.data["error"], message)
        self.modal.assert_not_called()
        self.assert_no_results()

    def test_modal_timeout_or_http_failure_returns_502_without_results(self):
        failed_response = Mock(spec=requests.Response)
        failed_response.status_code = 503
        failed_response.json.return_value = {"error": "Service unavailable"}
        for failure, message in (
            (requests.Timeout(), "Modal inference request timed out."),
            (failed_response, "Modal inference failed with status 503"),
        ):
            with self.subTest(failure=type(failure).__name__):
                self.modal.side_effect = None
                if isinstance(failure, Exception):
                    self.modal.side_effect = failure
                else:
                    self.modal.return_value = failure
                response = self.image_upload()
                self.assertEqual(response.status_code, 502)
                self.assertIn(message, response.data["error"])
                self.assert_no_results()
                self.assert_no_temporary_files()
        self.b2_save.assert_not_called()
        self.embed.assert_not_called()

    def test_video_timeout_cleans_uploaded_video_and_extracted_frames(self):
        self.modal.side_effect = requests.Timeout()

        response = self.video_upload()

        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.data["error"], "Modal inference request timed out.")
        self.assert_no_results()
        self.assert_no_temporary_files()
        self.b2_save.assert_not_called()

    def test_unexpected_failure_still_cleans_uploaded_file(self):
        self.modal.side_effect = RuntimeError("Unexpected inference failure")

        with self.assertRaisesMessage(RuntimeError, "Unexpected inference failure"):
            self.image_upload()

        self.assert_no_results()
        self.assert_no_temporary_files()

    def test_b2_failure_rolls_back_partially_saved_video_results(self):
        self.b2_save.side_effect = [
            "results/first-frame.jpg",
            ClientError({"Error": {"Code": "ServiceUnavailable", "Message": "B2 unavailable"}}, "PutObject"),
        ]

        response = self.video_upload()

        self.assertEqual(response.status_code, 500)
        self.assertIn("Failed to save results", response.data["error"])
        self.assertEqual(self.b2_save.call_count, 2)
        self.assert_no_results()
        self.assert_no_temporary_files()
        self.embed.assert_not_called()

    def test_gemini_embedding_failure_preserves_saved_results(self):
        self.embed.side_effect = RuntimeError("Gemini unavailable")

        with self.assertLogs("results.services", level="ERROR") as logs:
            response = self.image_upload()

        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["summary"], {"PLASTIC": 1})
        self.assertEqual(Job.objects.count(), 1)
        self.assertEqual(Detection.objects.count(), 1)
        self.assertFalse(RAGDocument.objects.exists())
        self.assertIn("Gemini unavailable", logs.output[0])
        self.assertFalse((self.media_root / "images" / response.data["job_id"]).exists())

