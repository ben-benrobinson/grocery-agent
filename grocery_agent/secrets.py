import json
import os
from functools import lru_cache

import boto3


@lru_cache(maxsize=None)
def get_secret(secret_id: str) -> str:
    region = os.environ.get("AWS_REGION", "us-east-2")
    client = boto3.client("secretsmanager", region_name=region)
    response = client.get_secret_value(SecretId=secret_id)
    value = response.get("SecretString") or response.get("SecretBinary", b"").decode()
    # If the secret is stored as a JSON object, return the first value
    try:
        parsed = json.loads(value)
        if isinstance(parsed, dict):
            return next(iter(parsed.values()))
    except (json.JSONDecodeError, StopIteration):
        pass
    return value
