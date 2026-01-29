#!/usr/bin/env python3
"""
RLM MCP Server - Recursive Language Model capabilities for Claude Desktop/Code.

This MCP server implements the Recursive Language Model (RLM) paradigm from the paper
"Recursive Language Models" (Zhang et al., 2025), enabling Claude to process arbitrarily
long text files by treating them as part of an external environment.

KEY DESIGN: Claude-in-the-Loop
------------------------------
This implementation uses Claude itself for all semantic processing. The MCP tools handle 
context management (load, chunk, search), and Claude does the reasoning between tool calls.

Benefits:
- No API key required beyond your Claude Pro/Max subscription
- Claude's full capabilities for semantic analysis  
- Natural integration with Claude Desktop/Code

RLM Workflow:
1. Load file → context becomes a variable in the environment
2. Examine/search/slice → Claude sees relevant portions
3. Chunk and iterate → Claude processes piece by piece, calling tools repeatedly
4. Aggregate results → Claude combines findings using its own reasoning
"""

from typing import Optional, List, Dict, Any
from enum import Enum
import json
import re
from pathlib import Path

from pydantic import BaseModel, Field, ConfigDict
from mcp.server.fastmcp import FastMCP, Context

from .context_manager import ContextManager

# Initialize the MCP server
mcp = FastMCP("rlm_mcp")

# Global context manager
context_manager = ContextManager()


# ==================== Input Models ====================

class ResponseFormat(str, Enum):
    """Output format for tool responses."""
    MARKDOWN = "markdown"
    JSON = "json"


class LoadContextInput(BaseModel):
    """Input for loading a text file into the RLM context."""
    model_config = ConfigDict(str_strip_whitespace=True)
    
    file_path: str = Field(
        ..., 
        description="Path to the text file to load (supports .txt, .md, .json, .csv, .log, etc.)"
    )
    context_name: str = Field(
        default="context",
        description="Variable name to store the context (default: 'context')",
        pattern=r'^[a-zA-Z_][a-zA-Z0-9_]*$'
    )
    encoding: str = Field(
        default="utf-8",
        description="File encoding (default: utf-8)"
    )


class GetChunkInput(BaseModel):
    """Input for getting a specific chunk from context."""
    model_config = ConfigDict(str_strip_whitespace=True)
    
    context_name: str = Field(
        default="context",
        description="Name of the loaded context"
    )
    chunk_index: int = Field(
        ...,
        description="Index of the chunk to retrieve (0-based)",
        ge=0
    )
    chunk_size: int = Field(
        default=50000,
        description="Size of each chunk in characters",
        ge=1000,
        le=200000
    )
    overlap: int = Field(
        default=500,
        description="Overlap between chunks in characters",
        ge=0,
        le=5000
    )


class SearchContextInput(BaseModel):
    """Input for searching within loaded context."""
    model_config = ConfigDict(str_strip_whitespace=True)
    
    context_name: str = Field(
        default="context",
        description="Name of the context variable to search"
    )
    query: str = Field(
        ...,
        description="Search query (supports regex if use_regex=True)",
        min_length=1
    )
    use_regex: bool = Field(
        default=False,
        description="Whether to interpret query as a regex pattern"
    )
    context_window: int = Field(
        default=500,
        description="Characters of context to include around each match",
        ge=50,
        le=5000
    )
    max_results: int = Field(
        default=20,
        description="Maximum number of results to return",
        ge=1,
        le=100
    )


class SliceContextInput(BaseModel):
    """Input for slicing context by character or line range."""
    model_config = ConfigDict(str_strip_whitespace=True)
    
    context_name: str = Field(
        default="context",
        description="Name of the context variable to slice"
    )
    start: int = Field(
        default=0,
        description="Start position (character index or line number)",
        ge=0
    )
    end: Optional[int] = Field(
        default=None,
        description="End position (exclusive). None means to the end."
    )
    by_lines: bool = Field(
        default=False,
        description="If True, start/end are line numbers; if False, character indices"
    )


class ContextInfoInput(BaseModel):
    """Input for getting information about loaded contexts."""
    model_config = ConfigDict(str_strip_whitespace=True)
    
    context_name: Optional[str] = Field(
        default=None,
        description="Specific context to get info for. None returns info for all contexts."
    )
    response_format: ResponseFormat = Field(
        default=ResponseFormat.MARKDOWN,
        description="Output format"
    )


class ExecuteCodeInput(BaseModel):
    """Input for executing simple Python code on the context."""
    model_config = ConfigDict(str_strip_whitespace=True)
    
    context_name: str = Field(
        default="context",
        description="Name of the context to process"
    )
    code: str = Field(
        ...,
        description="Python expression or simple code to execute. Variable 'text' contains the context.",
        min_length=1
    )


# ==================== Tools ====================

@mcp.tool(
    name="rlm_load_context",
    annotations={
        "title": "Load Text File into RLM Context",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True
    }
)
async def rlm_load_context(params: LoadContextInput) -> str:
    """
    Load a text file into the RLM context as a variable.
    
    This is the first step in RLM processing. The loaded context can then be:
    - Examined with rlm_get_chunk (iterate through chunks)
    - Searched with rlm_search_context
    - Sliced with rlm_slice_context
    
    Supports files of any size - content is managed efficiently in memory.
    
    Args:
        params: LoadContextInput with file_path, context_name, and encoding
    
    Returns:
        Summary of loaded context with statistics and preview
    """
    try:
        file_path = Path(params.file_path).expanduser().resolve()
        
        if not file_path.exists():
            return f"Error: File not found: {params.file_path}"
        
        if not file_path.is_file():
            return f"Error: Path is not a file: {params.file_path}"
        
        # Load the file
        content = await context_manager.load_file(
            file_path=str(file_path),
            context_name=params.context_name,
            encoding=params.encoding
        )
        
        # Get statistics
        stats = context_manager.get_context_stats(params.context_name)
        
        # Calculate chunk info for default settings
        chunk_size = 50000
        total_chunks = (stats['char_count'] + chunk_size - 1) // chunk_size
        
        # Preview
        preview_len = min(1000, len(content))
        preview = content[:preview_len] + ("..." if len(content) > preview_len else "")
        
        return f"""# Context Loaded: `{params.context_name}`

**File:** {params.file_path}
**Total Characters:** {stats['char_count']:,}
**Total Lines:** {stats['line_count']:,}
**Estimated Chunks:** {total_chunks} (at 50K chars/chunk)

## Preview (first {preview_len} chars)
```
{preview}
```

## Next Steps (RLM Pattern)
1. **Iterate through chunks:** Call `rlm_get_chunk` with chunk_index 0, 1, 2, ... up to {total_chunks - 1}
2. **Search for patterns:** Use `rlm_search_context` to find specific content
3. **Slice specific ranges:** Use `rlm_slice_context` for line/char ranges

**Important:** Process chunks iteratively. For each chunk, analyze the content, then call for the next chunk. Aggregate your findings across all chunks.
"""
    except Exception as e:
        return f"Error loading context: {type(e).__name__}: {str(e)}"


@mcp.tool(
    name="rlm_get_chunk",
    annotations={
        "title": "Get a Specific Chunk from Context",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False
    }
)
async def rlm_get_chunk(params: GetChunkInput) -> str:
    """
    Get a specific chunk from the loaded context for processing.
    
    This is the core RLM iteration tool. Call this repeatedly with increasing
    chunk_index (0, 1, 2, ...) to process the entire context piece by piece.
    
    IMPORTANT: You (Claude) are the "sub-LM" - analyze each chunk's content
    directly, then call this tool again for the next chunk.
    
    Args:
        params: GetChunkInput with context_name, chunk_index, chunk_size, overlap
    
    Returns:
        The chunk content with metadata about position and remaining chunks
    """
    try:
        content = context_manager.get_context(params.context_name)
        if content is None:
            return f"Error: Context `{params.context_name}` not found. Load a file first with rlm_load_context."
        
        total_chars = len(content)
        
        # Calculate chunk boundaries
        effective_step = params.chunk_size - params.overlap
        start = params.chunk_index * effective_step
        end = start + params.chunk_size
        
        # Check if chunk exists
        if start >= total_chars:
            total_chunks = (total_chars + effective_step - 1) // effective_step
            return f"""# No More Chunks

You've processed all chunks. Total chunks: {total_chunks}

**Next step:** Aggregate your findings from all chunks into a final answer.
"""
        
        # Extract chunk with natural boundary adjustment
        chunk = content[start:min(end, total_chars)]
        
        # Try to end at a natural boundary
        if end < total_chars and len(chunk) > params.chunk_size // 2:
            last_newline = chunk.rfind('\n', -500)
            if last_newline > 0:
                chunk = chunk[:last_newline + 1]
        
        # Calculate progress
        total_chunks = (total_chars + effective_step - 1) // effective_step
        remaining = total_chunks - params.chunk_index - 1
        progress_pct = ((params.chunk_index + 1) / total_chunks) * 100
        
        return f"""# Chunk {params.chunk_index + 1} of {total_chunks} ({progress_pct:.0f}%)

**Characters:** {start:,} - {start + len(chunk):,} of {total_chars:,}
**Chunk size:** {len(chunk):,} characters
**Remaining chunks:** {remaining}

---

{chunk}

---

**Instructions:** Analyze this chunk for your task. Then call `rlm_get_chunk` with chunk_index={params.chunk_index + 1} for the next chunk, or aggregate your findings if this was the last chunk.
"""
    except Exception as e:
        return f"Error getting chunk: {type(e).__name__}: {str(e)}"


@mcp.tool(
    name="rlm_search_context",
    annotations={
        "title": "Search Within Loaded Context",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False
    }
)
async def rlm_search_context(params: SearchContextInput) -> str:
    """
    Search for text patterns within loaded context.
    
    Supports both literal string search and regex patterns.
    Returns matches with surrounding context for understanding.
    
    Use this to quickly find relevant sections before detailed analysis.
    
    Args:
        params: SearchContextInput with context_name, query, use_regex, etc.
    
    Returns:
        List of matches with context
    """
    try:
        results = context_manager.search_context(
            context_name=params.context_name,
            query=params.query,
            use_regex=params.use_regex,
            context_window=params.context_window,
            max_results=params.max_results
        )
        
        if not results:
            return f"No matches found for '{params.query}' in `{params.context_name}`"
        
        # Get total context size for position context
        stats = context_manager.get_context_stats(params.context_name)
        total_chars = stats['char_count'] if stats else 0
        
        # Format results
        output = [
            f"# Search Results for '{params.query}'",
            f"**Found:** {len(results)} matches in `{params.context_name}`\n"
        ]
        
        for i, match in enumerate(results, 1):
            position_pct = (match['start'] / total_chars * 100) if total_chars else 0
            output.append(f"## Match {i} (position {match['start']:,}, ~{position_pct:.0f}% into file)")
            output.append(f"**Matched text:** `{match['match'][:100]}{'...' if len(match['match']) > 100 else ''}`")
            output.append(f"```\n...{match['context']}...\n```\n")
        
        output.append("**Tip:** Use `rlm_slice_context` to get more context around specific positions.")
        
        return "\n".join(output)
        
    except Exception as e:
        return f"Error searching context: {type(e).__name__}: {str(e)}"


@mcp.tool(
    name="rlm_slice_context",
    annotations={
        "title": "Extract Slice from Context",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False
    }
)
async def rlm_slice_context(params: SliceContextInput) -> str:
    """
    Extract a specific range from loaded context.
    
    Can slice by character index or line number.
    Useful for examining specific parts identified by search or chunk processing.
    
    Args:
        params: SliceContextInput with context_name, start, end, by_lines
    
    Returns:
        The extracted slice with position metadata
    """
    try:
        slice_content = context_manager.slice_context(
            context_name=params.context_name,
            start=params.start,
            end=params.end,
            by_lines=params.by_lines
        )
        
        unit = "lines" if params.by_lines else "characters"
        end_str = str(params.end) if params.end else "end"
        
        # Truncate if too long for response
        max_display = 100000
        truncated = len(slice_content) > max_display
        display_content = slice_content[:max_display] if truncated else slice_content
        
        return f"""# Context Slice [{params.start}:{end_str}] ({unit})

**Source:** `{params.context_name}`
**Length:** {len(slice_content):,} characters
{f'**Note:** Truncated to first {max_display:,} chars for display' if truncated else ''}

---

{display_content}

---
"""
    except Exception as e:
        return f"Error slicing context: {type(e).__name__}: {str(e)}"


@mcp.tool(
    name="rlm_context_info",
    annotations={
        "title": "Get Information About Loaded Contexts",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False
    }
)
async def rlm_context_info(params: ContextInfoInput) -> str:
    """
    Get information about loaded contexts.
    
    Use this to see what contexts are loaded and their statistics,
    and to plan your chunk processing strategy.
    
    Args:
        params: ContextInfoInput with optional context_name and response_format
    
    Returns:
        Information about contexts
    """
    try:
        if params.context_name:
            stats = context_manager.get_context_stats(params.context_name)
            if not stats:
                return f"Context `{params.context_name}` not found"
            
            chunk_size = 50000
            total_chunks = (stats['char_count'] + chunk_size - 1) // chunk_size
            
            if params.response_format == ResponseFormat.JSON:
                stats['estimated_chunks'] = total_chunks
                return json.dumps(stats, indent=2)
            
            return f"""# Context: `{params.context_name}`

- **Characters:** {stats['char_count']:,}
- **Lines:** {stats['line_count']:,}
- **File Size:** {stats['file_size_mb']:.2f} MB
- **Estimated Chunks:** {total_chunks} (at 50K chars each)
- **Source:** {stats.get('source_path', 'N/A')}
"""
        else:
            all_contexts = context_manager.list_contexts()
            
            if params.response_format == ResponseFormat.JSON:
                return json.dumps(all_contexts, indent=2)
            
            if not all_contexts:
                return "# No Contexts Loaded\n\nUse `rlm_load_context` to load a text file."
            
            output = ["# Loaded Contexts\n"]
            for name, stats in all_contexts.items():
                chunk_size = 50000
                total_chunks = (stats['char_count'] + chunk_size - 1) // chunk_size
                output.append(f"## `{name}`")
                output.append(f"- {stats['char_count']:,} chars, {stats['line_count']:,} lines")
                output.append(f"- ~{total_chunks} chunks to process")
                output.append(f"- Source: {stats.get('source_path', 'N/A')}\n")
            
            return "\n".join(output)
            
    except Exception as e:
        return f"Error getting context info: {type(e).__name__}: {str(e)}"


@mcp.tool(
    name="rlm_execute_code",
    annotations={
        "title": "Execute Python Code on Context",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False
    }
)
async def rlm_execute_code(params: ExecuteCodeInput) -> str:
    """
    Execute simple Python code on the loaded context.
    
    The context is available as variable `text`. Useful for:
    - Regex operations: re.findall(), re.search()
    - Basic statistics: len(), count()
    - String operations: split(), find()
    
    For complex analysis, use chunk iteration instead.
    
    Args:
        params: ExecuteCodeInput with context_name and code
    
    Returns:
        Code execution result
    """
    try:
        content = context_manager.get_context(params.context_name)
        if content is None:
            return f"Error: Context `{params.context_name}` not found"
        
        # Safe execution environment
        import re as re_module
        import json as json_module
        import collections as collections_module
        from datetime import datetime

        safe_globals = {
            '__builtins__': {
                'len': len, 'str': str, 'int': int, 'float': float,
                'list': list, 'dict': dict, 'set': set, 'tuple': tuple,
                'sorted': sorted, 'sum': sum, 'min': min, 'max': max,
                'enumerate': enumerate, 'zip': zip, 'range': range,
                'print': print, 'True': True, 'False': False, 'None': None,
                'abs': abs, 'round': round, 'any': any, 'all': all,
                'filter': filter, 'map': map, 'reversed': reversed,
            },
            'text': content,
            're': re_module,
            'json': json_module,
            'collections': collections_module,
            'Counter': collections_module.Counter,
            'datetime': datetime,
        }
        
        # Capture output
        from io import StringIO
        import sys
        
        old_stdout = sys.stdout
        sys.stdout = captured = StringIO()
        
        try:
            # Execute the code
            result = eval(params.code, safe_globals)
            printed = captured.getvalue()
            
            output_parts = []
            if printed:
                output_parts.append(f"**Printed output:**\n```\n{printed}\n```")
            if result is not None:
                result_str = str(result)
                if len(result_str) > 10000:
                    result_str = result_str[:10000] + "... (truncated)"
                output_parts.append(f"**Result:**\n```\n{result_str}\n```")
            
            return "\n\n".join(output_parts) if output_parts else "Code executed successfully (no output)"
            
        except SyntaxError:
            # Try exec for statements
            exec(params.code, safe_globals)
            printed = captured.getvalue()
            return f"**Output:**\n```\n{printed}\n```" if printed else "Code executed successfully (no output)"
        finally:
            sys.stdout = old_stdout
            
    except Exception as e:
        return f"Error executing code: {type(e).__name__}: {str(e)}"


@mcp.tool(
    name="rlm_clear_context",
    annotations={
        "title": "Clear Loaded Contexts",
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": True,
        "openWorldHint": False
    }
)
async def rlm_clear_context(context_name: Optional[str] = None) -> str:
    """
    Clear loaded contexts from memory.
    
    Args:
        context_name: Specific context to clear, or None to clear all
    
    Returns:
        Confirmation message
    """
    try:
        if context_name:
            context_manager.clear_context(context_name)
            return f"✓ Cleared context: `{context_name}`"
        else:
            context_manager.clear_all()
            return "✓ Cleared all contexts"
    except Exception as e:
        return f"Error clearing context: {type(e).__name__}: {str(e)}"


# Entry point
def main():
    """Run the MCP server."""
    mcp.run()


if __name__ == "__main__":
    main()
