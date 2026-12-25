"""Shared by the connectors: one way to send a call to a client system."""
from client import clock
from agent_platform.errors import SourceUnavailable
from agent_platform.health import metrics


def call_api(source, name, send, retry, log, renew=None):
    """Send one call. `send` makes the call and returns the system's response.

    A 404 is a valid answer. Other non-200 responses are retried within both configured limits. A 401
    renews once when possible; that repeat uses another attempt. Exhaustion is never an empty success.
    """
    max_attempts = retry["max_attempts"]
    max_wait = retry["max_wait_seconds"]
    backoff = retry["backoff_seconds"]
    if not isinstance(max_attempts, int) or isinstance(max_attempts, bool) or max_attempts < 1:
        raise ValueError("retry.max_attempts must be a positive integer")
    if not isinstance(max_wait, (int, float)) or isinstance(max_wait, bool) or max_wait < 0:
        raise ValueError("retry.max_wait_seconds must be nonnegative")
    if not isinstance(backoff, (int, float)) or isinstance(backoff, bool) or backoff < 0:
        raise ValueError("retry.backoff_seconds must be nonnegative")

    waited, renewed, last_status = 0, False, None
    for attempt in range(1, max_attempts + 1):
        try:
            response = send()
        except Exception as error:
            raise SourceUnavailable(source, "client call failed") from error
        if isinstance(response, dict) and isinstance(response.get("status"), int):
            metrics.record(source, response["status"], retry=attempt > 1)
        if not isinstance(response, dict) or not isinstance(response.get("status"), int):
            raise SourceUnavailable(source, "malformed response")
        status = response["status"]
        last_status = status
        log.info("%s %s status=%s attempt=%d", source, name, status, attempt)
        if status in (200, 404):
            return response
        if status == 401 and renew and not renewed and attempt < max_attempts:
            renewed = True
            try:
                renew()
            except SourceUnavailable:
                raise
            except Exception as error:
                raise SourceUnavailable(source, "token renewal failed") from error
            continue

        if attempt == max_attempts:
            break
        requested_wait = response.get("retry_after", backoff)
        if not isinstance(requested_wait, (int, float)) or isinstance(requested_wait, bool) or requested_wait < 0:
            raise SourceUnavailable(source, "invalid retry_after")
        remaining_wait = max_wait - waited
        if remaining_wait <= 0 or requested_wait > remaining_wait:
            break
        if requested_wait:
            clock.sleep(requested_wait)
            waited += requested_wait

    log.warning("%s %s unavailable after %d attempt(s), status=%s", source, name,
                min(attempt, max_attempts), last_status)
    raise SourceUnavailable(source, "status %s after retry budget" % last_status)
