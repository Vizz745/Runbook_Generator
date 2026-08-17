"""
Thin wrapper around the Gemini API so the rest of the app never talks
to the SDK directly. Swap this file out if you ever want to switch
providers (Claude / OpenAI / local Ollama) without touching pipeline code.
"""
import json
import time
import google.generativeai as genai
from google.api_core.exceptions import ResourceExhausted
from app.core.config import settings

genai.configure(api_key=settings.gemini_api_key)

_model = genai.GenerativeModel(settings.gemini_model)


def _call_with_rate_limit_retry(fn, max_retries: int = 4):
    """
    Free-tier Gemini quotas are tight (e.g. 5 requests/minute). Instead of
    crashing on a 429, wait for the retry-after the API tells us and try again.
    """
    for attempt in range(max_retries):
        try:
            return fn()
        except ResourceExhausted as e:
            wait_s = 20
            # The SDK exposes a suggested retry_delay on the underlying gRPC error when available
            metadata = getattr(e, "metadata", None) or []
            for item in metadata:
                if hasattr(item, "retry_delay"):
                    wait_s = item.retry_delay.seconds or wait_s
            if attempt == max_retries - 1:
                raise
            print(f"  [rate limit] hit quota, waiting {wait_s}s before retry ({attempt + 1}/{max_retries})...")
            time.sleep(wait_s + 2)
    raise RuntimeError("unreachable")


def generate_json(prompt: str, schema_hint: str, max_attempts: int = 3) -> dict:
    """
    Calls Gemini asking for STRICT JSON back, matching schema_hint.
    Returns a parsed dict. Retries with the parse error fed back to the model
    if the output isn't valid JSON (this happens occasionally even with
    response_mime_type="application/json", usually on longer/complex outputs).
    Raises ValueError if it still fails after max_attempts.
    """
    full_prompt = (
        f"{prompt}\n\n"
        f"Respond with ONLY valid JSON matching this shape (no markdown fences, no preamble):\n"
        f"{schema_hint}"
    )

    last_error = None
    for attempt in range(max_attempts):
        if attempt > 0:
            full_prompt_attempt = (
                f"{full_prompt}\n\n"
                f"NOTE: Your previous response failed to parse as JSON with error: "
                f"'{last_error}'. Double-check commas, brackets, and quote escaping, "
                f"and return ONLY the corrected valid JSON."
            )
        else:
            full_prompt_attempt = full_prompt

        response = _call_with_rate_limit_retry(lambda: _model.generate_content(
            full_prompt_attempt,
            generation_config={
                "response_mime_type": "application/json",
                "max_output_tokens": 8192,
            },
        ))
        text = response.text.strip()
        try:
            return json.loads(text)
        except json.JSONDecodeError as e:
            last_error = str(e)
            continue

    raise ValueError(f"Gemini did not return valid JSON after {max_attempts} attempts: {last_error}\nLast raw output: {text[:500]}")


def embed_text(text: str) -> list[float]:
    """Returns an embedding vector for a piece of text, used for the RAG layer."""
    result = _call_with_rate_limit_retry(lambda: genai.embed_content(
        model=f"models/{settings.gemini_embedding_model}",
        content=text,
    ))
    return result["embedding"]