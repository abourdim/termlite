"""
TermLite — Documentation Site Generator
Converts markdown docs to a themed HTML site with sidebar navigation,
TOC, search, and syntax highlighting.
"""
import os
import re
import json
import html as html_mod
import time
import logging
from pathlib import Path

logger = logging.getLogger("termlite.docsite")


def generate_site(docs_dir: str, output_dir: str, title: str = "TermLite Docs") -> dict:
    """Generate a static documentation site from markdown files."""
    docs_path = Path(docs_dir)
    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    pages = []
    nav_items = []

    # Scan for markdown files
    md_files = sorted(docs_path.glob("**/*.md"))
    for md_file in md_files:
        rel = md_file.relative_to(docs_path)
        slug = str(rel).replace(".md", "").replace("/", "-").replace("\\", "-").lower()
        html_name = f"{slug}.html"

        content = md_file.read_text(encoding="utf-8", errors="replace")
        page_title = _extract_title(content) or slug.replace("-", " ").title()
        toc = _generate_toc(content)
        html_content = _md_to_html(content)

        pages.append({
            "slug": slug,
            "title": page_title,
            "source": str(rel),
            "html_file": html_name,
            "toc": toc,
        })
        nav_items.append({"title": page_title, "href": html_name})

        # Write page
        full_html = _render_page(page_title, html_content, toc, nav_items, title)
        (out_path / html_name).write_text(full_html, encoding="utf-8")

    # Write index page
    index_html = _render_index(title, nav_items)
    (out_path / "index.html").write_text(index_html, encoding="utf-8")

    # Write search index
    search_data = [{"title": p["title"], "slug": p["slug"], "href": p["html_file"]} for p in pages]
    (out_path / "search-index.json").write_text(json.dumps(search_data, indent=2), encoding="utf-8")

    # Write CSS
    (out_path / "docs.css").write_text(_get_css(), encoding="utf-8")

    return {"pages": len(pages), "output": str(out_path), "files": [p["html_file"] for p in pages]}


def _extract_title(md: str) -> str:
    match = re.match(r"^#\s+(.+)", md, re.MULTILINE)
    return match.group(1).strip() if match else ""


def _generate_toc(md: str) -> list[dict]:
    toc = []
    for match in re.finditer(r"^(#{2,4})\s+(.+)", md, re.MULTILINE):
        level = len(match.group(1))
        text = match.group(2).strip()
        anchor = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
        toc.append({"level": level, "text": text, "anchor": anchor})
    return toc


def _md_to_html(md: str) -> str:
    """Simple markdown to HTML converter."""
    lines = md.split("\n")
    html_lines = []
    in_code = False
    in_list = False
    code_lang = ""

    for line in lines:
        # Code blocks
        if line.startswith("```"):
            if in_code:
                html_lines.append("</code></pre>")
                in_code = False
            else:
                code_lang = line[3:].strip()
                cls = f' class="language-{code_lang}"' if code_lang else ""
                html_lines.append(f"<pre><code{cls}>")
                in_code = True
            continue

        if in_code:
            html_lines.append(html_mod.escape(line))
            continue

        # Close list if needed
        if in_list and not line.startswith("- ") and not line.startswith("* ") and not re.match(r"^\d+\.", line):
            html_lines.append("</ul>")
            in_list = False

        # Headers
        h_match = re.match(r"^(#{1,6})\s+(.+)", line)
        if h_match:
            level = len(h_match.group(1))
            text = h_match.group(2)
            anchor = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
            html_lines.append(f'<h{level} id="{anchor}">{_inline_md(text)}</h{level}>')
            continue

        # Horizontal rule
        if re.match(r"^---+\s*$", line):
            html_lines.append("<hr>")
            continue

        # Unordered list
        if line.startswith("- ") or line.startswith("* "):
            if not in_list:
                html_lines.append("<ul>")
                in_list = True
            html_lines.append(f"<li>{_inline_md(line[2:])}</li>")
            continue

        # Tables (simple)
        if "|" in line and not line.startswith("|---"):
            if line.startswith("|"):
                cells = [c.strip() for c in line.split("|")[1:-1]]
                html_lines.append("<tr>" + "".join(f"<td>{_inline_md(c)}</td>" for c in cells) + "</tr>")
            continue

        # Empty line
        if not line.strip():
            html_lines.append("")
            continue

        # Paragraph
        html_lines.append(f"<p>{_inline_md(line)}</p>")

    if in_code:
        html_lines.append("</code></pre>")
    if in_list:
        html_lines.append("</ul>")

    return "\n".join(html_lines)


def _inline_md(text: str) -> str:
    """Convert inline markdown (bold, italic, code, links)."""
    text = html_mod.escape(text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"\*(.+?)\*", r"<em>\1</em>", text)
    text = re.sub(r"`(.+?)`", r"<code>\1</code>", text)
    text = re.sub(r"\[(.+?)\]\((.+?)\)", r'<a href="\2">\1</a>', text)
    return text


def _render_page(page_title, content, toc, nav, site_title):
    toc_html = ""
    if toc:
        toc_items = "\n".join(
            f'<a href="#{t["anchor"]}" class="toc-{t["level"]}">{html_mod.escape(t["text"])}</a>'
            for t in toc
        )
        toc_html = f'<nav class="toc"><h3>On this page</h3>{toc_items}</nav>'

    nav_html = "\n".join(f'<a href="{n["href"]}">{html_mod.escape(n["title"])}</a>' for n in nav)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html_mod.escape(page_title)} — {html_mod.escape(site_title)}</title>
<link rel="stylesheet" href="docs.css">
</head>
<body>
<div class="layout">
  <aside class="sidebar"><h2>{html_mod.escape(site_title)}</h2>
    <input type="search" id="doc-search" placeholder="Search docs...">
    <nav class="sidebar-nav">{nav_html}</nav>
  </aside>
  <main class="content">{content}</main>
  {toc_html}
</div>
<script>
document.getElementById('doc-search').addEventListener('input', async function(e) {{
  const q = e.target.value.toLowerCase();
  if (!q) return;
  const idx = await fetch('search-index.json').then(r=>r.json());
  const matches = idx.filter(p => p.title.toLowerCase().includes(q));
  // Simple highlight in sidebar
  document.querySelectorAll('.sidebar-nav a').forEach(a => {{
    a.style.fontWeight = matches.some(m => a.href.includes(m.href)) ? 'bold' : '';
  }});
}});
</script>
</body>
</html>"""


def _render_index(site_title, nav):
    links = "\n".join(f'<li><a href="{n["href"]}">{html_mod.escape(n["title"])}</a></li>' for n in nav)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html_mod.escape(site_title)}</title>
<link rel="stylesheet" href="docs.css">
</head>
<body>
<div class="index-page">
  <h1>{html_mod.escape(site_title)}</h1>
  <p>Self-hosted browser-based remote access hub with integrated diagnostics.</p>
  <ul class="page-list">{links}</ul>
</div>
</body>
</html>"""


def _get_css():
    return """
:root{--bg:#0a0a0a;--fg:#e4e4e7;--sidebar:#111;--card:#1a1a1a;--accent:#22c55e;--dim:#666;--bdr:#222}
*{margin:0;padding:0;box-sizing:border-box}
body{background:var(--bg);color:var(--fg);font:15px/1.7 -apple-system,system-ui,sans-serif}
.layout{display:grid;grid-template-columns:250px 1fr 200px;min-height:100vh}
.sidebar{background:var(--sidebar);padding:1.5rem;border-right:1px solid var(--bdr);position:sticky;top:0;height:100vh;overflow-y:auto}
.sidebar h2{color:var(--accent);font-size:1.2rem;margin-bottom:1rem}
.sidebar input{width:100%;padding:6px 10px;background:var(--card);border:1px solid var(--bdr);color:var(--fg);border-radius:4px;margin-bottom:1rem}
.sidebar-nav a{display:block;padding:4px 8px;color:var(--dim);text-decoration:none;font-size:0.9rem;border-radius:3px}
.sidebar-nav a:hover{color:var(--fg);background:var(--card)}
.content{padding:2rem 3rem;max-width:900px}
.content h1,.content h2,.content h3{margin:1.5rem 0 0.5rem;color:var(--fg)}
.content h1{color:var(--accent);border-bottom:1px solid var(--bdr);padding-bottom:0.5rem}
.content p{margin:0.5rem 0}
.content pre{background:var(--card);padding:1rem;border-radius:6px;overflow-x:auto;margin:1rem 0;border:1px solid var(--bdr)}
.content code{font-family:'Fira Code',monospace;font-size:0.9em}
.content a{color:var(--accent)}
.content ul{padding-left:1.5rem;margin:0.5rem 0}
.content hr{border:none;border-top:1px solid var(--bdr);margin:1.5rem 0}
.toc{padding:1.5rem;position:sticky;top:0;height:100vh;overflow-y:auto}
.toc h3{font-size:0.85rem;color:var(--dim);text-transform:uppercase;margin-bottom:0.5rem}
.toc a{display:block;font-size:0.85rem;color:var(--dim);text-decoration:none;padding:2px 0}
.toc a:hover{color:var(--accent)}
.toc .toc-3{padding-left:12px}.toc .toc-4{padding-left:24px}
.index-page{max-width:700px;margin:4rem auto;padding:2rem}
.index-page h1{color:var(--accent);margin-bottom:0.5rem}
.page-list{list-style:none;padding:0;margin-top:2rem}
.page-list li{margin:0.3rem 0}
.page-list a{color:var(--accent);text-decoration:none;font-size:1.05rem}
@media(max-width:900px){.layout{grid-template-columns:1fr}.sidebar,.toc{display:none}}
"""
