import asyncio
import hmac
import json
import logging
from contextlib import aclosing, asynccontextmanager

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse
from langchain_openai import ChatOpenAI
from pydantic import ValidationError
from starlette.background import BackgroundTask

from .config import Settings
from .errors import ChatError
from .graph import ChatGraph
from .graph.human import InputRequired
from .providers.chelaile import ChelaileProvider
from .schemas import ChatRequest
from .tools import create_tools

logger = logging.getLogger("luxiango.agents")


def event(name: str, data: dict) -> str:
    return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def failure(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"code": code, "message": message})


def create_app(settings: Settings | None = None, graph=None) -> FastAPI:
    settings = settings or Settings()
    semaphore = asyncio.Semaphore(settings.max_concurrent_requests)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        headers = {}
        if settings.chelaile_api_key.get_secret_value():
            headers["X-API-Key"] = settings.chelaile_api_key.get_secret_value()
        async with httpx.AsyncClient(base_url=settings.chelaile_base_url, headers=headers,
                                     timeout=settings.provider_timeout_seconds) as client:
            app.state.graph = graph
            if graph is None and settings.ready:
                model = ChatOpenAI(model=settings.model_name, base_url=settings.model_base_url,
                                   api_key=settings.model_api_key.get_secret_value(),
                                   streaming=True, max_tokens=settings.max_output_tokens,
                                   timeout=settings.provider_timeout_seconds, max_retries=0)
                app.state.graph = ChatGraph(model, create_tools(ChelaileProvider(client)), settings)
            yield

    app = FastAPI(title="Luxiango Agent", lifespan=lifespan, docs_url=None, redoc_url=None)

    @app.get("/health/live")
    async def live():
        return {"status": "ok"}

    @app.get("/health/ready")
    async def ready():
        if not settings.agent_api_token.get_secret_value() or not getattr(app.state, "graph", None):
            return failure(503, "NOT_READY", "请配置内部凭据及模型服务。")
        return {"status": "ok"}

    @app.post("/internal/v1/chat/stream")
    async def chat(request: Request):
        secret = settings.agent_api_token.get_secret_value()
        if not secret:
            return failure(503, "NOT_READY", "服务尚未配置。")
        supplied = request.headers.get("authorization", "")
        if not hmac.compare_digest(supplied.encode(), f"Bearer {secret}".encode()):
            return failure(401, "UNAUTHORIZED", "内部凭据无效。")
        body = bytearray()
        async for chunk in request.stream():
            body.extend(chunk)
            if len(body) > settings.max_body_bytes:
                return failure(413, "PAYLOAD_TOO_LARGE", "请求内容过大。")
        try:
            payload = ChatRequest.model_validate_json(body)
            payload.check_budget(settings)
        except ValidationError:
            return failure(400, "INVALID_REQUEST", "消息格式无效，仅支持用户和助手的文本消息。")
        except ValueError as exc:
            return failure(400, "CONTEXT_LIMIT", str(exc))
        active_graph = getattr(app.state, "graph", None)
        if active_graph is None:
            return failure(503, "NOT_READY", "模型服务尚未配置。")
        if semaphore.locked():
            return failure(503, "SERVICE_BUSY", "服务繁忙，请稍后重试。")
        await semaphore.acquire()
        released = False

        async def release():
            nonlocal released
            if not released:
                semaphore.release()
                released = True

        async def generate():
            try:
                emitted = False
                async with asyncio.timeout(settings.request_timeout_seconds):
                    async with aclosing(active_graph.stream(payload)) as stream:
                        async for delta in stream:
                            if await request.is_disconnected():
                                return
                            emitted = True
                            if isinstance(delta, InputRequired):
                                yield event("answer_delta", {"content": delta.question})
                                yield event("input_required", {"question": delta.question, "fields": delta.fields,
                                                               "resume_token": delta.resume_token, "card": delta.card})
                            else:
                                yield event("answer_delta", {"content": delta})
                if not emitted:
                    raise ChatError("MODEL_UNAVAILABLE", "模型未返回有效文本，请重试。")
                yield event("done", {})
            except ChatError as exc:
                yield event("error", {"code": exc.code, "message": exc.message})
            except TimeoutError:
                yield event("error", {"code": "TIMEOUT", "message": "本轮回复超时，请稍后重试。"})
            except Exception:
                logger.warning("chat_failed code=MODEL_UNAVAILABLE")
                yield event("error", {"code": "MODEL_UNAVAILABLE", "message": "模型服务暂时不可用，请稍后重试。"})
            finally:
                await release()

        return StreamingResponse(generate(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
                                 background=BackgroundTask(release))

    return app


app = create_app()
