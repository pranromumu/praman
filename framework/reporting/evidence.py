import math

from datetime import datetime, timezone
from threading import Lock
from urllib.parse import urlsplit, urlunsplit

from framework.reporting.redaction import redact_sensitive_data


class EvidenceCollector:
    """Collect bounded, redacted diagnostic events for one test."""

    def __init__(
        self,
        max_events: int = 100,
        max_message_length: int = 1000,
    ) -> None:
        if (
            isinstance(max_events, bool)
            or not isinstance(max_events, int)
            or max_events < 1
        ):
            raise ValueError("max_events must be a positive integer.")

        if (
            isinstance(max_message_length, bool)
            or not isinstance(max_message_length, int)
            or max_message_length < 1
        ):
            raise ValueError(
                "max_message_length must be a positive integer."
            )

        self._max_events = max_events
        self._max_message_length = max_message_length
        self._events: list[dict] = []
        self._dropped_events = 0
        self._lock = Lock()


    def _sanitize_text(self, value: str) -> str:
        safe_value = redact_sensitive_data(value)

        if len(safe_value) > self._max_message_length:
            marker = "...[truncated]"

            if self._max_message_length <= len(marker):
                safe_value = marker[: self._max_message_length]
            else:
                available_length = (
                    self._max_message_length - len(marker)
                )
                safe_value = (
                    safe_value[:available_length] + marker
                )

        return safe_value


    def _sanitize_url(self, url: str) -> str:
        """Remove URL credentials, query parameters and fragments."""

        try:
            parsed = urlsplit(url)
        except ValueError:
            return "[INVALID_URL]"

        try:
            hostname = parsed.hostname
            port = parsed.port
        except ValueError:
            return "[INVALID_URL]"

        if hostname is None:
            safe_url = urlunsplit(
                (parsed.scheme, "", parsed.path, "", "")
            )
        else:
            if ":" in hostname:
                hostname = f"[{hostname}]"

            netloc = hostname

            if port is not None:
                netloc = f"{netloc}:{port}"

            safe_url = urlunsplit(
                (
                    parsed.scheme,
                    netloc,
                    parsed.path,
                    "",
                    "",
                )
            )

        return self._sanitize_text(safe_url)

    def record(
        self,
        source: str,
        event: str,
        *,
        method: str | None = None,
        url: str | None = None,
        status: int | None = None,
        duration_ms: float | None = None,
        message: str | None = None,
        error_type: str | None = None,
    ) -> None:
        """Record one diagnostic event using an explicit field allowlist."""

        if not isinstance(source, str) or not source.strip():
            raise ValueError("source must be a non-empty string.")

        if not isinstance(event, str) or not event.strip():
            raise ValueError("event must be a non-empty string.")

        record = {
            "source": self._sanitize_text(source),
            "event": self._sanitize_text(event),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

        if method is not None:
            record["method"] = self._sanitize_text(str(method).upper())

        if url is not None:
            record["url"] = self._sanitize_url(str(url))

        if status is not None:
            if (
                isinstance(status, bool)
                or not isinstance(status, int)
                or not 100 <= status <= 599
            ):
                raise ValueError(
                    "status must be an integer between 100 and 599."
                )

            record["status"] = status

        if duration_ms is not None:
            if (
                isinstance(duration_ms, bool)
                or not isinstance(duration_ms, (int, float))
            ):
                raise ValueError(
                    "duration_ms must be a finite, non-negative number."
                )

            try:
                duration_value = float(duration_ms)
            except (OverflowError, ValueError):
                raise ValueError(
                    "duration_ms must be a finite, non-negative number."
                ) from None

            if not math.isfinite(duration_value) or duration_value < 0:
                raise ValueError(
                    "duration_ms must be a finite, non-negative number."
                )

            record["duration_ms"] = round(duration_value, 3)

        if message is not None:
            record["message"] = self._sanitize_text(str(message))

        if error_type is not None:
            record["error_type"] = self._sanitize_text(str(error_type))

        with self._lock:
            if len(self._events) >= self._max_events:
                self._dropped_events += 1
                return

            self._events.append(record)

    def snapshot(self) -> dict:
        """Return a detached snapshot suitable for report serialization."""

        with self._lock:
            return {
                "events": [
                    dict(event)
                    for event in self._events
                ],
                "dropped_events": self._dropped_events,
            }
