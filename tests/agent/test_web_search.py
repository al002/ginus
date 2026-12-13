import asyncio
from types import SimpleNamespace

import pytest

from ginus.tools.builtin import web_search as web_search_module
from ginus.tools.errors import ToolError
from ginus.tools.schemas import WebSearchArgs


def test_web_search_requires_tavily_key():
    result = asyncio.run(
        web_search_module.web_search(
            WebSearchArgs(query="latest news"),
            SimpleNamespace(credential=lambda *_: None),
        )
    )
    assert result["error"]["code"] == "credential_missing"


def test_web_search_converts_results_and_sources(monkeypatch):
    class FakeSearch:
        def __init__(self, **kwargs):
            assert kwargs["max_results"] == 5

        async def ainvoke(self, payload):
            assert payload == {"query": "latest news"}
            return {
                "answer": "A short answer",
                "results": [
                    {
                        "title": "Example",
                        "url": "https://example.com",
                        "content": "A result",
                        "score": 0.9,
                    }
                ],
            }

    monkeypatch.setattr(web_search_module, "TavilySearch", FakeSearch)
    result = asyncio.run(
        web_search_module.web_search(
            WebSearchArgs(query="latest news"),
            SimpleNamespace(credential=lambda *_: "secret"),
        )
    )
    assert result["data"]["answer"] == "A short answer"
    assert result["data"]["results"][0]["url"] == "https://example.com"
    assert result["sources"][0]["url"] == "https://example.com"


def test_tavily_wrapper_keeps_the_raw_key_when_given_a_string():
    from ginus.tools.builtin.web_search import TavilySearchAPIWrapper

    wrapper = TavilySearchAPIWrapper(tavily_api_key="tvly-test-key")
    assert wrapper.tavily_api_key.get_secret_value() == "tvly-test-key"


def test_web_search_does_not_treat_tavily_error_as_empty_success(monkeypatch):
    class FakeSearch:
        def __init__(self, **kwargs):
            pass

        async def ainvoke(self, payload):
            return {"error": RuntimeError("request failed")}

    monkeypatch.setattr(web_search_module, "TavilySearch", FakeSearch)
    with pytest.raises(ToolError, match="search_failed") as error:
        asyncio.run(
            web_search_module.web_search(
                WebSearchArgs(query="latest news"),
                SimpleNamespace(credential=lambda *_: "secret"),
            )
        )
    assert str(error.value.detail) == "request failed"
