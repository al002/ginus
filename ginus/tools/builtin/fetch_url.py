"""Retrieve text from a public web page."""

from ginus.tools.errors import ToolResult
from ginus.tools.network import fetch_public_text
from ginus.tools.schemas import FetchUrlArgs


async def fetch_url(args: FetchUrlArgs, runtime) -> ToolResult:
    return await fetch_public_text(args.url, runtime)
