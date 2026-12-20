"""Self-contained static Diataxis documentation and OpenAPI builder for GitHub Pages."""

from __future__ import annotations

import argparse
import html
import re
import sys
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parent.parent
_SRC_DIR = _REPO_ROOT / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")
_INLINE_CODE_RE = re.compile(r"`([^`]+)`")
_BOLD_RE = re.compile(r"\*\*([^*]+)\*\*")
_EXTERNAL_PREFIXES = ("http://", "https://", "mailto:", "#", "data:")
_FRONTMATTER_RE = re.compile(r"^---\s*\n.*?\n---\s*\n", re.DOTALL)

_CSS = """
body{margin:0;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;
color:#1e293b;background:#f8fafc;display:flex;min-height:100vh}
nav{width:260px;flex-shrink:0;background:#0f172a;color:#e2e8f0;padding:20px;overflow-y:auto}
nav h2{font-size:14px;text-transform:uppercase;letter-spacing:.08em;color:#94a3b8;margin:16px 0 8px}
nav a{display:block;color:#cbd5e1;text-decoration:none;font-size:13px;padding:4px 0}
nav a:hover{color:#fff}
main{flex:1;max-width:900px;padding:32px 48px;line-height:1.6}
pre{background:#0f172a;color:#e2e8f0;padding:14px;border-radius:8px;overflow-x:auto}
code{background:#e2e8f0;padding:2px 5px;border-radius:4px;font-size:.92em}
pre code{background:none;padding:0;color:inherit}
table{border-collapse:collapse;width:100%;margin:16px 0}
th,td{border:1px solid #cbd5e1;padding:8px 10px;text-align:left;font-size:14px}
th{background:#f1f5f9}
blockquote{border-left:4px solid #a855f7;margin:12px 0;padding:4px 14px;color:#475569}
a{color:#7c3aed}
"""


def normalize_base_url(base_url: str) -> str:
    """Normalize a URL base prefix so it starts and ends with '/'."""
    cleaned = (base_url or "/").strip()
    if not cleaned or cleaned == "/":
        return "/"
    return "/" + cleaned.strip("/") + "/"


def strip_frontmatter(markdown_text: str) -> str:
    """Remove leading YAML frontmatter block if present."""
    return _FRONTMATTER_RE.sub("", markdown_text, count=1)


def rewrite_markdown_link(target: str) -> str:
    """Rewrite relative .md link targets to .html while leaving external URLs intact."""
    raw = target.strip()
    if not raw or raw.startswith(_EXTERNAL_PREFIXES):
        return raw
    path_part, sep, frag = raw.partition("#")
    if path_part.lower().endswith(".md"):
        rewritten = path_part[:-3] + ".html"
        return f"{rewritten}{sep}{frag}"
    return raw


def render_inline(text: str) -> str:
    """Escape HTML and render inline code, bold text, and rewritten Markdown links."""
    tokens: list[str] = []

    def _stash(fragment: str) -> str:
        idx = len(tokens)
        tokens.append(fragment)
        return f"\x00T{idx}\x00"

    def _replace_code(match: re.Match[str]) -> str:
        return _stash(f"<code>{html.escape(match.group(1), quote=True)}</code>")

    def _replace_link(match: re.Match[str]) -> str:
        label = html.escape(match.group(1), quote=True)
        href = html.escape(rewrite_markdown_link(match.group(2)), quote=True)
        return _stash(f'<a href="{href}">{label}</a>')

    working = _INLINE_CODE_RE.sub(_replace_code, text)
    working = _MD_LINK_RE.sub(_replace_link, working)
    escaped = html.escape(working, quote=True)
    escaped = _BOLD_RE.sub(r"<strong>\1</strong>", escaped)

    for idx, fragment in enumerate(tokens):
        escaped = escaped.replace(f"\x00T{idx}\x00", fragment)
    return escaped


def markdown_to_html(markdown_text: str) -> str:
    """Convert Markdown text into safe HTML supporting headings, code, lists, and tables."""
    body = strip_frontmatter(markdown_text)
    out: list[str] = []
    lines = body.splitlines()
    in_code = False
    code_lang = ""
    code_buf: list[str] = []
    in_list = False
    in_table = False

    def _close_blocks() -> None:
        nonlocal in_list, in_table
        if in_list:
            out.append("</ul>")
            in_list = False
        if in_table:
            out.append("</tbody></table>")
            in_table = False

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("```"):
            if in_code:
                code_html = html.escape("\n".join(code_buf), quote=False)
                cls = f' class="lang-{html.escape(code_lang, quote=True)}"' if code_lang else ""
                out.append(f"<pre><code{cls}>{code_html}</code></pre>")
                code_buf.clear()
                in_code = False
                code_lang = ""
            else:
                _close_blocks()
                in_code = True
                code_lang = stripped[3:].strip()
            continue

        if in_code:
            code_buf.append(line)
            continue

        if not stripped:
            _close_blocks()
            continue

        if stripped.startswith("|") and stripped.endswith("|"):
            cells = [cell.strip() for cell in stripped.strip("|").split("|")]
            if all(set(cell) <= {"-", ":", " "} and cell for cell in cells):
                continue
            if not in_table:
                _close_blocks()
                headers = "".join(f"<th>{render_inline(cell)}</th>" for cell in cells)
                out.append(f"<table><thead><tr>{headers}</tr></thead><tbody>")
                in_table = True
            else:
                row = "".join(f"<td>{render_inline(cell)}</td>" for cell in cells)
                out.append(f"<tr>{row}</tr>")
            continue

        if in_table:
            out.append("</tbody></table>")
            in_table = False

        if stripped.startswith("#"):
            level = len(stripped) - len(stripped.lstrip("#"))
            if 1 <= level <= 6 and (len(stripped) == level or stripped[level] == " "):
                _close_blocks()
                heading_text = stripped[level:].strip()
                out.append(f"<h{level}>{render_inline(heading_text)}</h{level}>")
                continue

        if stripped.startswith(("- ", "* ")):
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{render_inline(stripped[2:].strip())}</li>")
            continue

        _close_blocks()
        if stripped.startswith("> "):
            out.append(f"<blockquote>{render_inline(stripped[2:].strip())}</blockquote>")
        elif stripped in {"---", "***"}:
            out.append("<hr />")
        else:
            out.append(f"<p>{render_inline(stripped)}</p>")

    if in_code:
        out.append(f"<pre><code>{html.escape(chr(10).join(code_buf), quote=False)}</code></pre>")
    _close_blocks()
    return "\n".join(out)


def _extract_title(md_text: str, fallback: str) -> str:
    for line in strip_frontmatter(md_text).splitlines():
        s = line.strip()
        if s.startswith("# "):
            return s[2:].strip()
    return fallback


def _section_for(rel_path: Path) -> str:
    parts = rel_path.parts
    if len(parts) == 1:
        return "Overview"
    mapping = {
        "tutorials": "Tutorials",
        "how-to": "How-To Guides",
        "reference": "Reference",
        "explanation": "Explanation",
        "project": "Project Specs",
    }
    return mapping.get(parts[0], parts[0].title())


def _build_nav_html(entries: list[tuple[str, str, str]], base_url: str) -> str:
    grouped: dict[str, list[tuple[str, str]]] = {}
    for section, title, rel_html in entries:
        grouped.setdefault(section, []).append((title, rel_html))
    order = ["Overview", "Tutorials", "How-To Guides", "Reference", "Explanation", "Project Specs"]
    parts = [
        f'<a href="{html.escape(base_url, quote=True)}"><strong>identity-service Docs</strong></a>',
        f'<a href="{html.escape(base_url + "openapi.json", quote=True)}">OpenAPI JSON</a>',
    ]
    for section in order + [k for k in grouped if k not in order]:
        items = grouped.get(section)
        if not items:
            continue
        parts.append(f"<h2>{html.escape(section, quote=True)}</h2>")
        for title, rel_html in items[:40]:
            href = html.escape(base_url + rel_html, quote=True)
            parts.append(f'<a href="{href}">{html.escape(title, quote=True)}</a>')
    return "\n".join(parts)


def build_docs_site(
    *,
    docs_dir: Path,
    out_dir: Path,
    base_url: str = "/",
    export_openapi: bool = True,
) -> dict[str, Any]:
    """Build static HTML documentation from docs_dir into out_dir."""
    prefix = normalize_base_url(base_url)
    out_dir.mkdir(parents=True, exist_ok=True)
    md_files = sorted(
        path
        for path in docs_dir.rglob("*.md")
        if ".spec-ops" not in path.parts
    )
    entries: list[tuple[str, str, str]] = []
    pages: list[tuple[Path, str, str]] = []
    for md_path in md_files:
        rel = md_path.relative_to(docs_dir)
        raw = md_path.read_text(encoding="utf-8")
        title = _extract_title(raw, rel.stem)
        rel_html = rel.with_suffix(".html").as_posix()
        entries.append((_section_for(rel), title, rel_html))
        pages.append((rel, title, raw))

    nav_html = _build_nav_html(entries, prefix)
    for rel, title, raw in pages:
        target = out_dir / rel.with_suffix(".html")
        target.parent.mkdir(parents=True, exist_ok=True)
        body_html = markdown_to_html(raw)
        page = (
            "<!doctype html><html lang='en'><head><meta charset='utf-8' />"
            "<meta name='viewport' content='width=device-width,initial-scale=1' />"
            f"<title>{html.escape(title, quote=True)} — identity-service</title>"
            f"<style>{_CSS}</style></head>"
            f"<body><nav>{nav_html}</nav><main>{body_html}</main></body></html>"
        )
        target.write_text(page, encoding="utf-8")

    openapi_written = False
    if export_openapi:
        import json

        from composition.openapi_export import export_openapi_schema

        openapi_path = out_dir / "openapi.json"
        schema = export_openapi_schema()
        openapi_path.write_text(
            json.dumps(schema, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        openapi_written = True

    return {"pages_built": len(pages), "openapi_written": openapi_written, "base_url": prefix}


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for building static Diataxis docs and OpenAPI JSON."""
    parser = argparse.ArgumentParser(description="Build static Diataxis documentation site.")
    parser.add_argument("--docs-dir", type=Path, default=_REPO_ROOT / "docs")
    parser.add_argument("--out", type=Path, default=_REPO_ROOT / "site")
    parser.add_argument("--base-url", default="/")
    parser.add_argument("--skip-openapi", action="store_true")
    args = parser.parse_args(argv)

    summary = build_docs_site(
        docs_dir=args.docs_dir,
        out_dir=args.out,
        base_url=args.base_url,
        export_openapi=not args.skip_openapi,
    )
    sys.stdout.write(
        f"OK: built {summary['pages_built']} HTML pages "
        f"(openapi={summary['openapi_written']}, base_url={summary['base_url']})\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
