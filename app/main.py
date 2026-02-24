import os
import csv
from typing import Optional, List, Iterator

from fastapi import FastAPI, BackgroundTasks, HTTPException, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse

import zlib

from db import get_connection
from jobs import create_job, get_job, set_status, set_progress, set_error, cancel_job, is_cancelled

app = FastAPI()

EXPORT_PATH = os.getenv("EXPORT_STORAGE_PATH", "/app/exports")

ALL_COLUMNS = ["id", "name", "email", "signup_date", "country_code", "subscription_tier", "lifetime_value"]


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/db-check")
def db_check():
    try:
        conn = get_connection()
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) AS count FROM users;")
        result = cur.fetchone()
        cur.close()
        conn.close()
        return {"users_count": result["count"]}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# -------------------------------
# REAL EXPORT JOB (DB → CSV)
# -------------------------------
def real_export_job(job_id: str, country_code, subscription_tier, min_ltv, columns: List[str], delimiter: str, quoteChar: str):
    conn = None
    try:
        set_status(job_id, "processing")

        conn = get_connection()
        conn.autocommit = False

        # Build WHERE clause
        where_clauses = []
        params = []

        if country_code:
            where_clauses.append("country_code = %s")
            params.append(country_code)

        if subscription_tier:
            where_clauses.append("subscription_tier = %s")
            params.append(subscription_tier)

        if min_ltv is not None:
            where_clauses.append("lifetime_value >= %s")
            params.append(min_ltv)

        where_sql = ""
        if where_clauses:
            where_sql = "WHERE " + " AND ".join(where_clauses)

        # Count total rows
        cur_count = conn.cursor()
        cur_count.execute(f"SELECT COUNT(*) AS count FROM users {where_sql}", params)
        total = cur_count.fetchone()["count"]
        cur_count.close()

        # Build SELECT
        select_cols = ", ".join(columns)
        sql = f"SELECT {select_cols} FROM users {where_sql}"

        cur = conn.cursor(name=f"export_cursor_{job_id}")
        cur.execute(sql, params)

        file_path = os.path.join(EXPORT_PATH, f"export_{job_id}.csv")

        processed = 0
        batch_size = 1000

        with open(file_path, "w", newline="", encoding="utf-8") as f:
            # ✅ USE delimiter & quoteChar HERE
            writer = csv.writer(
                f,
                delimiter=delimiter,
                quotechar=quoteChar,
                quoting=csv.QUOTE_MINIMAL
            )
            writer.writerow(columns)  # header

            while True:
                # 🔴 Check if cancelled (outer loop)
                if is_cancelled(job_id):
                    cur.close()
                    conn.close()

                    if os.path.exists(file_path):
                        os.remove(file_path)

                    return

                rows = cur.fetchmany(batch_size)
                if not rows:
                    break

                for row in rows:
                    # 🔴 Check again inside inner loop
                    if is_cancelled(job_id):
                        cur.close()
                        conn.close()

                        if os.path.exists(file_path):
                            os.remove(file_path)

                        return

                    writer.writerow(row)
                    processed += 1

                set_progress(job_id, total, processed)

        cur.close()
        conn.close()

        # Only mark completed if not cancelled
        if not is_cancelled(job_id):
            set_status(job_id, "completed")

    except Exception as e:
        if conn:
            conn.close()
        set_error(job_id, str(e))


# -------------------------------
# GZIP STREAMING ITERATOR
# -------------------------------
def gzip_file_iterator(file_path: str, chunk_size: int = 1024 * 1024) -> Iterator[bytes]:
    """
    Proper streaming gzip compressor using zlib (memory-safe).
    """
    compressor = zlib.compressobj(
        level=6,
        method=zlib.DEFLATED,
        wbits=16 + zlib.MAX_WBITS,  # gzip format
        memLevel=8,
        strategy=zlib.Z_DEFAULT_STRATEGY,
    )

    with open(file_path, "rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            compressed = compressor.compress(chunk)
            if compressed:
                yield compressed

        tail = compressor.flush()
        if tail:
            yield tail


# -------------------------------
# START EXPORT
# -------------------------------
@app.post("/exports/csv")
def start_export(
    background_tasks: BackgroundTasks,
    country_code: Optional[str] = Query(None),
    subscription_tier: Optional[str] = Query(None),
    min_ltv: Optional[float] = Query(None),
    columns: Optional[str] = Query(None),
    delimiter: Optional[str] = Query(","),
    quoteChar: Optional[str] = Query('"'),
):
    job = create_job()
    job_id = job["exportId"]

    # Handle columns
    if columns:
        cols = [c.strip() for c in columns.split(",")]
        for c in cols:
            if c not in ALL_COLUMNS:
                raise HTTPException(status_code=400, detail=f"Invalid column: {c}")
    else:
        cols = ALL_COLUMNS.copy()

    # Validate delimiter and quoteChar
    if not delimiter or len(delimiter) != 1:
        raise HTTPException(status_code=400, detail="delimiter must be a single character")

    if not quoteChar or len(quoteChar) != 1:
        raise HTTPException(status_code=400, detail="quoteChar must be a single character")

    background_tasks.add_task(
        real_export_job,
        job_id,
        country_code,
        subscription_tier,
        min_ltv,
        cols,
        delimiter,
        quoteChar,
    )

    return JSONResponse(
        status_code=202,
        content={
            "exportId": job_id,
            "status": "pending",
        },
    )


# -------------------------------
# STATUS ENDPOINT
# -------------------------------
@app.get("/exports/{export_id}/status")
def export_status(export_id: str):
    job = get_job(export_id)
    if not job:
        raise HTTPException(status_code=404, detail="Export not found")
    return job


# -------------------------------
# DOWNLOAD ENDPOINT (Range + GZIP)
# -------------------------------
@app.get("/exports/{export_id}/download")
def download_export(export_id: str, request: Request):
    job = get_job(export_id)
    if not job:
        raise HTTPException(status_code=404, detail="Export not found")

    if job["status"] != "completed":
        raise HTTPException(status_code=425, detail="Export not ready yet")

    file_path = os.path.join(EXPORT_PATH, f"export_{export_id}.csv")

    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="File not found")

    file_size = os.path.getsize(file_path)

    accept_encoding = request.headers.get("accept-encoding", "")
    wants_gzip = "gzip" in accept_encoding.lower()

    # ---- GZIP path (no Range support) ----
    if wants_gzip:
        headers = {
            "Content-Type": "text/csv",
            "Content-Disposition": f'attachment; filename="export_{export_id}.csv"',
            "Content-Encoding": "gzip",
        }

        return StreamingResponse(
            gzip_file_iterator(file_path),
            status_code=200,
            headers=headers,
            media_type="text/csv",
        )

    # ---- Non-gzip path: Range support ----
    range_header = request.headers.get("range")

    def file_iterator(start: int, end: int, chunk_size: int = 1024 * 1024):
        with open(file_path, "rb") as f:
            f.seek(start)
            bytes_left = end - start + 1
            while bytes_left > 0:
                read_size = min(chunk_size, bytes_left)
                data = f.read(read_size)
                if not data:
                    break
                yield data
                bytes_left -= len(data)

    # No Range header → full file
    if not range_header:
        headers = {
            "Content-Type": "text/csv",
            "Content-Disposition": f'attachment; filename="export_{export_id}.csv"',
            "Accept-Ranges": "bytes",
            "Content-Length": str(file_size),
        }
        return StreamingResponse(
            file_iterator(0, file_size - 1),
            status_code=200,
            headers=headers,
            media_type="text/csv",
        )

    # Parse Range header
    try:
        range_value = range_header.replace("bytes=", "")
        start_str, end_str = range_value.split("-")
        start = int(start_str)
        end = int(end_str) if end_str else file_size - 1
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid Range header")

    if start >= file_size:
        raise HTTPException(status_code=416, detail="Requested Range Not Satisfiable")

    end = min(end, file_size - 1)
    content_length = end - start + 1

    headers = {
        "Content-Range": f"bytes {start}-{end}/{file_size}",
        "Accept-Ranges": "bytes",
        "Content-Length": str(content_length),
        "Content-Type": "text/csv",
        "Content-Disposition": f'attachment; filename="export_{export_id}.csv"',
    }

    return StreamingResponse(
        file_iterator(start, end),
        status_code=206,
        headers=headers,
        media_type="text/csv",
    )


@app.delete("/exports/{export_id}", status_code=204)
def cancel_export(export_id: str):
    job = get_job(export_id)
    if not job:
        raise HTTPException(status_code=404, detail="Export not found")

    ok = cancel_job(export_id)
    if not ok:
        return

    file_path = os.path.join(EXPORT_PATH, f"export_{export_id}.csv")
    if os.path.exists(file_path):
        os.remove(file_path)

    return