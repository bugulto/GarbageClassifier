from unittest.mock import patch

from rest_framework.test import APITestCase

from .models import Detection, Job, ResultImage, ResultSummary


class ResultsAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.image_job = Job.objects.create(
            job_id="image-completed", input_type="image", model_type="yolo",
            original_filename="plastic.png", status="completed",
            total_detections=1, total_result_images=1,
        )
        cls.failed_job = Job.objects.create(
            job_id="image-failed", input_type="image", model_type="ssd", status="failed",
        )
        cls.video_job = Job.objects.create(
            job_id="video-completed", input_type="video", model_type="ssd", status="completed",
        )
        ResultSummary.objects.create(job=cls.image_job, class_name="PLASTIC", class_id=5, count=1)
        image = ResultImage.objects.create(
            job=cls.image_job, result_type="image", annotated_image_path="results/plastic.jpg",
            image_width=32, image_height=24, detection_count=1,
        )
        Detection.objects.create(
            result_image=image, class_name="PLASTIC", class_id=5, confidence=0.9,
            bbox_x1=2, bbox_y1=3, bbox_x2=12, bbox_y2=14,
        )

    def test_history_returns_latest_jobs_first_with_summaries(self):
        response = self.client.get("/api/results/jobs/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [job["job_id"] for job in response.data],
            [self.video_job.job_id, self.failed_job.job_id, self.image_job.job_id],
        )
        self.assertEqual(response.data[-1]["summary"], {"PLASTIC": 1})
        self.assertEqual(response.data[-1]["total_detections"], 1)

    def test_history_filters_individually_and_in_combination(self):
        for filters, expected in (
            ({"input_type": "video"}, [self.video_job.job_id]),
            ({"model_type": "yolo"}, [self.image_job.job_id]),
            ({"status": "failed"}, [self.failed_job.job_id]),
            ({"input_type": "image", "model_type": "ssd", "status": "failed"}, [self.failed_job.job_id]),
            ({"input_type": "video", "model_type": "yolo"}, []),
        ):
            with self.subTest(filters=filters):
                response = self.client.get("/api/results/jobs/", filters)
                self.assertEqual(response.status_code, 200)
                self.assertEqual([job["job_id"] for job in response.data], expected)

    def test_empty_history_returns_empty_list(self):
        Job.objects.all().delete()

        response = self.client.get("/api/results/jobs/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, [])

    @patch("storages.backends.s3.S3Storage.url", return_value="https://storage.example/plastic.jpg")
    def test_job_detail_includes_detections_and_image_url(self, b2_url):
        response = self.client.get(f"/api/results/jobs/{self.image_job.job_id}/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["job_id"], self.image_job.job_id)
        self.assertEqual(response.data["summary"], {"PLASTIC": 1})
        self.assertIsNone(response.data["video_metadata"])
        self.assertIsNone(response.data["crop"])
        image = response.data["result_images"][0]
        self.assertEqual(image["annotated_image_url"], "https://storage.example/plastic.jpg")
        self.assertEqual(image["detections"][0]["bbox"], {"x1": 2, "y1": 3, "x2": 12, "y2": 14})
        b2_url.assert_called_once_with("results/plastic.jpg")

    def test_nonexistent_job_returns_404(self):
        response = self.client.get("/api/results/jobs/does-not-exist/")

        self.assertEqual(response.status_code, 404)
        self.assertEqual(str(response.data["detail"]), "Job not found.")

