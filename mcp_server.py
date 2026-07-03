#!/usr/bin/env python3
"""
Mem0 MCP Server — 为 TRAE / AI 编程助手提供长期记忆能力
支持 Mem0 原生三层记忆：User（用户级）/ Session（会话级）/ Agent（智能体级）
通过 MCP 协议暴露 save_memory / search_memories / get_all_memories / delete_memory 四个工具

兼容 Mem0 v2.0 API（返回格式为 {"results": [...]}）
"""

import os
import sys
import json
import logging
import traceback
from typing import Any

from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import Tool, TextContent

from mem0 import Memory

# ---------------------------------------------------------------------------
# 日志
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    stream=sys.stderr,  # 输出到 stderr 避免干扰 stdio 协议
)
logger = logging.getLogger("mem0-mcp")

# ---------------------------------------------------------------------------
# Mem0 配置 — 全部从环境变量读取
# ---------------------------------------------------------------------------

def build_mem0_config() -> dict:
    """根据环境变量构建 Mem0 配置，支持 OpenAI / Ollama / 自定义兼容端点"""

    llm_provider = os.getenv("MEM0_LLM_PROVIDER", "openai")
    llm_model = os.getenv("MEM0_LLM_MODEL", "gpt-4o-mini")
    llm_api_key = os.getenv("MEM0_LLM_API_KEY", "")
    llm_base_url = os.getenv("MEM0_LLM_BASE_URL", "")

    embed_provider = os.getenv("MEM0_EMBED_PROVIDER", llm_provider)
    embed_model = os.getenv("MEM0_EMBED_MODEL", "text-embedding-3-small")
    embed_api_key = os.getenv("MEM0_EMBED_API_KEY", llm_api_key)
    embed_base_url = os.getenv("MEM0_EMBED_BASE_URL", llm_base_url)

    chroma_path = os.getenv("MEM0_CHROMA_PATH", "/app/data/chroma_db")

    llm_config: dict[str, Any] = {
        "provider": llm_provider,
        "config": {
            "model": llm_model,
        },
    }
    if llm_api_key:
        llm_config["config"]["api_key"] = llm_api_key
    if llm_base_url:
        llm_config["config"]["openai_base_url"] = llm_base_url

    embedder_config: dict[str, Any] = {
        "provider": embed_provider,
        "config": {
            "model": embed_model,
        },
    }
    if embed_api_key:
        embedder_config["config"]["api_key"] = embed_api_key
    if embed_base_url:
        embedder_config["config"]["openai_base_url"] = embed_base_url

    return {
        "llm": llm_config,
        "embedder": embedder_config,
        "vector_store": {
            "provider": "chroma",
            "config": {
                "collection_name": "mem0_mcp_memories",
                "path": chroma_path,
            },
        },
        "version": "v1.1",
    }


# ---------------------------------------------------------------------------
# 初始化 Mem0
# ---------------------------------------------------------------------------
config = build_mem0_config()
logger.info(f"Mem0 LLM: {config['llm']['provider']}/{config['llm']['config']['model']}")
logger.info(f"Mem0 Embedder: {config['embedder']['provider']}/{config['embedder']['config']['model']}")
logger.info(f"Mem0 Vector Store: chroma @ {config['vector_store']['config']['path']}")

memory = Memory.from_config(config)

# ---------------------------------------------------------------------------
# MCP Server
# ---------------------------------------------------------------------------
server = Server("mem0-mcp")

# 固定标识
DEFAULT_USER = "pm_user"
DEFAULT_AGENT = "trae_pm_assistant"


@server.list_tools()
async def list_tools() -> list[Tool]:
    return [
        Tool(
            name="save_memory",
            description=(
                "保存一条记忆到 Mem0 长期记忆库，支持三层记忆模型。\n"
                "三层说明：\n"
                "- user 层：用户身份、偏好、产品哲学、长期项目上下文（跨会话持久）\n"
                "- session 层：当前会话讨论主题、临时决策、活跃问题（会话内有效）\n"
                "- agent 层：AI 如何更好地服务该用户（学习到的沟通模式、输出偏好）\n"
                "记忆内容应在开头标注分类标签，如 [产品决策] [用户洞察] 等。"
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "content": {
                        "type": "string",
                        "description": "记忆内容，开头标注分类：[产品决策]/[需求演进]/[用户洞察]/[项目上下文]/[竞品参考]/[个人偏好]",
                    },
                    "user_id": {
                        "type": "string",
                        "description": "用户标识，默认 'pm_user'",
                        "default": DEFAULT_USER,
                    },
                    "agent_id": {
                        "type": "string",
                        "description": "AI 智能体标识，用于学习如何服务该用户，默认 'trae_pm_assistant'",
                        "default": DEFAULT_AGENT,
                    },
                    "run_id": {
                        "type": "string",
                        "description": "会话标识，用于标记当前会话的临时记忆。不填则存为 user 层永久记忆",
                    },
                },
                "required": ["content"],
            },
        ),
        Tool(
            name="search_memories",
            description=(
                "语义搜索记忆库，支持按三层过滤。\n"
                "搜索策略：\n"
                "- 了解用户偏好和决策 → 默认过滤（user 层）\n"
                "- 回顾当前会话上下文 → 传入 run_id\n"
                "- 了解 AI 应如何沟通 → 传入 agent_id 过滤"
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "搜索查询，自然语言或关键词",
                    },
                    "user_id": {
                        "type": "string",
                        "description": "用户标识，默认 'pm_user'",
                        "default": DEFAULT_USER,
                    },
                    "agent_id": {
                        "type": "string",
                        "description": "按智能体过滤，用于查询 AI 学习到的沟通模式",
                    },
                    "run_id": {
                        "type": "string",
                        "description": "按会话过滤，用于查询当前会话的临时记忆",
                    },
                    "top_k": {
                        "type": "integer",
                        "description": "返回最相关的记忆数量，默认 5",
                        "default": 5,
                    },
                },
                "required": ["query"],
            },
        ),
        Tool(
            name="get_all_memories",
            description="获取指定用户的所有记忆，用于全面了解用户画像和历史决策",
            inputSchema={
                "type": "object",
                "properties": {
                    "user_id": {
                        "type": "string",
                        "description": "用户标识，默认 'pm_user'",
                        "default": DEFAULT_USER,
                    },
                    "agent_id": {
                        "type": "string",
                        "description": "按智能体过滤",
                    },
                    "run_id": {
                        "type": "string",
                        "description": "按会话过滤",
                    },
                },
            },
        ),
        Tool(
            name="delete_memory",
            description="删除指定的一条记忆",
            inputSchema={
                "type": "object",
                "properties": {
                    "memory_id": {
                        "type": "string",
                        "description": "要删除的记忆 ID（从 get_all_memories 或 search_memories 返回结果中获取）",
                    },
                },
                "required": ["memory_id"],
            },
        ),
    ]


def _build_filters(arguments: dict) -> dict:
    """构建 Mem0 查询过滤条件"""
    filters: dict[str, str] = {}
    if arguments.get("user_id"):
        filters["user_id"] = arguments["user_id"]
    if arguments.get("agent_id"):
        filters["agent_id"] = arguments["agent_id"]
    if arguments.get("run_id"):
        filters["run_id"] = arguments["run_id"]
    return filters


def _unwrap_v2_results(data: Any) -> Any:
    """兼容 Mem0 v2.0 API：自动从 {"results": [...]} 中提取列表"""
    if isinstance(data, dict) and "results" in data:
        return data["results"]
    return data


@server.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent]:
    try:
        if name == "save_memory":
            content = arguments["content"]
            user_id = arguments.get("user_id", DEFAULT_USER)
            agent_id = arguments.get("agent_id", DEFAULT_AGENT)
            run_id = arguments.get("run_id")

            kwargs: dict[str, Any] = {"user_id": user_id, "agent_id": agent_id}
            if run_id:
                kwargs["run_id"] = run_id

            logger.info(f"save_memory: user={user_id}, agent={agent_id}, run={run_id}")
            result = memory.add(content, **kwargs)
            # v2.0 返回 {"results": [...]}，提取为列表
            result = _unwrap_v2_results(result)
            scope = f"session={run_id}" if run_id else f"user={user_id}"
            logger.info(f"Saved memory [{scope}] agent={agent_id}: {len(result) if isinstance(result, list) else 1} entries")
            return [TextContent(type="text", text=json.dumps(result, ensure_ascii=False, indent=2))]

        elif name == "search_memories":
            query = arguments["query"]
            top_k = arguments.get("top_k", 5)
            filters = _build_filters(arguments)
            logger.info(f"search_memories: query='{query[:50]}', filters={filters}, top_k={top_k}")
            results = memory.search(query, filters=filters, limit=top_k)
            results = _unwrap_v2_results(results)
            logger.info(f"search_memories: found {len(results) if isinstance(results, list) else '?'} results")
            return [TextContent(type="text", text=json.dumps(results, ensure_ascii=False, indent=2))]

        elif name == "get_all_memories":
            filters = _build_filters(arguments)
            logger.info(f"get_all_memories: filters={filters}")
            results = memory.get_all(filters=filters)
            results = _unwrap_v2_results(results)
            logger.info(f"get_all_memories: found {len(results) if isinstance(results, list) else '?'} results")
            return [TextContent(type="text", text=json.dumps(results, ensure_ascii=False, indent=2))]

        elif name == "delete_memory":
            memory_id = arguments["memory_id"]
            logger.info(f"delete_memory: id={memory_id}")
            memory.delete(memory_id)
            logger.info(f"delete_memory: deleted {memory_id}")
            return [TextContent(type="text", text=json.dumps({"status": "deleted", "memory_id": memory_id}))]

        else:
            logger.warning(f"Unknown tool: {name}")
            return [TextContent(type="text", text=f"Unknown tool: {name}")]

    except Exception as e:
        logger.error(f"Error in tool '{name}': {type(e).__name__}: {e}")
        logger.error(f"Traceback:\n{traceback.format_exc()}")
        return [TextContent(type="text", text=json.dumps({"error": str(e)}))]


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------
async def main():
    transport = os.getenv("MCP_TRANSPORT", "stdio")
    if transport == "sse":
        from mcp.server.sse import SseServerTransport
        from starlette.applications import Starlette
        from starlette.routing import Route
        import uvicorn

        host = os.getenv("MCP_HOST", "0.0.0.0")
        port = int(os.getenv("MCP_PORT", "8050"))

        sse = SseServerTransport("/messages")

        async def handle_sse(request):
            async with sse.connect_sse(
                request.scope, request.receive, request._send
            ) as streams:
                await server.run(streams[0], streams[1], server.create_initialization_options())

        app = Starlette(
            routes=[
                Route("/sse", endpoint=handle_sse),
            ]
        )

        logger.info(f"Mem0 MCP Server starting on {host}:{port} (SSE mode)")
        config = uvicorn.Config(app, host=host, port=port, log_level="info")
        server_uvicorn = uvicorn.Server(config)
        await server_uvicorn.serve()

    else:
        logger.info("Mem0 MCP Server starting (stdio mode)")
        async with stdio_server() as (read_stream, write_stream):
            await server.run(read_stream, write_stream, server.create_initialization_options())


if __name__ == "__main__":
    import asyncio
    asyncio.run(main())