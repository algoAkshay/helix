"""Helix MCP server package — the universal agent interface (ADR-003/023)."""

__version__ = "0.1.1"

from .server import RESOURCES, TOOLS, build_server
from .toolset import HelixToolset

__all__ = ["__version__", "TOOLS", "RESOURCES", "build_server", "HelixToolset"]
