"""Unit, Hypothesis, and workflow contract tests for platform_ci.scaffold.docs_site (TASK-0035, TASK-0077)."""

from __future__ import annotations

import json
import string
import sys
from pathlib import Path

from hypothesis import given
from hypothesis import strategies as st
from platform_ci.scaffold import (
    HOOK_TEMPLATES,
    build_static_site,
    render_markdown_to_html,
    rewrite_markdown_link,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts import export_openapi  # noqa: E402


def test_build_docs_renders_diataxis_html_and_openapi(tmp_path: Path) -> None:
    out_dir = tmp_path / "site"
    openapi_path = tmp_path / "openapi.json"
    export_openapi.main(["--out", str(openapi_path)])
    written = build_static_site(
        REPO_ROOT / "docs",
        out_dir,
        base_url="/identity-service/",
        site_title="Identity Service",
        openapi_file=openapi_path,
    )
    assert len(written) >= 10
    index_html = (out_dir / "index.html").read_text(encoding="utf-8")
    assert "Identity Service" in index_html
    assert "openapi.json" in index_html
    assert (out_dir / "how-to" / "infra" / "index.html").is_file()
    openapi = json.loads((out_dir / "openapi.json").read_text(encoding="utf-8"))
    assert "/healthz" in openapi["paths"]


def test_build_docs_escapes_html_and_rewrites_md_links() -> None:
    rendered = render_markdown_to_html(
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

    assert "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1" in ci_yml
    assert "actions/checkout@v4" not in ci_yml
    assert "actions/setup-python@v5" not in ci_yml
    assert "srmccray/platform-ci/actions/setup-toolchain@" in ci_yml
    assert "srmccray/platform-ci/.github/workflows/reusable-deploy-serverless.yml@" in deploy_yml
    assert "srmccray/platform-ci/.github/workflows/reusable-deploy-pages.yml@" in pages_yml
    assert "openapi-export-cmd:" in pages_yml
    assert "uv run pytest" in HOOK_TEMPLATES["pre-push"]
    assert "node --test portal/tests/*.test.mjs infra/tests/stack.test.mjs" in ci_yml


@given(st.text(alphabet=st.characters(blacklist_categories=("Cs",)), max_size=60))
def test_property_render_inline_never_emits_raw_script_tag(sample: str) -> None:
    rendered = render_markdown_to_html(f"<script>{sample}</script>")
    assert "<script>" not in rendered.lower()


@given(
    st.text(alphabet=string.ascii_lowercase + string.digits + "-_/", min_size=1, max_size=30),
    st.text(alphabet=string.ascii_lowercase + string.digits + "-_", max_size=15),
)
def test_property_rewrite_markdown_link_converts_md_suffix(rel_path: str, frag: str) -> None:
    target = f"{rel_path}.md" + (f"#{frag}" if frag else "")
    rewritten = rewrite_markdown_link(target)
    if target.startswith("#"):
        assert rewritten == target
    else:
        assert rewritten.startswith(f"{rel_path}.html")
        if frag:
            assert rewritten.endswith(f"#{frag}")
