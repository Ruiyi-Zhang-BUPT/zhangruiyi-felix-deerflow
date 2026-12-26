"""DeerFlow 上游边界：降级桩与真实部署的只读健康检查（v0.1）。"""

from __future__ import annotations

import http.client
import json
import urllib.error
import urllib.request
from copy import deepcopy
from typing import Any, Protocol, runtime_checkable
from urllib.parse import urlsplit

__all__ = [
    "DeerFlowUnavailable",
    "DeerFlowUpstream",
    "HttpDeerFlow",
    "StubDeerFlow",
]


class DeerFlowUnavailable(RuntimeError):
    """DeerFlow 上游不可达，或 ``/health/ready`` 未返回 HTTP 200。"""


@runtime_checkable
class DeerFlowUpstream(Protocol):
    """DeerFlow 研究能力的上游边界。"""

    def health(self) -> dict:
        """Return a health summary; raise ``DeerFlowUnavailable`` when unhealthy."""
        ...

    def run_research(self, topic: str, context: dict | None = None) -> dict:
        """Run a research request and return a result with ``thread_id``/``text``/``engine``."""
        ...


class StubDeerFlow:
    """LLM 网关不可用时的确定性降级桩（ADR-0003）；输出固定标注 ``engine=stub``。"""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def health(self) -> dict:
        """Return the deterministic stub health payload (no network access)."""
        return {"status": "ok", "engine": "stub"}

    def run_research(self, topic: str, context: dict | None = None) -> dict:
        """Record the call and return a deterministic ``engine=stub`` research result."""
        self.calls.append({"topic": topic, "context": deepcopy(context)})
        return {
            "thread_id": "stub-0001",
            "text": f"[stub] 研究报告：{topic}",
            "engine": "stub",
        }


class HttpDeerFlow:
    """真实 DeerFlow 部署；v0.1 只实现 ``GET /health/ready``，不发起真实研究 run。"""

    def __init__(self, base_url: str, timeout: float = 5.0) -> None:
        """Accept only http(s) base URLs with a host; reject anything else clearly."""
        normalized = str(base_url).rstrip("/")
        try:
            parts = urlsplit(normalized)
            hostname = parts.hostname
            _ = parts.port  # 触发非法端口的 ValueError，统一转为 DeerFlowUnavailable
        except ValueError as exc:
            raise DeerFlowUnavailable(
                f"DeerFlow base_url is not a valid http(s) URL: {normalized!r}: {exc}"
            ) from exc
        if (
            parts.scheme.lower() not in ("http", "https")
            or not parts.netloc
            or not hostname
        ):
            raise DeerFlowUnavailable(
                f"DeerFlow base_url must be an http(s) URL with a host: {normalized!r}"
            )
        self.base_url = normalized
        self.timeout = float(timeout)

    def health(self) -> dict:
        """GET ``{base_url}/health/ready``；200 返回 ok 摘要，其余情况抛异常。"""
        url = f"{self.base_url}/health/ready"
        try:
            with urllib.request.urlopen(url, timeout=self.timeout) as response:
                status = int(response.status)
                raw = response.read()
        except urllib.error.HTTPError as exc:
            raise DeerFlowUnavailable(
                f"DeerFlow health check returned HTTP {exc.code}: {url}"
            ) from exc
        except (
            urllib.error.URLError,
            http.client.HTTPException,
            TimeoutError,
            OSError,
            ValueError,
            TypeError,
        ) as exc:
            raise DeerFlowUnavailable(
                f"DeerFlow health check failed: {url}: {exc}"
            ) from exc

        if status != 200:
            raise DeerFlowUnavailable(
                f"DeerFlow health check returned HTTP {status}: {url}"
            )

        result: dict[str, Any] = {
            "status": "ok",
            "http_status": status,
            "base_url": self.base_url,
        }
        try:
            detail = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            detail = None
        if isinstance(detail, dict):
            result["detail"] = detail
        return result

    def run_research(self, topic: str, context: dict | None = None) -> dict:
        """Raise ``NotImplementedError``: v0.1 only implements the health check."""
        raise NotImplementedError(
            "HttpDeerFlow.run_research 不在 v0.1 范围；确定性验收请使用 StubDeerFlow"
        )
