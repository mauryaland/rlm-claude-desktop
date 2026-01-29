# RLM MCP Server

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)

Process **arbitrarily long text files** with Claude Desktop/Code using the Recursive Language Model (RLM) paradigm.

Based on the paper: [Recursive Language Models](https://arxiv.org/abs/2512.24601) (Zhang et al., 2025)

## Key Feature: No External API Required

Unlike typical RLM implementations that need a separate sub-LLM, this server uses **Claude itself** for all semantic processing. The MCP tools handle context management, and Claude does the reasoning between tool calls.

**Your Claude Pro/Max subscription is all you need.**

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                     Claude Desktop                          │
│  ┌───────────────────────────────────────────────────────┐  │
│  │  Claude (Root LM + Sub-LM)                            │  │
│  │    │                                                  │  │
│  │    ├─► rlm_load_context("huge_file.txt")              │  │
│  │    │       └─► File loaded, 200 chunks needed         │  │
│  │    │                                                  │  │
│  │    ├─► rlm_get_chunk(index=0)                         │  │
│  │    │       └─► Claude analyzes, extracts findings     │  │
│  │    │                                                  │  │
│  │    ├─► rlm_get_chunk(index=1)                         │  │
│  │    │       └─► Claude analyzes, accumulates findings  │  │
│  │    │                                                  │  │
│  │    └─► ... continues, then AGGREGATES all findings    │  │
│  └───────────────────────────────────────────────────────┘  │
│                          │                                  │
│                          ▼                                  │
│  ┌───────────────────────────────────────────────────────┐  │
│  │  RLM MCP Server (context management only)             │  │
│  │  • Stores loaded files in memory                      │  │
│  │  • Chunks on demand with overlap                      │  │
│  │  • Searches with regex                                │  │
│  │  • No LLM calls - Claude IS the LLM                   │  │
│  └───────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────┘
```

## Installation

### 1. Clone the repository

```bash
git clone https://github.com/mauryaland/rlm-claude-desktop.git
cd rlm-mcp
```

### 2. Install the MCP server

```bash
pip install -e .
```

### 3. Configure Claude Desktop

Add to your Claude Desktop config file:

| OS | Path |
|----|------|
| **macOS** | `~/Library/Application Support/Claude/claude_desktop_config.json` |
| **Windows** | `%APPDATA%\Claude\claude_desktop_config.json` |
| **Linux** | `~/.config/claude/claude_desktop_config.json` |

```json
{
  "mcpServers": {
    "rlm": {
      "command": "python",
      "args": ["-m", "rlm_mcp.server"]
    }
  }
}
```

**Windows users:** Use full Python path if needed:
```json
{
  "mcpServers": {
    "rlm": {
      "command": "C:\\Users\\YourName\\anaconda3\\python.exe",
      "args": ["-m", "rlm_mcp.server"]
    }
  }
}
```

### 4. Install the Skill (Optional but Recommended)

The skill teaches Claude **when** and **how** to use RLM effectively.

1. Create a zip file of the folder `skill/rlm-processing` containing `SKILL.md`
1. Open Claude Desktop Settings
2. Go to Skills section
3. Upload `rlm-processing.zip`

### 5. Restart Claude Desktop

## Available Tools

| Tool | Purpose |
|------|---------|
| `rlm_load_context` | Load a file into RLM environment |
| `rlm_get_chunk` | Get chunk N (iterate 0, 1, 2...) |
| `rlm_search_context` | Find patterns with regex/literal search |
| `rlm_slice_context` | Extract line or character ranges |
| `rlm_execute_code` | Run Python code on context |
| `rlm_context_info` | Check loaded contexts |
| `rlm_clear_context` | Free memory |

## Usage

### Important: Use File Paths, Not Uploads

The MCP server runs on your **local machine**. It can only access files on your filesystem.

```
✅ "Analyze the file at C:\Users\me\Documents\large_log.txt"
✅ "Summarize /home/user/legal_documents/case.txt"

❌ Don't drag-and-drop files into Claude (won't work with RLM)
```

### Example Prompts

**Analyze a large log file:**
```
Find and categorize all errors in C:\logs\application.log
```

**Summarize a long document:**
```
Summarize the document at /home/user/reports/annual_report.txt
```

**Extract legal references:**
```
Extract all French legal article references from C:\Users\me\decisions.json
```

**Compare multiple files:**
```
Compare error patterns between C:\logs\prod.log and C:\logs\staging.log
```

## How RLM Works

### The Problem

Large files don't fit in context windows:
- **Truncation** loses information
- **RAG** works for retrieval, fails for aggregation
- **Extended context** is expensive and still limited

### The RLM Solution

Treat the file as an **external environment variable**:

1. **Load** → File becomes accessible via tools
2. **Iterate** → Process chunk by chunk (50K chars default)
3. **Reason** → Claude analyzes each chunk, tracks findings
4. **Aggregate** → Combine all findings into final answer

### Processing Patterns

| Pattern | Use When |
|---------|----------|
| **Full Iteration** | Summarization, comprehensive extraction |
| **Search First** | Looking for specific known patterns |
| **Probe Then Process** | Unknown file structure |
| **Multi-File** | Cross-document analysis |

## The Skill

The included skill (`skill/rlm-processing/SKILL.md`) teaches Claude:

- **When** to use RLM (large files, comprehensive analysis)
- **How** to reason between tool calls
- **Which pattern** to choose for different tasks
- **How to aggregate** findings properly

### Key Insight

> **Claude IS the sub-LM.** After each chunk, Claude must analyze, extract, and accumulate findings—not just fetch mechanically.

Without the skill, Claude might take shortcuts (searching instead of iterating). The skill ensures proper recursive reasoning.

## Project Structure

```
rlm-mcp/
├── rlm_mcp/
│   ├── __init__.py
│   ├── server.py          # MCP server with 7 tools
│   └── context_manager.py # File loading, chunking, search
├── skill/
│   └── rlm-processing
|       └── SKILL.md  # Claude skill file
├── config/
│   └── claude_desktop_config.json  # Example config
├── pyproject.toml
├── LICENSE
└── README.md
```

## Configuration Options

### Chunk Size

Default is 50,000 characters (~12K tokens). Adjust per task:

```python
# Dense analysis (legal, code)
rlm_get_chunk(chunk_size=30000, overlap=1000)

# Light extraction (logs)
rlm_get_chunk(chunk_size=80000, overlap=200)
```

### Multiple Contexts

Load multiple files with different names:

```python
rlm_load_context(file_path="file1.txt", context_name="doc1")
rlm_load_context(file_path="file2.txt", context_name="doc2")
```

## Troubleshooting

### "File not found" error

- Use **absolute paths**: `C:\Users\me\file.txt` not `.\file.txt`
- Check the file exists on your local machine
- Don't drag-and-drop files into Claude—provide the path instead

### MCP server not connecting

1. Check Python path in config is correct
2. Ensure `pip install -e .` completed successfully
3. Restart Claude Desktop after config changes
4. Check Claude Desktop logs for errors

### Windows path issues

Use double backslashes or forward slashes:
```
C:\\Users\\me\\Documents\\file.txt
C:/Users/me/Documents/file.txt
```

## License

MIT License - see [LICENSE](LICENSE) file.

## Acknowledgments

- [Recursive Language Models](https://arxiv.org/abs/2512.24601) paper by Zhang, Kraska, and Khattab

## Author

Amaury Fouret
