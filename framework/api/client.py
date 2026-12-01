
from time import perf_counter
from typing import Any

from playwright.sync_api import APIRequestContext, APIResponse

from framework.reporting.evidence import EvidenceCollector


class ApiClient:
    """PRAMAN API client with optional diagnostic evidence collection."""

    def __init__(
        self,
        context: APIRequestContext,
        evidence_collector: EvidenceCollector | None = None,
    ) -> None:
        self._context = context
        self._evidence_collector = evidence_collector

    def _record_evidence(self, **kwargs: Any) -> None:
        """Record evidence without allowing diagnostics to break requests."""

        if self._evidence_collector is None:
            return

        try:
            self._evidence_collector.record(
                source="api",
                **kwargs,
            )
        except Exception:
            # Evidence collection must never change API request behavior.
            pass

    def _request(
        self,
        method: str,
        url: str,
        **kwargs: Any,
    ) -> APIResponse:
        """Execute one HTTP request and record safe diagnostic metadata."""

        started_at = perf_counter()

        try:
            response = getattr(self._context, method)(url, **kwargs)
        except Exception as exc:
            duration_ms = (perf_counter() - started_at) * 1000

            self._record_evidence(
                event="request_failed",
                method=method,
                url=url,
                duration_ms=duration_ms,
                message=str(exc),
                error_type=type(exc).__name__,
            )

            raise

        duration_ms = (perf_counter() - started_at) * 1000

        try:
            status = response.status
        except Exception:
            status = None

        self._record_evidence(
            event="response",
            method=method,
            url=url,
            status=status,
            duration_ms=duration_ms,
        )

        return response

    def get(self, url: str, **kwargs: Any) -> APIResponse:
        return self._request("get", url, **kwargs)

    def post(self, url: str, **kwargs: Any) -> APIResponse:
        return self._request("post", url, **kwargs)

    def put(self, url: str, **kwargs: Any) -> APIResponse:
        return self._request("put", url, **kwargs)

    def patch(self, url: str, **kwargs: Any) -> APIResponse:
        return self._request("patch", url, **kwargs)

    def delete(self, url: str, **kwargs: Any) -> APIResponse:
        return self._request("delete", url, **kwargs)
