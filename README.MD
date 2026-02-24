🚀 CSV Export Service (FastAPI + PostgreSQL + Docker)
📌 Overview

This project is a high-performance CSV export service that streams millions of database rows to a CSV file using background jobs, chunked streaming, and low memory usage.

It demonstrates:

Asynchronous background job processing

Streaming large datasets without loading into memory

Progress tracking for long-running jobs

Resumable downloads using HTTP Range requests

On-the-fly gzip compression

Job cancellation

Dockerized production-like setup with health checks and memory limits

This is designed to match real-world backend systems used in analytics, SaaS, and data platforms.

🧱 Tech Stack

Backend: FastAPI (Python)

Database: PostgreSQL 15

Containerization: Docker & Docker Compose

Streaming: Chunked file streaming + cursor-based DB reads

Compression: On-the-fly gzip using zlib

✅ Features

✅ Auto-seeds database with 10 million users on startup

✅ Start export as background job

✅ Track job progress (pending, processing, completed, failed, cancelled)

✅ Download CSV with:

Full file

Resumable downloads (Range requests)

On-the-fly gzip compression

✅ Cancel running export job

✅ Select specific columns

✅ Filter by:

country_code

subscription_tier

min_ltv

✅ Custom CSV formatting:

delimiter

quoteChar

✅ Handles multiple concurrent exports

✅ Memory limited to 150MB (enforces streaming)

✅ Health checks for both app and DB

📁 Project Structure
.
├── app/
│   ├── main.py          # FastAPI app (API + background jobs + streaming)
│   ├── db.py            # DB connection helper
│   ├── jobs.py          # In-memory job store + cancellation logic
│   └── requirements.txt
├── seeds/
│   └── init.sql         # Creates table + seeds 10M rows
├── Dockerfile
├── docker-compose.yml
├── .env.example
└── README.md
⚙️ Environment Variables

Defined in .env.example:

API_PORT=8080

DB_HOST=db
DB_PORT=5432
DB_USER=exporter
DB_PASSWORD=secret
DB_NAME=exports_db

DATABASE_URL=postgresql://exporter:secret@db:5432/exports_db

EXPORT_STORAGE_PATH=/app/exports
🐳 How to Run

From project root:

docker-compose down -v
docker-compose build --no-cache
docker-compose up -d

Check status:

docker ps
docker inspect --format='{{.State.Health.Status}}' export_app
docker inspect --format='{{.State.Health.Status}}' export_db

Both should be: healthy

🔍 Verify Database Seeding
docker exec -it export_db psql -U exporter -d exports_db
SELECT COUNT(*) FROM users;

Expected result:

10000000
📡 API Endpoints
1️⃣ Health Check
GET /health

Response:

{ "status": "ok" }
2️⃣ Start Export (Background Job)
POST /exports/csv
Optional Query Params:

country_code=US

subscription_tier=premium

min_ltv=500

columns=id,email,country_code

delimiter=|

quoteChar="

Example:

curl -X POST "http://localhost:8080/exports/csv?country_code=US&min_ltv=500&columns=id,email&delimiter=|"

Response (202):

{
  "exportId": "uuid",
  "status": "pending"
}
3️⃣ Check Export Status
GET /exports/{exportId}/status

Example:

curl http://localhost:8080/exports/<exportId>/status

Response:

{
  "exportId": "...",
  "status": "processing",
  "progress": {
    "totalRows": 10000000,
    "processedRows": 3500000,
    "percentage": 35
  },
  "error": null,
  "createdAt": "...",
  "completedAt": null,
  "cancelRequested": false
}
4️⃣ Download CSV (Supports Resume + Gzip)
Normal download:
curl -O http://localhost:8080/exports/<exportId>/download
Resumable download:
curl -H "Range: bytes=0-9999999" -O http://localhost:8080/exports/<exportId>/download
Gzip compressed download:
curl -H "Accept-Encoding: gzip" -O http://localhost:8080/exports/<exportId>/download

Headers returned:

Content-Type: text/csv

Content-Disposition: attachment; filename="export_<id>.csv"

Accept-Ranges: bytes

Content-Encoding: gzip (if requested)

5️⃣ Cancel Export
DELETE /exports/{exportId}

Example:

curl -X DELETE http://localhost:8080/exports/<exportId>

Behavior:

Stops job gracefully

Deletes partial file

Marks job as cancelled

🧠 How It Works (Internals)

Uses PostgreSQL server-side cursor to fetch rows in batches (1000 at a time)

Writes directly to CSV file (no large memory usage)

Updates progress after each batch

Download endpoint streams file in chunks

Gzip uses zlib streaming (no full file in memory)

Cancellation is checked during export loop

Memory limit enforced by Docker: 150MB

🧪 Concurrency Test

You can start 3 exports at once:

curl -X POST "http://localhost:8080/exports/csv?country_code=US"
curl -X POST "http://localhost:8080/exports/csv?min_ltv=500"
curl -X POST "http://localhost:8080/exports/csv?subscription_tier=premium"

Then poll all statuses — they will progress independently.

🛡️ Reliability & Safety

✔ Streaming prevents OOM

✔ Health checks ensure service readiness

✔ Memory limit enforces efficient implementation

✔ Non-guessable UUID export IDs

✔ Safe file handling and cleanup on cancel/failure


