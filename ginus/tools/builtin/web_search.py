"""Search the web through the configured Tavily integration."""

import asyncio
import logging

from langchain_tavily import TavilySearch
from langchain_tavily._utilities import TavilySearchAPIWrapper

from ginus.tools.errors import ToolError, ToolResult, ok_result, tool_error
from ginus.tools.schemas import WebSearchArgs

logger = logging.getLogger("ginus.tools.web_search")


async def web_search(args: WebSearchArgs, runtime) -> ToolResult:
    api_key = runtime.credential("web_search", "tavily")
    if not api_key:
        return tool_error(
            "credential_missing", detail="Tavily API key is not configured."
        )
    logger.info(f"[tool:web_search] args: {args}")

    try:
        tool = TavilySearch(
            api_wrapper=TavilySearchAPIWrapper(tavily_api_key=api_key),
            max_results=args.max_results,
            topic=args.topic,
            search_depth=args.search_depth,
            time_range=args.time_range,
            include_domains=args.include_domains or None,
            exclude_domains=args.exclude_domains or None,
            include_answer=True,
            include_raw_content=False,
        )
        response = await tool.ainvoke({"query": args.query})
        logger.info(f"[tool:web_search] query {args.query}, response: {response}")
    except asyncio.CancelledError:
        raise
    except Exception as error:
        detail = _error_detail(error, api_key)
        logger.error("[tool:web_search] Tavily request failed: %s", detail)
        raise ToolError("search_failed", retryable=True, detail=detail) from error

    if not isinstance(response, dict):
        detail = (
            f"Tavily returned an unexpected response type: {type(response).__name__}"
        )
        logger.error("[tool:web_search] %s", detail)
        raise ToolError("search_failed", retryable=True, detail=detail)
    if response.get("error"):
        detail = _error_detail(response["error"], api_key)
        logger.error("[tool:web_search] Tavily returned an error: %s", detail)
        raise ToolError("search_failed", retryable=True, detail=detail)

    results = []
    for item in response.get("results", []):
        if not isinstance(item, dict) or not item.get("url"):
            continue
        results.append(
            {
                "title": str(item.get("title") or ""),
                "url": str(item["url"]),
                "content": str(item.get("content") or "")[:4000],
                "score": item.get("score"),
            }
        )
    source = None
    if results:
        source = {
            "kind": "web",
            "url": results[0]["url"],
            "title": results[0]["title"],
        }
    result = ok_result(
        data={
            "query": args.query,
            "answer": response.get("answer"),
            "results": results,
        },
        source=source,
    )
    result["sources"] = [
        {"kind": "web", "url": item["url"], "title": item["title"]} for item in results
    ]
    return result


def _error_detail(error: object, secret: str) -> str:
    detail = str(error).strip() or type(error).__name__
    return detail.replace(secret, "[redacted]")
