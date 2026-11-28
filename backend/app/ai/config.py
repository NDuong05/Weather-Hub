import os
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


MODELAPI_BASE_URL = 'https://modelapi.vn/v1'
DEFAULT_MODEL = 'gpt-6-luna'
DEFAULT_MAX_OUTPUT_TOKENS = 1024
MIN_OUTPUT_TOKENS = 256
DEFAULT_TIMEOUT_SECONDS = 25

PROVIDER_BASE_URLS = {
    'default': MODELAPI_BASE_URL,
    'modelapi': MODELAPI_BASE_URL,
    'openai': 'https://api.openai.com/v1',
    'gemini': 'https://generativelanguage.googleapis.com/v1beta/openai',
    'openrouter': 'https://openrouter.ai/api/v1',
    'groq': 'https://api.groq.com/openai/v1',
    'mistral': 'https://api.mistral.ai/v1',
}


class AISettings(BaseSettings):
    model_config = SettingsConfigDict(env_file='.env', env_prefix='AI_', extra='ignore')

    base_url: str = PROVIDER_BASE_URLS['modelapi']
    api_key: SecretStr | None = None
    model: str = Field(default=DEFAULT_MODEL, min_length=1)
    reasoning_effort: Literal['low', 'medium', 'high'] = 'low'
    timeout_seconds: float = Field(default=DEFAULT_TIMEOUT_SECONDS, gt=0, le=120)
    max_output_tokens: int = Field(default=DEFAULT_MAX_OUTPUT_TOKENS, ge=MIN_OUTPUT_TOKENS, le=4096)

    @field_validator('base_url')
    @classmethod
    def validate_base_url(cls, value):
        parsed = urlsplit(value)
        parsed.port  # Validate malformed ports before constructing an HTTP request.
        if (parsed.scheme != 'https' or not parsed.hostname or parsed.username
                or parsed.password or parsed.query or parsed.fragment):
            raise ValueError('AI_BASE_URL must be HTTPS without credentials, query or fragment.')
        return value.rstrip('/')


def era_settings_kwargs(policy: dict) -> dict:
    settings = {
        'base_url': policy.get('base_url') or PROVIDER_BASE_URLS.get(policy.get('provider_preset'), MODELAPI_BASE_URL),
        'model': policy.get('model') or DEFAULT_MODEL,
        'reasoning_effort': policy.get('reasoning_effort') or 'low',
        # Older Admin policies allowed values below the current minimum.
        'max_output_tokens': max(MIN_OUTPUT_TOKENS, policy.get('max_output_tokens') or DEFAULT_MAX_OUTPUT_TOKENS),
        'timeout_seconds': policy.get('timeout_seconds') or DEFAULT_TIMEOUT_SECONDS,
    }
    if key := policy.get('api_key_override'):
        settings['api_key'] = key
    return settings


def era_key_source(policy: dict) -> str:
    if policy.get('api_key_override'):
        return 'admin_override'
    return 'environment' if 'AI_API_KEY' in os.environ else 'env_file'


def era_settings_status(settings: AISettings, policy: dict) -> dict:
    return {
        'base_url': settings.base_url,
        'model': settings.model,
        'reasoning_effort': settings.reasoning_effort,
        'max_output_tokens': settings.max_output_tokens,
        'timeout_seconds': settings.timeout_seconds,
        'configured': bool(settings.api_key and settings.api_key.get_secret_value().strip()),
        'key_source': era_key_source(policy),
    }
