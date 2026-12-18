---
name: graphify
description: Turn a folder of code and notes into a knowledge graph (graph.json, GRAPH_REPORT.md, interactive graph.html). Use when asked to map, visualize or understand how files, modules and documents connect.
---

# graphify

Builds a knowledge graph of a folder using only the Python standard library.

## What it extracts
- Files as nodes (code or doc), plus top-level Python functions and classes, and Markdown headings.
- Edges: `imports` (Python, JS/TS relative imports), `links` (Markdown links and `[[wikilinks]]`), `defines`, `contains`.
- Communities by deterministic label propagation, hubs by link count, isolated files.

## How to use
1. Run: `python3 graphify.py <folder> [--out DIR] [--max-files N]` (default output is `<folder>/graphify-out/`).
2. Read `GRAPH_REPORT.md` first and summarize hubs, communities and isolated files for the user.
3. Point the user to `graph.html` (self-contained, drag and zoom, no network) and `graph.json` for further analysis.

## Limits
Static analysis only: no call graph, no dynamic imports, no languages beyond Python, JS/TS and Markdown/text. Say so if the user needs more.
