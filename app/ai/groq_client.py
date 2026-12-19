"""Groq HTTP client with structured JSON output, timeout, and exponential backoff."""

from __future__ import annotations


class GroqClient:
    """Talks to Groq API using API key stored in Windows Credential Manager (keyring)."""
