# FreshKeep — Smart Grocery Scanner & Expiry Tracker

A full-stack **Python (FastAPI + SQLite)** and **React (TypeScript + Vite + Tailwind CSS)** web application for scanning groceries, tracking expiry dates, detecting unbranded items on camera, and receiving expiry reminders.

## Features

- **Two-Step Barcode & Expiry Date Camera Scanner**:
  - **Step 1 — Scan Barcode / QR Code**: Scans grocery barcodes (`EAN-13`, `EAN-8`, `UPC-A`, `UPC-E`, `Code-128`) and `QR` codes to load Product Name, Brand, Category, and Storage Instructions (without guessing a typical shelf life).
  - **Step 2 — Scan Printed Expiry Date (OCR)**: Separate camera/photo OCR scanner (powered by local `tesseract.js` + optional Gemini Vision OCR) that reads `EXP / Best Before / Use By` dates directly off the package and stores the scanned expiry date.
- **Storage Instructions for Every Item**: Dedicated **Storage Location & Instructions** section on every item—branded or unbranded, barcoded or not, expiring or non-expiring—auto-populated from product catalogs/guidelines and fully editable.
- **Smart Catalog + Manual Entry Fallback**: Queries Open Food Facts and your local saved catalog. When a barcode/QR isn't found, seamlessly prompts you to enter **Product Brand, Name, Expiry Date, Storage Location, and Quantity**—and remembers that code for future scans.
- **Non-Expiring Products**: Dedicated **"Product does not expire"** toggle for items like honey, salt, sugar, vinegar, or dry staples.
- **Unbranded Item Camera Detection + Shelf-Life Guide**:
  - Hybrid engine: works out-of-the-box offline with **TensorFlow.js MobileNet** in the browser, and upgrades automatically to **Gemini 2.5 Flash Vision** if you add an optional Gemini API key in Settings.
  - Asks you to **confirm** the detected item, or lets you reject and **search usual shelf life** across Counter, Fridge, Pantry, and Freezer (covering bread, meats, poultry, seafood, dairy, fruits, vegetables, and dry goods).
- **Expiry Reminders**:
  - In-app **Alert Center** + urgent dashboard banner.
  - Native **Browser Desktop Notifications**.
  - Optional **SMTP Email Reminders** (configurable with a one-click test email button in Settings).
- **Light & Dark Mode**: Instant theme toggle with saved preference.

## Quick Start

### Option 1: Start Both Servers Together
```bash
chmod +x start.sh
./start.sh
```
Then open **http://localhost:5173** in your browser.

### Option 2: Run Backend & Frontend Separately

**1. Backend (FastAPI on port 8000):**
```bash
backend/.venv/bin/uvicorn backend.app.main:app --reload --port 8000
```

**2. Frontend (Vite React on port 5173):**
```bash
cd frontend
npm run dev
```

## Run with Docker

FreshKeep packages both the FastAPI backend and the compiled React SPA into a single production container (listening on port `8080` by default) with a persistent Docker volume for SQLite data.

1. *(Optional)* Copy `.env.example` to `.env` and fill in any optional settings (such as `GEMINI_API_KEY` or SMTP credentials):
   ```bash
   cp .env.example .env
   ```
2. Build and start the container with Docker Compose:
   ```bash
   make docker-run
   ```
   Then open **http://localhost:8080** in your browser.
3. Stop the container when finished:
   ```bash
   make docker-down
   ```

To build the Docker image directly without Compose, run `make docker-build`.

## Deploy to Google Cloud Run

You can build and deploy FreshKeep directly to **Google Cloud Run** using the included `Makefile` and Google Cloud Build (works identically on Apple Silicon and Intel Macs without local cross-compilation).

### Prerequisites
- [Google Cloud CLI (`gcloud`)](https://cloud.google.com/sdk/docs/install) installed and authenticated (`gcloud auth login`)
- A Google Cloud project with billing enabled

### 1. One-Time GCP Project Setup
Enable the required APIs (`run.googleapis.com`, `artifactregistry.googleapis.com`, `cloudbuild.googleapis.com`) and create the Artifact Registry Docker repository (defaults to `REGION=asia-southeast1`):
```bash
make gcp-setup PROJECT_ID=your-gcp-project-id
```

### 2. Build & Deploy
Build the container remotely with Cloud Build and deploy it to Cloud Run:
```bash
make deploy PROJECT_ID=your-gcp-project-id
```

To pass an optional Gemini API key (or custom region/resources), supply them as Make variables or in `.env`:
```bash
make deploy PROJECT_ID=your-gcp-project-id REGION=asia-southeast1 GEMINI_API_KEY=your-gemini-key
```

### 3. Useful Cloud Run Commands
```bash
make gcp-url PROJECT_ID=your-gcp-project-id      # Print the deployed HTTPS URL
make gcp-logs PROJECT_ID=your-gcp-project-id     # Read recent Cloud Run service logs
make gcp-destroy PROJECT_ID=your-gcp-project-id  # Delete the Cloud Run service
make help                                        # List all targets and configurable defaults
```

> **Note on Data Persistence in Cloud Run:** By default, the container uses an embedded SQLite database stored inside the container filesystem. Because Cloud Run containers are stateless and have an **ephemeral filesystem**, data written to local SQLite will reset when instances scale to zero, restart, or redeploy. For persistent production storage across restarts, configure `DATABASE_URL` to point to a managed database (such as **Cloud SQL** for PostgreSQL/MySQL) or mount a persistent volume (such as **Cloud Storage FUSE** for SQLite with `MAX_INSTANCES=1`), and pass `DATABASE_URL=...` during `make deploy`.
