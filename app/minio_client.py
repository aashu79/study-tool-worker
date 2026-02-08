import os
import tempfile
from minio import Minio
from app.config import settings


class MinioClient:
    def __init__(self):
        self.client = Minio(
            endpoint=settings.MINIO_ENDPOINT,       # minio_server:9000
            access_key=settings.MINIO_ACCESS_KEY,
            secret_key=settings.MINIO_SECRET_KEY,
            secure=False,
        )

        # ✅ FORCE PATH-STYLE (THIS IS THE REAL FIX)
        self.client._base_url.bucket_lookup = "path"

    def health_check(self) -> bool:
        try:
            self.client.list_buckets()
            return True
        except Exception as e:
            print(f"[MinIO] Health check failed: {e}")
            return False

    def download_file(self, bucket_name: str, object_name: str) -> str:
        fd, path = tempfile.mkstemp(
            prefix="ingest_",
            suffix=os.path.splitext(object_name)[1],
        )
        os.close(fd)

        self.client.fget_object(bucket_name, object_name, path)
        return path


minio_client = MinioClient()
