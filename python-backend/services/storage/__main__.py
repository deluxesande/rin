# Setup step: python -m services.storage creates the bucket (Compose runs it before the API and workers start)
from services.storage.s3 import check_config, ensure_bucket

check_config()
ensure_bucket()
print("bucket ready")
