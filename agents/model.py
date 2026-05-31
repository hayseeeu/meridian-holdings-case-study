"""Shared Bedrock model factory. Credentials come from the environment
(boto3 will pick up AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY / AWS_SESSION_TOKEN
or AWS_PROFILE). Paste them into the terminal before running.
"""

from strands.models import BedrockModel

from config import MAX_TOKENS, MODEL_ID, REGION_NAME


def build_model() -> BedrockModel:
    return BedrockModel(
        model_id=MODEL_ID,
        region_name=REGION_NAME,
        max_tokens=MAX_TOKENS,
        temperature=0.2,
    )
