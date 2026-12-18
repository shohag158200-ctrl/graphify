# graphify

A Claude skill that turns a folder of code and notes into a knowledge graph.

```
python3 graphify.py path/to/folder
```

Writes `graphify-out/graph.json`, `GRAPH_REPORT.md` (hubs, communities, isolated files) and a self-contained `graph.html` you can open in a browser. Python standard library only.

Extracts Python, JS/TS and Markdown relationships (imports, links, wikilinks, definitions, headings). See `SKILL.md` for how Claude uses it, and `tests/sample` for a small fixture.
