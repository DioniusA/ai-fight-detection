"""Хранение инцидентов: PostgreSQL (история, статус) и MinIO (клип, кадр)."""

import io

import psycopg
from minio import Minio
from minio.error import S3Error
from psycopg.rows import dict_row

SCHEMA = """
CREATE TABLE IF NOT EXISTS incidents (
    id uuid PRIMARY KEY,
    camera_id text NOT NULL,
    created_at timestamptz NOT NULL,
    fight_prob real NOT NULL,
    status text NOT NULL DEFAULT 'new',
    clip_key text NOT NULL,
    frame_key text NOT NULL
);
CREATE INDEX IF NOT EXISTS incidents_created_at ON incidents (created_at DESC);
"""
COLUMNS = (
    "id",
    "camera_id",
    "created_at",
    "fight_prob",
    "status",
    "clip_key",
    "frame_key",
)


class PostgresIncidents:
    def __init__(self, dsn: str):
        self.dsn = dsn
        with psycopg.connect(dsn) as conn:
            conn.execute(SCHEMA)

    def add(self, incident: dict) -> None:
        cols = ", ".join(COLUMNS)
        params = ", ".join(f"%({c})s" for c in COLUMNS)
        with psycopg.connect(self.dsn) as conn:
            conn.execute(f"INSERT INTO incidents ({cols}) VALUES ({params})", incident)

    def set_status(self, incident_id: str, status: str) -> bool:
        with psycopg.connect(self.dsn) as conn:
            cur = conn.execute(
                "UPDATE incidents SET status = %s WHERE id = %s", (status, incident_id)
            )
            return cur.rowcount == 1

    def list(self, limit: int) -> list[dict]:
        with psycopg.connect(self.dsn, row_factory=dict_row) as conn:
            return conn.execute(
                f"SELECT {', '.join(COLUMNS)} FROM incidents ORDER BY created_at DESC LIMIT %s",
                (limit,),
            ).fetchall()


class MinioStorage:
    def __init__(self, endpoint: str, access_key: str, secret_key: str, bucket: str):
        self.client = Minio(
            endpoint, access_key=access_key, secret_key=secret_key, secure=False
        )
        self.bucket = bucket
        if not self.client.bucket_exists(bucket):
            self.client.make_bucket(bucket)

    def put(self, key: str, data: bytes, content_type: str) -> None:
        self.client.put_object(
            self.bucket, key, io.BytesIO(data), len(data), content_type=content_type
        )

    def get(self, key: str) -> bytes | None:
        try:
            response = self.client.get_object(self.bucket, key)
        except S3Error as exc:
            if exc.code == "NoSuchKey":
                return None
            raise
        try:
            return response.read()
        finally:
            response.close()
            response.release_conn()
