import os
import tempfile

import boto3
from botocore.config import Config

from app.config import settings


class R2StorageClient:
    def __init__(self):
        self.client = boto3.client(
            service_name="s3",
            endpoint_url=settings.R2_ENDPOINT.rstrip("/"),
            aws_access_key_id=settings.R2_ACCESS_KEY_ID,
            aws_secret_access_key=settings.R2_SECRET_ACCESS_KEY,
            region_name=settings.R2_REGION,
            config=Config(
                signature_version="s3v4",
                s3={"addressing_style": "path"},
            ),
        )

    def health_check(self) -> bool:
        try:
            if settings.R2_HEALTHCHECK_BUCKET:
                self.client.head_bucket(Bucket=settings.R2_HEALTHCHECK_BUCKET)
            else:
                self.client.list_buckets()
            return True
        except Exception as exc:
            print(f"[R2] Health check failed: {exc}")
            return False

    def download_file(self, bucket_name: str, object_name: str) -> str:
        fd, path = tempfile.mkstemp(
            prefix="ingest_",
            suffix=os.path.splitext(object_name)[1],
        )
        os.close(fd)

        self.client.download_file(bucket_name, object_name, path)
        return path


storage_client = R2StorageClient()
