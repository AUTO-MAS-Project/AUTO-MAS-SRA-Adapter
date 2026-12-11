"""SRA Server 的 HTTP 客户端。

只调用公开的 ``/api/task/*`` 端点，不读写 SRA 的配置文件或私有格式。
"""

from __future__ import annotations

from typing import Any

import httpx


class SRARequestError(RuntimeError):
    """SRA Server 请求失败（连接、HTTP 状态或业务错误）。"""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class SRAClient:
    """按托管配置访问 SRA Server。"""

    def __init__(
        self, base_url: str, access_token: str = "", timeout: float = 30.0
    ) -> None:
        self._base = base_url.strip().rstrip("/")
        self._token = access_token.strip()
        self._timeout = timeout

    def _headers(self) -> dict[str, str]:
        return {"X-Access-Token": self._token} if self._token else {}

    async def _request(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        url = f"{self._base}{path}"
        try:
            async with httpx.AsyncClient(
                timeout=self._timeout, headers=self._headers()
            ) as client:
                response = await client.request(method, url, **kwargs)
        except httpx.HTTPError as error:
            raise SRARequestError(
                f"无法连接 SRA Server（{self._base}），请确认服务端已启动：{error}"
            ) from error

        try:
            payload = response.json()
        except ValueError as error:
            raise SRARequestError(
                f"SRA Server 返回了非 JSON 响应（HTTP {response.status_code}）"
            ) from error
        if not isinstance(payload, dict):
            raise SRARequestError("SRA Server 响应格式异常")

        if response.status_code >= 400:
            message = payload.get("message") or f"HTTP {response.status_code}"
            raise SRARequestError(
                f"SRA Server 请求失败：{message}", response.status_code
            )
        return payload

    async def status(self) -> dict[str, Any]:
        """读取任务状态；服务端未运行时抛出 SRARequestError。"""
        payload = await self._request("GET", "/api/task/status")
        data = payload.get("data")
        return data if isinstance(data, dict) else {}

    async def list_configs(self) -> list[str]:
        """列出 SRA 已保存的方案名。"""
        payload = await self._request("GET", "/api/configs")
        data = payload.get("data")
        if not isinstance(data, list):
            return []
        return [str(item) for item in data if isinstance(item, str)]

    async def run_config(self, name: str) -> None:
        """按方案名运行一轮任务，不写入或改动 SRA 配置。"""
        payload = await self._request(
            "POST",
            "/api/task/run",
            json={"configName": name},
        )
        if not payload.get("success", False):
            raise SRARequestError(payload.get("message") or "SRA 拒绝了启动请求")

    async def stop(self) -> None:
        """请求停止当前任务；空闲时 SRA 返回 success=false，不视为失败。"""
        try:
            await self._request("POST", "/api/task/stop")
        except SRARequestError:
            pass
