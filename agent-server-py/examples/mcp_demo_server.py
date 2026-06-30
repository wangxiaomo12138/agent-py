#!/usr/bin/env python3
"""Minimal stdio MCP server for local testing."""

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("demo")


@mcp.tool(description="Add two numbers.")
def add(a: float, b: float) -> float:
    return a + b


@mcp.tool(description="Reverse a text string.")
def reverse_text(text: str) -> str:
    return text[::-1]


@mcp.tool(description="Return a greeting for a given name.")
def greet(name: str, style: str = "friendly") -> str:
    if style == "formal":
        return f"Good day, {name}."
    return f"Hello, {name}!"


if __name__ == "__main__":
    mcp.run(transport="stdio")
