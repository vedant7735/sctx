# token_analytics/retry_helper.py
import time
import random
from google.genai.errors import APIError

def retry_api_call(func, *args, **kwargs):
    max_retries = 6
    backoff = 2.0
    for attempt in range(max_retries):
        try:
            return func(*args, **kwargs)
        except APIError as e:
            status_code = getattr(e, "status_code", None) or getattr(e, "code", None)
            # 503 is Server Error, 429 is Too Many Requests / Rate Limit
            err_msg_lower = str(e).lower()
            is_transient = (
                status_code in (429, 503, 500, 502, 504) or
                "experiencing high demand" in err_msg_lower or
                "unavailable" in err_msg_lower or
                "rate limit" in err_msg_lower or
                "overloaded" in err_msg_lower
            )
            if is_transient and attempt < max_retries - 1:
                # Exponential backoff with jitter
                sleep_time = (backoff ** attempt) + random.uniform(0.5, 1.5)
                print(f"    [API Error {status_code}] Transient error: {e}. Retrying in {sleep_time:.2f}s (attempt {attempt + 1}/{max_retries})...")
                time.sleep(sleep_time)
            else:
                print(f"    [API Error {status_code}] Non-transient or exhausted retries: {e}")
                raise
        except Exception as e:
            if attempt < max_retries - 1:
                sleep_time = (backoff ** attempt) + random.uniform(0.5, 1.5)
                print(f"    [Unexpected Error] {e}. Retrying in {sleep_time:.2f}s (attempt {attempt + 1}/{max_retries})...")
                time.sleep(sleep_time)
            else:
                print(f"    [Unexpected Error] Exhausted retries: {e}")
                raise
