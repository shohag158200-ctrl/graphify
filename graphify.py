#!/usr/bin/env python3
"""graphify: turn a folder of code and notes into a knowledge graph.

Stdlib only. Writes graph.json, GRAPH_REPORT.md and a self-contained graph.html.
Usage: python3 graphify.py <folder> [--out DIR] [--max-files N]
"""
import argparse, ast, html, json, os, re, sys
from collections import Counter, defaultdict

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build", ".next", "graphify-out"}
CODE = {".py": "python", ".js": "js", ".jsx": "js", ".ts": "js", ".tsx": "js", ".mjs": "js"}
DOCS = {".md", ".markdown", ".txt", ".rst"}
MAX_BYTES = 1_000_000

JS_IMPORT = re.compile(r"""(?:import\s[^'"]*?from\s*|import\s*|require\()\s*['"]([^'"]+)['"]""")
MD_LINK = re.compile(r"\[[^\]]*\]\(([^)#\s]+)(?:#[^)]*)?\)")
WIKI = re.compile(r"\[\[([^\]|#]+)(?:[|#][^\]]*)?\]\]")
HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*$", re.M)


def scan(root, max_files):
    files = []
    for d, dirs, names in os.walk(root):
        dirs[:] = sorted(x for x in dirs if x not in SKIP_DIRS and not x.startswith("."))
        for n in sorted(names):
            p = os.path.join(d, n)
            ext = os.path.splitext(n)[1].lower()
            if ext in CODE or ext in DOCS:
                try:
                    if os.path.getsize(p) <= MAX_BYTES:
                        files.append(os.path.relpath(p, root))
                except OSError:
                    pass
            if len(files) >= max_files:
                return files
    return files


def read(root, rel):
    try:
        with open(os.path.join(root, rel), encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def resolve(rel, target, fileset, by_stem):
    """Resolve a relative path or module name to a scanned file, or None."""
    base = os.path.dirname(rel)
    cands = []
    if target.startswith("."):
        t = os.path.normpath(os.path.join(base, target))
        cands = [t] + [t + e for e in list(CODE) + list(DOCS)] + [os.path.join(t, "index" + e) for e in CODE]
    else:
        t = target.replace(".", "/")
        cands = [t + ".py", os.path.join(t, "__init__.py"), os.path.normpath(os.path.join(base, target))]
        cands += [os.path.normpath(os.path.join(base, target)) + e for e in list(CODE) + list(DOCS)]
    for c in cands:
        if c in fileset:
            return c
    return None


def build(root, max_files):
    files = scan(root, max_files)
    fileset = set(files)
    by_stem = defaultdict(list)
    for f in files:
        by_stem[os.path.splitext(os.path.basename(f))[0].lower()].append(f)
    nodes, edges = {}, []

    def add(id_, label, kind, **kw):
        nodes.setdefault(id_, dict(id=id_, label=label, kind=kind, **kw))

    def link(a, b, rel):
        if a != b:
            edges.append(dict(source=a, target=b, rel=rel))

    for rel in files:
        ext = os.path.splitext(rel)[1].lower()
        add(rel, os.path.basename(rel), "code" if ext in CODE else "doc", path=rel)
        text = read(root, rel)
        if ext == ".py":
            try:
                tree = ast.parse(text)
            except SyntaxError:
                continue
            for n in ast.walk(tree):
                if isinstance(n, ast.Import):
                    mods = [(0, a.name) for a in n.names]
                elif isinstance(n, ast.ImportFrom):
                    mod = n.module or ""
                    mods = [(n.level, mod)] + [(n.level, f"{mod}.{a.name}".strip(".")) for a in n.names]
                else:
                    mods = []
                for level, m in mods:
                    path = m.replace(".", "/")
                    if level:
                        base = os.path.dirname(rel)
                        for _ in range(level - 1):
                            base = os.path.dirname(base)
                        path = os.path.join(base, path)
                    else:
                        path = path if path in fileset or path + ".py" in fileset or path + "/__init__.py" in fileset else os.path.join(os.path.dirname(rel), path)
                    path = os.path.normpath(path)
                    for c in (path + ".py", os.path.join(path, "__init__.py")):
                        if c in fileset:
                            link(rel, c, "imports")
                            break
            for n in tree.body:
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    sid = f"{rel}::{n.name}"
                    add(sid, n.name, "class" if isinstance(n, ast.ClassDef) else "function", path=rel, line=n.lineno)
                    link(rel, sid, "defines")
        elif ext in CODE:
            for m in JS_IMPORT.findall(text):
                tgt = resolve(rel, m, fileset, by_stem)
                if tgt:
                    link(rel, tgt, "imports")
        else:
            for _, title in HEADING.findall(text)[:40]:
                sid = f"{rel}#{title}"
                add(sid, title[:60], "heading", path=rel)
                link(rel, sid, "contains")
            for m in MD_LINK.findall(text):
                if "://" in m or m.startswith("mailto:"):
                    continue
                tgt = resolve(rel, m if m.startswith(".") else "./" + m, fileset, by_stem)
                if tgt:
                    link(rel, tgt, "links")
            for w in WIKI.findall(text):
                cands = by_stem.get(w.strip().lower().split("/")[-1], [])
                if cands:
                    link(rel, cands[0], "links")
    # dedupe edges
    seen, uniq = set(), []
    for e in edges:
        k = (e["source"], e["target"], e["rel"])
        if k not in seen:
            seen.add(k)
            uniq.append(e)
    return list(nodes.values()), uniq


def communities(nodes, edges):
    """Deterministic label propagation."""
    adj = defaultdict(list)
    for e in edges:
        adj[e["source"]].append(e["target"])
        adj[e["target"]].append(e["source"])
    ids = sorted(n["id"] for n in nodes)
    label = {i: i for i in ids}
    for _ in range(15):
        changed = False
        for i in ids:
            if not adj[i]:
                continue
            c = Counter(label[j] for j in adj[i])
            best = sorted(c.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
            if best != label[i]:
                label[i], changed = best, True
        if not changed:
            break
    remap = {l: k for k, l in enumerate(sorted(set(label.values()), key=lambda l: (-list(label.values()).count(l), l)))}
    return {i: remap[label[i]] for i in ids}


def report(nodes, edges, comm, root):
    deg = Counter()
    for e in edges:
        deg[e["source"]] += 1
        deg[e["target"]] += 1
    byid = {n["id"]: n for n in nodes}
    kinds = Counter(n["kind"] for n in nodes)
    rels = Counter(e["rel"] for e in edges)
    groups = defaultdict(list)
    for i, c in comm.items():
        groups[c].append(i)
    L = [f"# Graph report: {os.path.basename(os.path.abspath(root))}", "",
         f"- {len(nodes)} nodes, {len(edges)} edges, {len(groups)} communities",
         "- Nodes: " + ", ".join(f"{k} {v}" for k, v in kinds.most_common()),
         "- Edges: " + ", ".join(f"{k} {v}" for k, v in rels.most_common()), "",
         "## Hubs (most connected)", ""]
    for i, d in deg.most_common(10):
        L.append(f"- `{i}` ({byid[i]['kind']}, {d} links)")
    L += ["", "## Communities", ""]
    for c, members in sorted(groups.items()):
        if len(members) < 2:
            continue
        files = [m for m in members if byid[m]["kind"] in ("code", "doc")]
        top = sorted(files or members, key=lambda m: -deg[m])[:5]
        L.append(f"- Community {c}: {len(members)} nodes, e.g. " + ", ".join(f"`{t}`" for t in top))
    orphans = [n["id"] for n in nodes if n["kind"] in ("code", "doc") and deg[n["id"]] == 0]
    L += ["", f"## Isolated files ({len(orphans)})", ""] + [f"- `{o}`" for o in orphans[:30]]
    return "\n".join(L) + "\n"


HTML = """<!doctype html><meta charset=utf-8><title>graphify</title>
<style>html,body{margin:0;height:100%;background:#12141a;color:#ddd;font:13px system-ui}
canvas{display:block}#tip{position:fixed;top:8px;left:8px;background:#000a;padding:6px 10px;border-radius:6px;max-width:60%}</style>
<div id=tip>drag nodes, scroll to zoom, hover for details</div><canvas id=c></canvas>
<script>
const G=__DATA__;const cv=document.getElementById('c'),x=cv.getContext('2d'),tip=document.getElementById('tip');
let W,H;function rs(){W=cv.width=innerWidth;H=cv.height=innerHeight}rs();onresize=rs;
const pal=['#6cb6ff','#f69d50','#7ee787','#d2a8ff','#ff7b72','#e3b341','#56d4dd','#ffa198'];
const N=G.nodes.map((n,i)=>({...n,x:W/2+Math.cos(i)*200*Math.random(),y:H/2+Math.sin(i)*200*Math.random(),vx:0,vy:0,d:0}));
const ix={};N.forEach(n=>ix[n.id]=n);const E=G.edges.map(e=>({a:ix[e.source],b:ix[e.target]})).filter(e=>e.a&&e.b);
E.forEach(e=>{e.a.d++;e.b.d++});
let k=1,ox=0,oy=0,drag=null,hov=null,t=0;
function step(){if(t++>600)return;const a=Math.max(.02,1-t/600);
for(let i=0;i<N.length;i++)for(let j=i+1;j<N.length;j++){const p=N[i],q=N[j];let dx=p.x-q.x,dy=p.y-q.y,d=dx*dx+dy*dy+.1;if(d>90000)continue;const f=900/d*a;p.vx+=dx*f;p.vy+=dy*f;q.vx-=dx*f;q.vy-=dy*f}
E.forEach(e=>{const dx=e.b.x-e.a.x,dy=e.b.y-e.a.y,f=.01*a;e.a.vx+=dx*f;e.a.vy+=dy*f;e.b.vx-=dx*f;e.b.vy-=dy*f});
N.forEach(n=>{n.vx+=(W/2-n.x)*.0008;n.vy+=(H/2-n.y)*.0008;if(n!==drag){n.x+=n.vx;n.y+=n.vy}n.vx*=.8;n.vy*=.8})}
function R(n){return 3+Math.min(10,Math.sqrt(n.d)*1.8)}
function draw(){step();x.clearRect(0,0,W,H);x.save();x.translate(ox,oy);x.scale(k,k);x.strokeStyle='#ffffff22';
E.forEach(e=>{x.beginPath();x.moveTo(e.a.x,e.a.y);x.lineTo(e.b.x,e.b.y);x.stroke()});
N.forEach(n=>{x.fillStyle=pal[n.community%pal.length];x.globalAlpha=n===hov?1:.85;x.beginPath();x.arc(n.x,n.y,R(n),0,7);x.fill();
if(n.d>3||n===hov){x.globalAlpha=1;x.fillStyle='#eee';x.fillText(n.label,n.x+R(n)+2,n.y+3)}});x.restore();requestAnimationFrame(draw)}
function at(e){const px=(e.clientX-ox)/k,py=(e.clientY-oy)/k;return N.find(n=>(n.x-px)**2+(n.y-py)**2<(R(n)+3)**2)}
cv.onmousedown=e=>{drag=at(e)||null};onmouseup=()=>drag=null;
cv.onmousemove=e=>{hov=at(e);if(drag){drag.x=(e.clientX-ox)/k;drag.y=(e.clientY-oy)/k;t=Math.min(t,400)}
tip.textContent=hov?hov.kind+': '+hov.id+' ('+hov.d+' links)':'drag nodes, scroll to zoom, hover for details'};
cv.onwheel=e=>{e.preventDefault();const z=e.deltaY<0?1.1:.9;ox=e.clientX-(e.clientX-ox)*z;oy=e.clientY-(e.clientY-oy)*z;k*=z};
draw();
</script>"""


def main():
    ap = argparse.ArgumentParser(description="Turn a folder into a knowledge graph.")
    ap.add_argument("folder")
    ap.add_argument("--out", default=None, help="output dir (default <folder>/graphify-out)")
    ap.add_argument("--max-files", type=int, default=2000)
    a = ap.parse_args()
    root = os.path.abspath(a.folder)
    if not os.path.isdir(root):
        sys.exit(f"not a folder: {a.folder}")
    out = a.out or os.path.join(root, "graphify-out")
    os.makedirs(out, exist_ok=True)
    nodes, edges = build(root, a.max_files)
    comm = communities(nodes, edges)
    for n in nodes:
        n["community"] = comm[n["id"]]
    data = dict(nodes=nodes, edges=edges)
    with open(os.path.join(out, "graph.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
    with open(os.path.join(out, "GRAPH_REPORT.md"), "w", encoding="utf-8") as f:
        f.write(report(nodes, edges, comm, root))
    blob = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    with open(os.path.join(out, "graph.html"), "w", encoding="utf-8") as f:
        f.write(HTML.replace("__DATA__", blob))
    print(f"{len(nodes)} nodes, {len(edges)} edges -> {out}")


if __name__ == "__main__":
    main()
