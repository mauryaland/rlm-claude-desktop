"""
RLM MCP - Recursive Language Model capabilities for Claude Desktop/Code.

This package implements the Recursive Language Model (RLM) paradigm,
enabling Claude to process arbitrarily long text files by treating them
as part of an external environment.

KEY DESIGN: Claude-in-the-Loop
No external LLM or API needed - Claude itself acts as both the root LM 
and sub-LM through iterative tool calls.

Usage:
    # As MCP server
    python -m rlm_mcp.server
    
    # Or directly
    rlm-mcp
"""

__version__ = "0.2.0"
__author__ = "Amaury Fouret"

from .server import mcp, main
from .context_manager import ContextManager

__all__ = [
    "mcp",
    "main",
    "ContextManager",
]
