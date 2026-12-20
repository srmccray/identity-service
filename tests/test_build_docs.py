"""Unit, Hypothesis, and workflow contract tests for scripts/build_docs.py (TASK-0035)."""

from __future__ import annotations

import json
import string
import sys
from pathlib import Path

from hypothesis import given
from hypothesis import strategies as st

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts import build_docs  # noqa: E402


def test_build_docs_renders_diataxis_html_and_openapi(tmp_path: Path) -> None:
    out_dir = tmp_path / "site"
    summary = build_docs.build_docs_site(
        docs_dir=REPO_ROOT / "docs",
        out_dir=out_dir,
        base_url="/identity-service/",
        export_openapi=True,
    )
    assert summary["pages_built"] >= 10
    assert summary["openapi_written"] is True
    index_html = (out_dir / "index.html").read_text(encoding="utf-8")
    assert "identity-service" in index_html
    assert "/identity-service/openapi.json" in index_html
    assert (out_dir / "how-to" / "infra" / "index.html").is_file()
    openapi = json.loads((out_dir / "openapi.json").read_text(encoding="utf-8"))
    assert "/healthz" in openapi["paths"]


def test_build_docs_escapes_html_and_rewrites_md_links() -> None:
    rendered = build_docs.markdown_to_html(
        "# Hello <script>alert(1)</script>\n\n"
        "See [Guide](../how-to/infra/index.md#rollback) and "
        "[Ext](https://example.com/a.md).\n"
    )
    assert "<script>" not in rendered
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in rendered
    assert 'href="../how-to/infra/index.html#rollback"' in rendered
    assert 'href="https://example.com/a.md"' in rendered


def test_workflows_use_node24_actions_and_all_portal_tests() -> None:
    ci_yml = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    deploy_yml = (REPO_ROOT / ".github" / "workflows" / "deploy.yml").read_text(encoding="utf-8")
    pages_yml = (REPO_ROOT / ".github" / "workflows" / "deploy-pages.yml").read_text(
        encoding="utf-8"
    )
    pre_push = (REPO_ROOT / "scripts" / "hooks" / "pre-push").read_text(encoding="utf-8")

    for yml in (ci_yml, deploy_yml, pages_yml):
        assert "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1" in yml
        assert "actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0" in yml
        assert "astral-sh/setup-uv@36300bab3f61b84e19f32b6bd26b7897f3c7e951" in yml
        assert "actions/checkout@v4" not in yml
        assert "actions/setup-python@v5" not in yml

    assert "actions/configure-pages@45bfe0192ca1faeb007ade9deae92b16b8254a0d" in pages_yml
    assert "actions/upload-pages-artifact@184611a949513b20f61dfa428290541c8711cfdf" in pages_yml
    assert "actions/deploy-pages@368f82528645a54fb793d4d04e342629a3f51346" in pages_yml
    assert "scripts/build_docs.py" in pages_yml
    assert "command -v spec-ops" not in pages_yml

    for target in (ci_yml, deploy_yml, pre_push):
        assert "node --test portal/tests/*.test.mjs infra/tests/stack.test.mjs" in target


@given(st.text(alphabet=st.characters(blacklist_categories=("Cs",)), max_size=60))
def test_property_render_inline_never_emits_raw_script_tag(sample: str) -> None:
    rendered = build_docs.render_inline(f"<script>{sample}</script>")
    assert "<script>" not in rendered.lower()


@given(
    st.text(alphabet=string.ascii_lowercase + string.digits + "-_/", min_size=1, max_size=30),
    st.text(alphabet=string.ascii_lowercase + string.digits + "-_", max_size=15),
)
def test_property_rewrite_markdown_link_converts_md_suffix(rel_path: str, frag: str) -> None:
    target = f"{rel_path}.md" + (f"#{frag}" if frag else "")
    rewritten = build_docs.rewrite_markdown_link(target)
    if target.startswith("#"):
        assert rewritten == target
    else:
        assert rewritten.startswith(f"{rel_path}.html")
        if frag:
            assert rewritten.endswith(f"#{frag}")
