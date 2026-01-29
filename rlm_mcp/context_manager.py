"""
Context Manager for RLM MCP Server.

Handles loading, storing, chunking, searching, and slicing of large text contexts.
Designed for efficient memory management with very large files.
"""

import re
import os
import asyncio
import aiofiles
from pathlib import Path
from typing import Optional, Dict, List, Any
from dataclasses import dataclass, field


@dataclass
class ContextEntry:
    """Represents a loaded context with metadata."""
    content: str
    source_path: str
    char_count: int
    line_count: int
    file_size_bytes: int
    
    @property
    def file_size_mb(self) -> float:
        return self.file_size_bytes / (1024 * 1024)


class ContextManager:
    """
    Manages loaded text contexts for RLM processing.
    
    Provides functionality for:
    - Loading large text files efficiently
    - Chunking contexts with overlap
    - Searching with regex support
    - Slicing by character or line
    """
    
    def __init__(self, max_context_size_mb: float = 500):
        """
        Initialize the context manager.
        
        Args:
            max_context_size_mb: Maximum size of a single context in MB
        """
        self._contexts: Dict[str, ContextEntry] = {}
        self._max_size_bytes = int(max_context_size_mb * 1024 * 1024)
    
    async def load_file(
        self,
        file_path: str,
        context_name: str,
        encoding: str = "utf-8"
    ) -> str:
        """
        Load a text file into the context manager.
        
        Args:
            file_path: Path to the file
            context_name: Name for the context variable
            encoding: File encoding
            
        Returns:
            The loaded content
            
        Raises:
            FileNotFoundError: If file doesn't exist
            ValueError: If file is too large
        """
        path = Path(file_path)
        
        if not path.exists():
            raise FileNotFoundError(f"File not found: {file_path}")
        
        file_size = path.stat().st_size
        
        if file_size > self._max_size_bytes:
            raise ValueError(
                f"File too large: {file_size / (1024*1024):.2f} MB "
                f"(max: {self._max_size_bytes / (1024*1024):.2f} MB)"
            )
        
        # Load file asynchronously
        async with aiofiles.open(path, mode='r', encoding=encoding) as f:
            content = await f.read()
        
        # Count lines
        line_count = content.count('\n') + (1 if content and not content.endswith('\n') else 0)
        
        # Store context
        self._contexts[context_name] = ContextEntry(
            content=content,
            source_path=str(path.absolute()),
            char_count=len(content),
            line_count=line_count,
            file_size_bytes=file_size
        )
        
        return content
    
    def get_context(self, context_name: str) -> Optional[str]:
        """Get the content of a loaded context."""
        entry = self._contexts.get(context_name)
        return entry.content if entry else None
    
    def get_context_stats(self, context_name: str) -> Optional[Dict[str, Any]]:
        """Get statistics for a loaded context."""
        entry = self._contexts.get(context_name)
        if not entry:
            return None
        
        return {
            "char_count": entry.char_count,
            "line_count": entry.line_count,
            "file_size_bytes": entry.file_size_bytes,
            "file_size_mb": entry.file_size_mb,
            "source_path": entry.source_path
        }
    
    def list_contexts(self) -> Dict[str, Dict[str, Any]]:
        """List all loaded contexts with their stats."""
        return {
            name: self.get_context_stats(name)
            for name in self._contexts
        }
    
    def chunk_context(
        self,
        context_name: str,
        chunk_size: int = 50000,
        overlap: int = 500
    ) -> List[str]:
        """
        Split context into overlapping chunks.
        
        Args:
            context_name: Name of the context to chunk
            chunk_size: Size of each chunk in characters
            overlap: Overlap between chunks
            
        Returns:
            List of text chunks
        """
        content = self.get_context(context_name)
        if content is None:
            raise ValueError(f"Context not found: {context_name}")
        
        chunks = []
        start = 0
        
        while start < len(content):
            end = start + chunk_size
            chunk = content[start:end]
            
            # Try to break at a natural boundary (newline or space)
            if end < len(content):
                # Look for last newline in the last 500 chars
                last_newline = chunk.rfind('\n', -500)
                if last_newline > chunk_size // 2:
                    chunk = chunk[:last_newline + 1]
                    end = start + len(chunk)
            
            chunks.append(chunk)
            start = end - overlap
            
            # Avoid infinite loop
            if start >= len(content) - overlap:
                break
        
        return chunks
    
    def search_context(
        self,
        context_name: str,
        query: str,
        use_regex: bool = False,
        context_window: int = 500,
        max_results: int = 20
    ) -> List[Dict[str, Any]]:
        """
        Search for patterns in context.
        
        Args:
            context_name: Name of the context to search
            query: Search string or regex pattern
            use_regex: Whether to use regex matching
            context_window: Characters of context around each match
            max_results: Maximum number of results
            
        Returns:
            List of match dictionaries with position and context
        """
        content = self.get_context(context_name)
        if content is None:
            raise ValueError(f"Context not found: {context_name}")
        
        results = []
        
        if use_regex:
            try:
                pattern = re.compile(query, re.IGNORECASE | re.MULTILINE)
            except re.error as e:
                raise ValueError(f"Invalid regex pattern: {e}")
            
            for match in pattern.finditer(content):
                if len(results) >= max_results:
                    break
                
                start = match.start()
                end = match.end()
                
                ctx_start = max(0, start - context_window)
                ctx_end = min(len(content), end + context_window)
                
                results.append({
                    "match": match.group(),
                    "start": start,
                    "end": end,
                    "context": content[ctx_start:ctx_end],
                    "context_start": ctx_start,
                    "context_end": ctx_end
                })
        else:
            # Simple case-insensitive search
            query_lower = query.lower()
            content_lower = content.lower()
            
            pos = 0
            while len(results) < max_results:
                idx = content_lower.find(query_lower, pos)
                if idx == -1:
                    break
                
                start = idx
                end = idx + len(query)
                
                ctx_start = max(0, start - context_window)
                ctx_end = min(len(content), end + context_window)
                
                results.append({
                    "match": content[start:end],
                    "start": start,
                    "end": end,
                    "context": content[ctx_start:ctx_end],
                    "context_start": ctx_start,
                    "context_end": ctx_end
                })
                
                pos = end
        
        return results
    
    def slice_context(
        self,
        context_name: str,
        start: int,
        end: Optional[int] = None,
        by_lines: bool = False
    ) -> str:
        """
        Extract a slice from context.
        
        Args:
            context_name: Name of the context
            start: Start position (char index or line number)
            end: End position (exclusive), None for end of content
            by_lines: If True, use line numbers; if False, char indices
            
        Returns:
            The extracted slice
        """
        content = self.get_context(context_name)
        if content is None:
            raise ValueError(f"Context not found: {context_name}")
        
        if by_lines:
            lines = content.split('\n')
            end_line = end if end is not None else len(lines)
            selected_lines = lines[start:end_line]
            return '\n'.join(selected_lines)
        else:
            return content[start:end]
    
    def clear_context(self, context_name: str) -> None:
        """Clear a specific context."""
        if context_name in self._contexts:
            del self._contexts[context_name]
    
    def clear_all(self) -> None:
        """Clear all contexts."""
        self._contexts.clear()
