"""Groq OpenAI-compatible HTTP client using httpx and Windows Credential Manager (keyring)."""

from __future__ import annotations

import json
import random
import threading
import time
from typing import Callable

import httpx
import keyring
from loguru import logger

from app.ai.prompts import build_messages
from app.config import (
    DEFAULT_GROQ_MODEL,
    GROQ_MAX_RETRIES,
    GROQ_TIMEOUT_SECONDS,
    MAX_GROQ_CONCURRENT,
)

GROQ_ENDPOINT = "https://api.groq.com/openai/v1/chat/completions"
KEYRING_SERVICE = "ClutterAI"
KEYRING_USERNAME = "groq_api_key"


class CloudUnavailable(Exception):
    """Raised when Groq cannot be reached, lacks a key, or exhausts retries."""


def get_api_key() -> str | None:
    """Read the Groq API key strictly from keyring (Windows Credential Manager)."""
    try:
        key = keyring.get_password(KEYRING_SERVICE, KEYRING_USERNAME)
    except Exception:
        return None
    cleaned = (key or "").strip()
    return cleaned or None


def set_api_key(api_key: str) -> None:
    """Store the Groq API key strictly in keyring (never in files or logs)."""
    cleaned = (api_key or "").strip()
    if not cleaned:
        raise ValueError("API key cannot be empty.")
    keyring.set_password(KEYRING_SERVICE, KEYRING_USERNAME, cleaned)


def delete_api_key() -> None:
    """Remove any stored Groq API key from keyring."""
    try:
        keyring.delete_password(KEYRING_SERVICE, KEYRING_USERNAME)
    except Exception:
        pass


def has_api_key() -> bool:
    """Return True if a non-empty Groq API key exists in keyring."""
    return get_api_key() is not None


def _parse_retry_after(header_value: str | None) -> float | None:
    if not header_value:
        return None
    try:
        seconds = float(header_value.strip())
    except ValueError:
        return None
    if seconds < 0:
        return 0.0
    return min(seconds, 60.0)


def _extract_error_code(response: httpx.Response) -> str | None:
    """Safely extract Groq error code/type without logging response body or key."""
    try:
        payload = response.json()
        err = payload.get("error") if isinstance(payload, dict) else None
        if isinstance(err, dict):
            code = err.get("code") or err.get("type")
            if isinstance(code, str):
                return code
    except Exception:
        pass
    return None


class GroqClient:
    """Calls Groq's OpenAI-compatible chat completions endpoint with strict privacy rules."""

    def __init__(
        self,
        *,
        model: str = DEFAULT_GROQ_MODEL,
        timeout_seconds: float = GROQ_TIMEOUT_SECONDS,
        max_retries: int = GROQ_MAX_RETRIES,
        max_concurrent: int = MAX_GROQ_CONCURRENT,
        transport: httpx.BaseTransport | None = None,
        backoff_base: float = 0.5,
        sleep_fn: Callable[[float], None] = time.sleep,
        jitter_fn: Callable[[], float] = lambda: random.uniform(0.0, 0.25),
        endpoint: str = GROQ_ENDPOINT,
    ) -> None:
        self._model = model
        self._timeout = timeout_seconds
        self._max_retries = max(1, max_retries)
        self._semaphore = threading.BoundedSemaphore(max(1, max_concurrent))
        self._transport = transport
        self._backoff_base = backoff_base
        self._sleep_fn = sleep_fn
        self._jitter_fn = jitter_fn
        self._endpoint = endpoint

    def _build_client(self) -> httpx.Client:
        return httpx.Client(timeout=self._timeout, transport=self._transport)

    def _post_with_retries(self, payload: dict, api_key: str) -> httpx.Response:
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        last_error: str = "Could not reach Groq."

        with self._semaphore:
            with self._build_client() as client:
                for attempt in range(1, self._max_retries + 1):
                    t0 = time.perf_counter()
                    try:
                        response = client.post(
                            self._endpoint,
                            headers=headers,
                            json=payload,
                        )
                    except httpx.TimeoutException:
                        elapsed_ms = (time.perf_counter() - t0) * 1000.0
                        logger.warning(
                            "Groq request timed out: attempt={}/{} elapsed_ms={:.1f}",
                            attempt,
                            self._max_retries,
                            elapsed_ms,
                        )
                        last_error = "Groq request timed out."
                        if attempt < self._max_retries:
                            delay = self._backoff_base * (2 ** (attempt - 1)) + self._jitter_fn()
                            self._sleep_fn(delay)
                            continue
                        raise CloudUnavailable(last_error) from None
                    except httpx.HTTPError:
                        elapsed_ms = (time.perf_counter() - t0) * 1000.0
                        logger.warning(
                            "Groq transport error: attempt={}/{} elapsed_ms={:.1f}",
                            attempt,
                            self._max_retries,
                            elapsed_ms,
                        )
                        last_error = "Can't reach Groq."
                        if attempt < self._max_retries:
                            delay = self._backoff_base * (2 ** (attempt - 1)) + self._jitter_fn()
                            self._sleep_fn(delay)
                            continue
                        raise CloudUnavailable(last_error) from None

                    elapsed_ms = (time.perf_counter() - t0) * 1000.0
                    logger.info(
                        "Groq response: status={} attempt={}/{} elapsed_ms={:.1f}",
                        response.status_code,
                        attempt,
                        self._max_retries,
                        elapsed_ms,
                    )

                    if response.status_code == 200:
                        return response

                    if response.status_code == 429 or 500 <= response.status_code < 600:
                        last_error = (
                            "Groq is busy (rate limited)."
                            if response.status_code == 429
                            else f"Groq returned server error ({response.status_code})."
                        )
                        if attempt < self._max_retries:
                            retry_after = (
                                _parse_retry_after(response.headers.get("Retry-After"))
                                if response.status_code == 429
                                else None
                            )
                            delay = (
                                retry_after
                                if retry_after is not None
                                else (self._backoff_base * (2 ** (attempt - 1)) + self._jitter_fn())
                            )
                            self._sleep_fn(delay)
                            continue
                        raise CloudUnavailable(last_error)

                    if response.status_code == 401:
                        raise CloudUnavailable("Groq rejected the API key.")

                    err_code = _extract_error_code(response)
                    if response.status_code == 404 or err_code == "model_not_found":
                        raise CloudUnavailable(
                            f"Model '{self._model}' was not found or is not available on Groq."
                        )

                    if err_code:
                        raise CloudUnavailable(
                            f"Groq returned HTTP {response.status_code} ({err_code})."
                        )
                    raise CloudUnavailable(f"Groq returned HTTP {response.status_code}.")

        raise CloudUnavailable(last_error)

    def classify_excerpt(self, excerpt: str, *, model: str | None = None) -> str:
        """Send a masked excerpt to Groq in JSON mode and return raw message content string."""
        api_key = get_api_key()
        if not api_key:
            raise CloudUnavailable("No Groq API key saved in Windows Credential Manager.")

        target_model = model or self._model
        payload = {
            "model": target_model,
            "messages": build_messages(excerpt),
            "temperature": 0.1,
            "max_completion_tokens": 1024,
            "response_format": {"type": "json_object"},
        }
        response = self._post_with_retries(payload, api_key)
        try:
            body = response.json()
            content = body["choices"][0]["message"]["content"]
            if not isinstance(content, str):
                raise ValueError("Non-string content")
            return content
        except (KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError):
            raise CloudUnavailable("Groq returned an unexpected response format.") from None

    def test_connection(self, *, model: str | None = None) -> tuple[bool, str]:
        """Verify API key and model availability using a tiny non-document ping."""
        api_key = get_api_key()
        if not api_key:
            return False, "No API key saved. Enter a Groq API key first."

        target_model = model or self._model
        prev_model = self._model
        self._model = target_model
        try:
            payload = {
                "model": target_model,
                "messages": [
                    {"role": "system", "content": 'Respond with a JSON object only: {"ok": true}'},
                    {"role": "user", "content": "ping"},
                ],
                "temperature": 0.0,
                "max_completion_tokens": 512,
                "response_format": {"type": "json_object"},
            }
            self._post_with_retries(payload, api_key)
            return True, f"Connected to Groq using model '{target_model}'."
        except CloudUnavailable as exc:
            return False, str(exc)
        finally:
            self._model = prev_model
