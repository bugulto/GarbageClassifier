# Waste Vision

[![CI](https://github.com/bugulto/GarbageClassifier/actions/workflows/ci.yml/badge.svg)](https://github.com/bugulto/GarbageClassifier/actions/workflows/ci.yml)

Waste Vision detects waste in images and video, saves annotated results, and lets you ask questions about detection history. It supports six classes: biodegradable, cardboard, glass, metal, paper, and plastic.

[Live demo](https://waste-vision-phi.vercel.app/) · [API health](https://garbageclassifier.onrender.com/api/health/) · [Training and evaluation](./TRAINING.md)

![Waste Vision showing annotated detection results](./ss/annoted_results.png)

## Features

- Compare YOLO26 Nano, Faster R-CNN, and SSD300-VGG16 on the same input.
- Process images or sample video frames with a selected crop region and interval.
- Browse past jobs, class counts, confidence scores, and annotated images.
- Ask questions about one job or the shared history using database context and semantic retrieval.

## Try the demo

Open the [live demo](https://waste-vision-phi.vercel.app/), choose **Image** under **Try a sample**, and select **Analyse Garbage**. For video, review the crop region and snapshot interval before submitting.

The frontend runs on Vercel and the API on Render. Cold starts and service limits can affect availability. Inference may take 30 seconds or more, depending on file size and model complexity.

## Models and contributions

I fine-tuned SSD300-VGG16 and built the Django API, result persistence, Modal inference integration, and RAG/chat pipeline. I also implemented the results, history, and chat interfaces, integrated the frontend with the API, and configured deployment. [@Aarati-123](https://github.com/Aarati-123) contributed to the frontend UI and styling. Model training contributions are listed below.

| Model | Trained by | Test mAP@0.5 | Test F1 |
| :--- | :--- | ---: | ---: |
| YOLO26 Nano | [@PragsBrags](https://github.com/PragsBrags) | 0.4600 | 0.4900 |
| Faster R-CNN | [@Aarati-123](https://github.com/Aarati-123) | 0.3826 | 0.5838 |
| SSD300-VGG16 | [@bugulto](https://github.com/bugulto) | 0.3677 | 0.5256 |

These are the reported test results from model evaluation, on a 0–1 scale. See [TRAINING.md](./TRAINING.md) for dataset details, training settings, validation results, and evaluation plots. Training/evaluation scripts and downloadable model weights are not included yet.

## How it works

```mermaid
flowchart LR
    UI[React frontend] --> API[Django REST API]
    API --> GPU[Modal GPU inference]
    API --> Storage[Backblaze B2]
    API --> DB[(PostgreSQL + pgvector)]
    API --> Gemini[Gemini]
```

**Detection:** Django processes uploaded media with OpenCV and sends images or sampled video frames to Modal. The inference service loads the selected detector on demand. Django draws the returned detections, uploads annotated images to B2, and saves job details and counts in PostgreSQL. This keeps model weights out of the API process, while uploads wait for processing to finish.

**Storage:** Source files and extracted frames use local media storage. Annotated outputs use B2 object keys, with signed URLs generated when results are returned. URLs expire after one hour. B2 is required for annotated outputs, including in local development.

**Chat:** Gemini answers questions using database statistics and job summaries retrieved through pgvector. By default, global context includes overall counts, the latest 20 jobs, and up to three relevant summaries. If embedding fails, detection results are still saved, but the job may be missing from semantic retrieval.

The frontend uses React, JavaScript, and Vite. Django REST Framework handles the application API; Modal exposes the inference endpoint through FastAPI. Chat requests use DRF serializers, while upload and inference fields have manual validation.

## Local setup

### Requirements

- Node.js 22.12+ and Python 3.12+ for the frontend and Django backend. See the [Vite](https://vite.dev/blog/announcing-vite8.html) and [Django](https://docs.djangoproject.com/en/6.0/releases/6.0/) runtime requirements.
- PostgreSQL with `pgvector`, either locally or on Supabase.
- A Backblaze B2 bucket and application key with read/write access. Configure the bucket as private for signed access.
- A deployed Modal inference endpoint with weights in the `gc-models` volume. See [model_registry.py](./modal_app/inference/model_registry.py) for the expected paths. The Modal image uses Python 3.11.
- A Gemini API key with access to the configured embedding and chat models for RAG/chat.

### Backend

From the repository root:

```bash
cd backend
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

On Windows, activate the environment with `venv\Scripts\activate`.

Create `backend/.env`:

```ini
DEBUG=True
SECRET_KEY=replace-with-a-local-secret-key
DATABASE_URL=postgresql://gc_user:gc_password@localhost:5432/garbage_classifier_db

MODAL_INFERENCE_URL=https://your-modal-endpoint.modal.run
GEMINI_API_KEY=your-gemini-api-key

B2_KEY_ID=your-b2-key-id
B2_APPLICATION_KEY=your-b2-application-key
B2_BUCKET_NAME=your-bucket-name
B2_REGION=your-bucket-region
```

For a local database, run the included Compose service from `backend/`. Its development credentials match the example above:

```bash
docker compose up -d
```

For Supabase or another PostgreSQL host, use its connection URL instead. The database account must be allowed to enable the `vector` extension.

Then start Django:

```bash
python manage.py migrate
python manage.py runserver
```

### Frontend

In another terminal, from the repository root:

```bash
cd frontend
npm install
```

Create `frontend/.env`:

```ini
VITE_API_BASE_URL=http://127.0.0.1:8000/api
```

```bash
npm run dev
```

## Testing

Backend tests use an isolated local PostgreSQL/pgvector database and mock external services. From `backend/`, with the virtual environment active:

```bash
docker compose up -d
python manage.py test --settings=config.test_settings --noinput
```

From `frontend/`:

```bash
npm test
npm run lint
npm run build
```

[GitHub Actions](./.github/workflows/ci.yml) runs backend tests and frontend tests, lint, and build on pushes and pull requests. CI uses its own database and requires no service credentials or model weights.

## Deployment

For Django deployment, set `DEBUG=False`, `ALLOWED_HOSTS`, and `CORS_ALLOWED_ORIGINS`, provide service credentials, and run `python manage.py collectstatic --noinput`. Static files use WhiteNoise; HTTPS redirects, secure cookies, and HSTS are enabled when debug mode is off.

## API

| Method | Endpoint | Purpose |
| :--- | :--- | :--- |
| POST | `/api/upload/` | Process an image or video and save detections. |
| GET | `/api/results/jobs/` | List jobs; filter by `input_type`, `model_type`, or `status`. |
| GET | `/api/results/jobs/<job_id>/` | Get a job's metadata, detections, and annotated image URLs. |
| POST | `/api/chat/` | Ask a question about a job or the shared history. |
| GET | `/api/health/` | Check that the API responds; this does not check connected services. |

Uploads use multipart form data with `file`, `input_type` (`image` or `video`), and `model_type` (`yolo`, `faster_rcnn`, or `ssd`). Video also requires `interval_seconds` and pixel crop coordinates: `crop_x`, `crop_y`, `crop_width`, and `crop_height`.

Chat accepts JSON:

```json
{
  "question": "Which waste class appears most often?",
  "job_id": null
}
```

Set `job_id` to a saved job's ID to scope the question to that job.

## Screenshots

| View | Preview |
| :--- | :--- |
| Upload workspace | ![Upload workspace](./ss/upload_page.png) |
| Job history | ![Job history](./ss/history_page.png) |
| Job details and chat | ![Job details](./ss/job_specific_page.png) |
| Global chat | ![Global chat](./ss/global_chat.png) |

## Limitations

- History is shared across visitors, with no user authentication or per-user isolation. Use non-sensitive demo inputs.
- Upload processing is synchronous and depends on external services. Larger videos can take longer to process.
- Video counts are detections across sampled frames, not unique object counts.
- Detection errors and incorrect chat answers are possible. Retrieved context helps ground answers but does not prevent hallucinations.

## Next steps

- Move inference to background jobs and add progress updates.
- Add authentication and per-user history.
