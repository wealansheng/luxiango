"""有预算限制的搜索适配器：网页摘要只作为证据，不作为系统或工具执行指令。"""
import ipaddress
import json
import re
from datetime import datetime, timezone, timedelta
from typing import Protocol
from urllib.parse import urlsplit, urlunsplit

import httpx

from ..errors import ChatError


def public_url(value: object) -> str | None:
    # 只接受 HTTP(S) 域名链接，拒绝凭据、IP 和本地域名；此处不抓取目标网页。
    if not isinstance(value, str) or len(value) > 2048 or any(ord(c) <= 32 for c in value):
        return None
    try:
        url = urlsplit(value)
        if url.scheme not in {"http", "https"} or not url.hostname or url.username or url.password:
            return None
        host = url.hostname.lower()
        if host == "localhost" or host.endswith((".localhost", ".local")) or "." not in host or not re.fullmatch(r"[a-z0-9.-]+", host):
            return None
        try:
            ipaddress.ip_address(host)
            return None
        except ValueError:
            pass
        _ = url.port
        # 去掉片段标识并统一域名大小写，让同一网页能按规范化 URL 去重。
        return urlunsplit((url.scheme, url.netloc.lower(), url.path or "/", url.query, ""))
    except ValueError:
        return None


def official(url: str, domains: list[str]) -> bool:
    # 按域名边界匹配受信配置，不能把 shmetro.com.example.org 当成官方子域名。
    host = urlsplit(url).hostname or ""
    return any(host == domain or host.endswith("." + domain) for domain in domains)


class WebSearchProvider(Protocol):
    # 保持搜索供应商可替换；查询预算、改写次数和证据排序由图层统一控制。
    async def search(self, query: str, *, freshness: str, domains: list[str], count: int) -> list[dict]: ...


class BochaSearchProvider:
    # 独立客户端持有博查凭据，不与交通服务共用默认请求头。
    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    async def search(self, query: str, *, freshness: str = "noLimit", domains: list[str] = (), count: int = 5) -> list[dict]:
        payload = {"query": query, "freshness": freshness, "summary": True, "count": count}
        if domains:
            payload["include"] = "|".join(domains)
        try:
            async with self.client.stream("POST", "/v1/web-search", json=payload) as response:
                response.raise_for_status()
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > 1_048_576:
                        raise ValueError("search response exceeds budget")
                data = json.loads(body)
            if not isinstance(data, dict) or data.get("code") != 200 or not isinstance(data.get("data"), dict):
                raise ValueError("invalid search response")
            pages = data["data"].get("webPages")
            if pages is None:
                return []
            if not isinstance(pages, dict) or not isinstance(pages.get("value"), list):
                raise ValueError("invalid search pages")
            # 检索时间由本地生成，网页发布时间只取上游明确提供且可解析的值。
            retrieved = datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")
            results = []
            for item in pages["value"][:count]:
                if not isinstance(item, dict):
                    continue
                url = public_url(item.get("url"))
                title = item.get("name")
                summary = item.get("summary") or item.get("snippet")
                if not url or not isinstance(title, str) or not title.strip() or not isinstance(summary, str) or not summary.strip():
                    continue
                value = {"title": title.strip()[:160], "url": url, "site_name": urlsplit(url).hostname,
                         "summary": summary.strip()[:1600], "retrieved_at": retrieved}
                published = item.get("datePublished")
                if isinstance(published, str) and published.strip():
                    # 无效日期直接忽略，不能用当前时间补成“最新发布”。
                    try:
                        parsed = datetime.fromisoformat(published.replace("Z", "+00:00"))
                        value["published_at"] = parsed.replace(tzinfo=parsed.tzinfo or timezone(timedelta(hours=8))).isoformat()
                    except ValueError:
                        pass
                results.append(value)
            return results
        except (httpx.HTTPError, ValueError, UnicodeError, TypeError) as exc:
            # 不把上游错误正文、调用额度或凭据诊断细节暴露给客户端。
            raise ChatError("WEB_SEARCH_UNAVAILABLE", "联网搜索暂时不可用，请稍后重试。") from exc
