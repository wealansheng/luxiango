import asyncio
import hmac
import json
import logging
from contextlib import AsyncExitStack, aclosing, asynccontextmanager

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import ValidationError
from starlette.background import BackgroundTask

from .config import Settings
from .errors import ChatError
from .events import BusinessEvent
from .graph import ChatGraph
from .graph.human import InputRequired
from .models import create_model
from .providers.chelaile import ChelaileProvider
from .providers.upstream import ChelaileUpstream
from .providers.tencent import TencentMapProvider
from .graph.review import RouteReplyReviewer
from .schemas import ChatRequest
from .tools import create_tools
from .prompts import PLANNING_PROMPT
from .tool_log import current_tool_log_sink
from .usage import UsageMiddleware
from .usage_reporter import RedisUsageReporter
from .logging_setup import configure_logging
from .streaming import text_deltas

logger = logging.getLogger("luxiango.agents")


def event(name: str, data: dict) -> str:
    # 每个事件以空行结束；保留中文原文，便于检查流式协议中的文本内容。
    return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def failure(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"code": code, "message": message})


async def while_connected(stream, request):
    """独立监听断线，等待模型或地图期间也能取消，不必等到下一段回复到达。"""
    async def watch_disconnect():
        while not await request.is_disconnected():
            await asyncio.sleep(0.2)

    monitor = asyncio.create_task(watch_disconnect())
    pending = None
    try:
        while True:
            pending = asyncio.create_task(anext(stream))
            # 谁先结束就处理谁：断线时由 finally 取消仍在等待的上游任务。
            done, _ = await asyncio.wait({pending, monitor}, return_when=asyncio.FIRST_COMPLETED)
            if monitor in done:
                return
            try:
                yield pending.result()
            except StopAsyncIteration:
                return
    finally:
        monitor.cancel()
        if pending is not None:
            pending.cancel()
        await asyncio.gather(monitor, *([pending] if pending is not None else []), return_exceptions=True)


def create_app(settings: Settings | None = None, graph=None, reporter=None) -> FastAPI:
    configure_logging()
    # 支持注入配置、图和用量回传器，离线测试可替换外部能力而不触发真实模型或地图调用。
    settings = settings or Settings()
    semaphore = asyncio.Semaphore(settings.max_concurrent_requests)
    reporter = reporter or RedisUsageReporter(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # 内置交通与地图各自复用连接池，退出时统一关闭。
        async with AsyncExitStack() as stack:
            client = await stack.enter_async_context(httpx.AsyncClient(timeout=settings.provider_timeout_seconds))
            traffic = ChelaileUpstream(client)
            app.state.chelaile = traffic
            map_provider = None
            if settings.tencent_map_enabled and settings.tencent_map_key.get_secret_value():
                map_client = await stack.enter_async_context(httpx.AsyncClient(base_url="https://apis.map.qq.com",
                    timeout=settings.tencent_map_timeout_seconds))
                map_provider = TencentMapProvider(map_client, settings.tencent_map_key.get_secret_value())
            app.state.tencent_map = map_provider
            app.state.tool_catalog = create_tools(ChelaileProvider(traffic), map_provider or object(), settings.tencent_map_budget_seconds)
            app.state.graph = graph
            if graph is None and settings.ready:
                model = create_model(settings)
                app.state.graph = ChatGraph(model, create_tools(ChelaileProvider(traffic), map_provider,
                    settings.tencent_map_budget_seconds), settings,
                    reply_reviewer=RouteReplyReviewer(create_model(settings)))
            yield
            close = getattr(reporter, "close", None)
            if close is not None:
                await close()

    app = FastAPI(title="Luxiango Agent", lifespan=lifespan, docs_url=None, redoc_url=None)
    app.add_middleware(UsageMiddleware, reporter=reporter, model_name=settings.model_name)

    @app.get("/health/live")
    async def live():
        return {"status": "ok"}

    @app.get("/internal/v1/tools")
    async def tool_catalog(request: Request):
        secret = settings.agent_api_token.get_secret_value()
        if not secret or not hmac.compare_digest(request.headers.get("authorization", "").encode(), f"Bearer {secret}".encode()):
            return failure(401, "UNAUTHORIZED", "内部凭据无效。")
        return {"planning_prompt": PLANNING_PROMPT, "tools": [
            {"name": tool.name, "description": tool.description,
             "available": tool.name != "plan_map_route" or getattr(app.state, "tencent_map", None) is not None}
            for tool in app.state.tool_catalog]}

    @app.get("/health/ready")
    async def ready():
        # 只暴露开关和密钥是否存在，不输出密钥，也不通过付费请求探测上游。
        maps = {"enabled": settings.tencent_map_enabled, "configured": bool(settings.tencent_map_key.get_secret_value())}
        provider = getattr(app.state, "tencent_map", None)
        maps.update(provider.health() if provider is not None else {
            "status": "disabled" if not maps["enabled"] else "not_configured" if not maps["configured"] else "not_checked"})
        transit = app.state.chelaile.health()
        if maps["enabled"] and not maps["configured"]:
            return JSONResponse(status_code=503, content={"status": "not_ready", "tencent_map": maps, "chelaile": transit,
                "code": "NOT_READY", "message": "地图查询尚未配置，请完善服务端配置。"})
        if not settings.agent_api_token.get_secret_value() or not getattr(app.state, "graph", None):
            # 服务未完全就绪时仍需回传腾讯地图状态，后端服务状态页才能显示真实配置与最近调用结果。
            return JSONResponse(status_code=503, content={"status": "not_ready", "tencent_map": maps, "chelaile": transit,
                "model_configured": bool(settings.model_api_key.get_secret_value()),
                "code": "NOT_READY", "message": "请配置内部凭据及模型服务。"})
        return {"status": "ok", "model_configured": bool(settings.model_api_key.get_secret_value()),
                "tencent_map": maps, "chelaile": transit, "usage_reporting": await reporter.health()}

    @app.post("/internal/v1/chat/stream")
    async def chat(request: Request):
        secret = settings.agent_api_token.get_secret_value()
        if not secret:
            return failure(503, "NOT_READY", "服务尚未配置。")
        supplied = request.headers.get("authorization", "")
        # 使用恒定时间比较内部凭据；该接口不供小程序直接调用。
        if not hmac.compare_digest(supplied.encode(), f"Bearer {secret}".encode()):
            return failure(401, "UNAUTHORIZED", "内部凭据无效。")
        request.scope["luxiango_usage_authorized"] = True
        # 分块累计请求体，同时控制无 Content-Length 请求的实际大小。
        body = bytearray()
        async for chunk in request.stream():
            body.extend(chunk)
            # The authenticated backend adds up to 28k prompt characters, outside the public message budget.
            if len(body) > settings.max_body_bytes + 131072:
                return failure(413, "PAYLOAD_TOO_LARGE", "请求内容过大。")
        try:
            if len(body) > settings.max_body_bytes:
                try:
                    raw = json.loads(body)
                except (ValueError, UnicodeDecodeError):
                    return failure(413, "PAYLOAD_TOO_LARGE", "请求内容过大。")
                if not isinstance(raw, dict) or not isinstance(raw.get("tool_policy"), dict) or not raw["tool_policy"]:
                    return failure(413, "PAYLOAD_TOO_LARGE", "请求内容过大。")
            payload = ChatRequest.model_validate_json(body)
            if payload.tool_policy and len(json.dumps(payload.model_dump(exclude={"tool_policy"}), ensure_ascii=False).encode()) > settings.max_body_bytes:
                return failure(413, "PAYLOAD_TOO_LARGE", "请求内容过大。")
            payload.check_budget(settings)
        except ValidationError:
            return failure(400, "INVALID_REQUEST", "消息格式无效，仅支持用户和助手的文本消息。")
        except ValueError as exc:
            return failure(400, "CONTEXT_LIMIT", str(exc))
        active_graph = getattr(app.state, "graph", None)
        if active_graph is None:
            return failure(503, "NOT_READY", "模型服务尚未配置。")
        # 容量用尽立即拒绝，不让请求在服务端无限排队。
        if semaphore.locked():
            return failure(503, "SERVICE_BUSY", "服务繁忙，请稍后重试。")
        await semaphore.acquire()
        released = False

        async def release():
            # 生成器收尾和响应后台回调可能都执行，保证每轮最多归还一次额度。
            nonlocal released
            if not released:
                semaphore.release()
                released = True

        async def generate():
            # 工具日志先进入请求内收集器，再随 SSE 发给后端写入会话记录；不打印控制台。
            tool_logs = []
            tool_log_token = current_tool_log_sink.set(tool_logs.append)

            def drain_tool_logs():
                while tool_logs:
                    yield event("tool_log", tool_logs.pop(0))

            try:
                emitted = False
                async with asyncio.timeout(settings.request_timeout_seconds):
                    # aclosing 保证异常、超时和断线时进入图生成器的清理逻辑。
                    async with aclosing(active_graph.stream(payload)) as stream:
                        async with aclosing(while_connected(stream, request)) as connected:
                            async for delta in connected:
                                for chunk in drain_tool_logs():
                                    yield chunk
                                if isinstance(delta, BusinessEvent):
                                    yield event(delta.name, delta.data)
                                elif isinstance(delta, InputRequired):
                                    # 暂停后结束本次 HTTP 流并释放并发槽位，恢复状态留在内存检查点。
                                    emitted = True
                                    async for text in text_deltas(delta.question):
                                        yield event("answer_delta", {"content": text})
                                    yield event("input_required", {"question": delta.question, "fields": delta.fields,
                                                                   "resume_token": delta.resume_token, "card": delta.card})
                                else:
                                    emitted = True
                                    yield event("answer_delta", {"content": delta})
                if await request.is_disconnected():
                    return
                for chunk in drain_tool_logs():
                    yield chunk
                if not emitted:
                    raise ChatError("MODEL_UNAVAILABLE", "模型未返回有效文本，请重试。")
                yield event("done", {})
            except ChatError as exc:
                # SSE 已开始后通过业务事件报错；done 和 error 只会发送其中一个。
                for chunk in drain_tool_logs():
                    yield chunk
                yield event("error", {"code": exc.code, "message": exc.message})
            except TimeoutError:
                for chunk in drain_tool_logs():
                    yield chunk
                yield event("error", {"code": "TIMEOUT", "message": "本轮回复超时，请稍后重试。"})
            except Exception:
                # 不把原始模型异常写入响应或常规日志，以免暴露上游地址、提示词和凭据。
                logger.warning("chat_failed code=MODEL_UNAVAILABLE")
                for chunk in drain_tool_logs():
                    yield chunk
                yield event("error", {"code": "MODEL_UNAVAILABLE", "message": "模型服务暂时不可用，请稍后重试。"})
            finally:
                current_tool_log_sink.reset(tool_log_token)
                await release()

        return StreamingResponse(generate(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
                                 background=BackgroundTask(release))

    return app


app = create_app()
