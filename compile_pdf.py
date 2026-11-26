import argparse
import html as html_lib
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Tuple

import markdown
import pymupdf

from llm_connector import init_jgeebils_router, query_jgeebils
from prompt_templates import (
    BARE_LATEX_TOKEN_RE,
    UNICODE_REPLACEMENTS,
    clean_math_expression,
    decode_literal_u_escapes,
)

MANIFEST_PATH = Path("taxonomy_manifest.json")
RENDERED_MD_DIR = Path("output_rendered_md")
SVG_DIR = Path("assets_svg")
REPORT_PATH = Path("pdf_build_report.json")

DISPLAY_MATH_RE = re.compile(
    r"\$\$((?:(?!\n\s*\n)[\s\S])*?)\$\$|\\\[((?:(?!\n\s*\n)[\s\S])*?)\\\]"
)
INLINE_MATH_RE = re.compile(
    r"(?<!\$)\$([^$\n]+?)\$(?!\$)|\\\(([^\n]+?)\\\)"
)
NESTED_BRACE = r"\{(?:[^{}]|\{[^{}]*\})*\}"
BARE_TEX_RE = re.compile(
    rf"(\\frac{NESTED_BRACE}{NESTED_BRACE}|\\ce{NESTED_BRACE})"
)


def ensure_katex_runner(work_dir: Path) -> Tuple[Path, str]:
    node = shutil.which("node")
    katex_dir = Path("node_modules/katex/dist")
    css_path = katex_dir / "katex.min.css"
    if not node or not css_path.exists():
        raise RuntimeError(
            "Node or local KaTeX missing. Run: npm install katex"
        )

    js_file = work_dir / "render_katex.js"
    js_code = "\n".join([
        "const fs = require('fs');",
        "const katex = require('katex');",
        "require('katex/contrib/mhchem');",
        "const items = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));",
        "const out = items.map((item, idx) => {",
        "  try {",
        "    const html = katex.renderToString(item.tex, {",
        "      displayMode: item.display,",
        "      output: 'html',",
        "      throwOnError: true,",
        "      strict: 'ignore'",
        "    });",
        "    return { ok: true, index: idx, html, error: null };",
        "  } catch (e) {",
        "    return { ok: false, index: idx, html: null, error: String(e && e.message ? e.message : e) };",
        "  }",
        "});",
        "fs.writeFileSync(process.argv[3], JSON.stringify(out), 'utf8');",
    ])
    js_file.write_text(js_code, encoding="utf-8")

    css_raw = css_path.read_text(encoding="utf-8")
    fonts_uri = (katex_dir / "fonts").resolve().as_uri()
    css_fixed = css_raw.replace("url(fonts/", f"url({fonts_uri}/")
    return js_file, css_fixed


def _run_katex_pass(
    js_file: Path, items: List[Dict[str, Any]], work_dir: Path, tag: str
) -> List[Dict[str, Any]]:
    in_json = work_dir / f"math_in_{tag}.json"
    out_json = work_dir / f"math_out_{tag}.json"
    in_json.write_text(json.dumps(items), encoding="utf-8")

    env = os.environ.copy()
    env["NODE_PATH"] = str(Path("node_modules").resolve())
    res = subprocess.run(
        ["node", str(js_file), str(in_json), str(out_json)],
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
    )
    if res.returncode != 0 or not out_json.exists():
        raise RuntimeError(f"KaTeX render failed: {res.stderr[:300]}")
    return json.loads(out_json.read_text(encoding="utf-8"))


def _repair_tex_via_llm(
    router: Any, bad_tex: str, katex_err: str
) -> Optional[str]:
    if router is None:
        return None
    prompt = (
        "Fix this KaTeX / mhchem expression so it compiles cleanly under "
        "KaTeX with throwOnError=true.\n"
        f"KATEX ERROR: {katex_err}\n"
        f"BROKEN EXPRESSION: {bad_tex}\n"
        "Return ONLY the corrected raw LaTeX expression (no $ delimiters, "
        "no markdown fences, no commentary)."
    )
    try:
        reply, _ = query_jgeebils(
            router, prompt, temperature=0.1, max_tokens=512, validate_chunk=False
        )
        cleaned = reply.strip().strip("`")
        if cleaned.startswith("$$") and cleaned.endswith("$$") and len(cleaned) > 4:
            cleaned = cleaned[2:-2].strip()
        elif cleaned.startswith("$") and cleaned.endswith("$") and len(cleaned) > 2:
            cleaned = cleaned[1:-1].strip()
        return cleaned or None
    except Exception:
        return None


def batch_render_math(
    items: List[Dict[str, Any]], work_dir: Path
) -> Tuple[List[str], str, int]:
    js_file, katex_css = ensure_katex_runner(work_dir)
    if not items:
        return [], katex_css, 0

    results = _run_katex_pass(js_file, items, work_dir, "pass1")
    repaired_cnt = 0
    router_box: Dict[str, Any] = {}

    failed_indices = [r["index"] for r in results if not r.get("ok")]
    if failed_indices:
        # First try deterministic clean_math_expression on failed items
        retry_items = []
        for idx in failed_indices:
            fixed_tex = clean_math_expression(items[idx]["tex"])
            retry_items.append({"tex": fixed_tex, "display": items[idx]["display"]})
        retry_res = _run_katex_pass(js_file, retry_items, work_dir, "pass2")
        for orig_idx, r_obj in zip(failed_indices, retry_res):
            if r_obj.get("ok"):
                results[orig_idx] = r_obj
                items[orig_idx]["tex"] = retry_items[failed_indices.index(orig_idx)]["tex"]
                repaired_cnt += 1
            else:
                results[orig_idx]["error"] = r_obj.get("error") or results[orig_idx].get("error")

    # Second, repair any still-failing equations via broutegpt connector
    still_failed = [r["index"] for r in results if not r.get("ok")]
    if still_failed:
        if "router" not in router_box:
            try:
                router_box["router"] = init_jgeebils_router(option="deep", timeout=90)
            except Exception:
                router_box["router"] = None

        llm_items = []
        valid_map = []
        for idx in still_failed:
            fixed_tex = _repair_tex_via_llm(
                router_box.get("router"),
                items[idx]["tex"],
                str(results[idx].get("error") or "KaTeX parse error"),
            )
            if fixed_tex:
                llm_items.append({"tex": clean_math_expression(fixed_tex), "display": items[idx]["display"]})
                valid_map.append(idx)

        if llm_items:
            llm_res = _run_katex_pass(js_file, llm_items, work_dir, "pass3")
            for idx, r_obj in zip(valid_map, llm_res):
                if r_obj.get("ok"):
                    results[idx] = r_obj
                    repaired_cnt += 1

    rendered_htmls: List[str] = []
    unresolved: List[Dict[str, Any]] = []
    for idx, r_obj in enumerate(results):
        if r_obj.get("ok") and r_obj.get("html"):
            rendered_htmls.append(r_obj["html"])
        else:
            err_msg = str(r_obj.get("error") or "KaTeX error")
            unresolved.append({"index": idx, "tex": items[idx]["tex"], "error": err_msg})
            # Non-error-class fallback so .katex-error never pollutes PDF
            rendered_htmls.append(f"<code class='math-fallback'>{html_lib.escape(items[idx]['tex'])}</code>")

    if unresolved:
        print(f"    [katex-warn] {len(unresolved)} equation(s) could not compile under strict KaTeX:")
        for u in unresolved[:10]:
            print(f"      - #{u['index']}: {u['error'][:120]} | tex={u['tex'][:80]}")

    return rendered_htmls, katex_css, repaired_cnt


def _clean_tex_for_katex(tex: str) -> str:
    out = re.sub(r"(?m)%%[^\n]*", "", decode_literal_u_escapes(tex))
    for u, repl in UNICODE_REPLACEMENTS.items():
        out = out.replace(u, repl)
    out = re.sub(
        r"\\(cdot|times|ln|log|sin|cos|tan|exp|approx|propto|neq|leq|geq)([A-Za-z])",
        r"\\\1 \2",
        out,
    )
    out = out.replace("\\\\cdot", "\\cdot")
    return clean_math_expression(out)


def protect_and_collect_math(
    md_text: str, math_bag: List[Dict[str, Any]]
) -> str:
    # Unwrap backticked math ($...$ or LaTeX tokens like `B_{0}` or `\delta`)
    text = decode_literal_u_escapes(md_text)
    text = re.sub(r"`(\$[^`\n]+?\$)`", r"\1", text)
    text = re.sub(
        r"`(\\[A-Za-z]+(?:\{[^{}]*\})*|[A-Za-z]_(?:\{[^{}]+\}|[A-Za-z0-9]+)|[A-Za-z]\^(?:\{[^{}]+\}|[0-9+\-]+))`",
        r"$\1$",
        text,
    )

    def _sub_disp(m: re.Match) -> str:
        tex = _clean_tex_for_katex((m.group(1) or m.group(2) or "").strip())
        idx = len(math_bag)
        math_bag.append({"tex": tex, "display": True})
        return f"\n\n@@MATH_TOKEN_{idx}@@\n\n"

    def _sub_inl(m: re.Match) -> str:
        tex = _clean_tex_for_katex((m.group(1) or m.group(2) or "").strip())
        idx = len(math_bag)
        math_bag.append({"tex": tex, "display": False})
        return f"@@MATH_TOKEN_{idx}@@"

    def _sub_bare(m: re.Match) -> str:
        tex = _clean_tex_for_katex(m.group(1).strip())
        idx = len(math_bag)
        math_bag.append({"tex": tex, "display": False})
        return f"@@MATH_TOKEN_{idx}@@"

    step1 = DISPLAY_MATH_RE.sub(_sub_disp, text)
    step2 = INLINE_MATH_RE.sub(_sub_inl, step1)
    step3 = BARE_TEX_RE.sub(_sub_bare, step2)
    return BARE_LATEX_TOKEN_RE.sub(_sub_bare, step3)


def inline_svgs(html_body: str, md_dir: Path) -> Tuple[str, int]:
    count = 0

    def _repl_img(m: re.Match) -> str:
        nonlocal count
        alt_txt, src = m.group(1), m.group(2)
        svg_path = (md_dir / src).resolve()
        if not svg_path.exists():
            svg_path = (SVG_DIR / Path(src).name).resolve()
        if not svg_path.exists():
            return ""

        raw_svg = svg_path.read_text(encoding="utf-8", errors="ignore")
        raw_svg = re.sub(r"<\?xml[\s\S]*?\?>", "", raw_svg).strip()
        count += 1
        cap = html_lib.escape(alt_txt)
        return (
            f"<figure class='diagram-box'>{raw_svg}"
            f"<figcaption>{cap}</figcaption></figure>"
        )

    img_tag_re = re.compile(
        r'<img[^>]*alt="([^"]*)"[^>]*src="([^"]+\.svg)"[^>]*/?>',
        re.IGNORECASE,
    )
    updated = img_tag_re.sub(_repl_img, html_body)
    return updated, count


def build_css(katex_css: str) -> str:
    base = "\n".join([
        "@page { size: A4; margin: 16mm 15mm 16mm 15mm; }",
        "* { box-sizing: border-box; -webkit-print-color-adjust: exact;",
        "    print-color-adjust: exact; }",
        "body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI',",
        "  Helvetica, Arial, sans-serif; font-size: 10.5pt; line-height: 1.55;",
        "  color: #1e293b; margin: 0; }",
        ".cover { border-bottom: 3px solid #0f172a; padding-bottom: 14px;",
        "  margin-bottom: 18px; }",
        ".cover h1 { font-size: 21pt; color: #0f172a; margin: 0 0 8px 0; }",
        ".meta-pill { display: inline-block; background: #f1f5f9;",
        "  border: 1px solid #cbd5e1; border-radius: 6px;",
        "  padding: 4px 10px; font-size: 9.5pt; color: #334155; }",
        ".toc { background: #f8fafc; border: 1px solid #e2e8f0;",
        "  border-radius: 8px; padding: 14px 18px; margin-bottom: 22px; }",
        ".toc h2 { margin-top: 0; font-size: 13.5pt; color: #0f172a; }",
        ".toc ul { margin: 4px 0 8px 18px; padding: 0; }",
        ".toc a { text-decoration: none; color: #1d4ed8; }",
        ".chapter-banner { break-before: page; page-break-before: always;",
        "  background: #0f172a; color: #ffffff; padding: 12px 16px;",
        "  border-radius: 8px; margin: 0 0 14px 0; }",
        ".chapter-banner h1 { margin: 0; font-size: 15.5pt; color: #fff; }",
        "h2 { color: #0f172a; border-bottom: 1.5px solid #cbd5e1;",
        "  padding-bottom: 4px; margin-top: 18px; font-size: 13pt;",
        "  break-after: avoid; }",
        "h3 { color: #1e3a8a; margin-top: 14px; font-size: 11.2pt;",
        "  break-after: avoid; }",
        "ul, ol { margin-top: 4px; margin-bottom: 10px; }",
        "li { margin-bottom: 4px; }",
        ".diagram-box { border: 1px solid #e2e8f0; border-radius: 8px;",
        "  padding: 10px; margin: 10px 0; text-align: center;",
        "  background: #ffffff; break-inside: avoid; }",
        ".diagram-box svg { max-width: 100%; height: auto;",
        "  max-height: 280px; }",
        ".diagram-box figcaption { font-size: 8.5pt; color: #64748b;",
        "  margin-top: 6px; }",
        ".katex-display { margin: 8px 0; overflow-x: hidden; }",
        "table { border-collapse: collapse; width: 100%; margin: 10px 0;",
        "  break-inside: avoid; }",
        "th, td { border: 1px solid #cbd5e1; padding: 6px 8px;",
        "  font-size: 9.5pt; text-align: left; }",
        "th { background: #f1f5f9; }",
    ])
    return katex_css + "\n" + base


def html_to_pdf_chromium(html_path: Path, out_pdf: Path) -> str:
    chrome_app = Path(
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    )
    if chrome_app.exists():
        cmd = [
            str(chrome_app),
            "--headless=new",
            "--no-pdf-header-footer",
            f"--print-to-pdf={out_pdf.resolve()}",
            html_path.resolve().as_uri(),
        ]
        res = subprocess.run(
            cmd, capture_output=True, text=True, timeout=600
        )

        if res.returncode == 0 and out_pdf.exists():
            return "chrome-headless"

    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.goto(html_path.resolve().as_uri(), wait_until="networkidle")
        page.pdf(
            path=str(out_pdf.resolve()),
            format="A4",
            print_background=True,
            margin={
                "top": "16mm",
                "bottom": "16mm",
                "left": "15mm",
                "right": "15mm",
            },
        )
        browser.close()
    return "playwright-chromium"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pilot", action="store_true")
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    out_pdf = Path(
        args.out
        or (
            "JGEEBILS_Pilot_Notes.pdf"
            if args.pilot
            else "JGEEBILS_Master_Concept_Notes.pdf"
        )
    )

    math_bag: List[Dict[str, Any]] = []
    toc_items: List[str] = []
    body_sections: List[str] = []
    included_topics = 0
    included_concepts = 0
    total_svgs = 0

    for ch in manifest["chapters"]:
        ch_slug = ch["chapter_slug"]
        ch_title = ch["master_chapter"]
        ch_topics_html: List[str] = []
        ch_toc_links: List[str] = []

        for t in ch["topics"]:
            t_slug = t["topic_slug"]
            md_path = RENDERED_MD_DIR / ch_slug / f"{t_slug}.md"
            if not md_path.exists():
                continue

            raw_md = md_path.read_text(encoding="utf-8")
            protected_md = protect_and_collect_math(raw_md, math_bag)
            html_frag = markdown.markdown(
                protected_md, extensions=["tables", "fenced_code"]
            )
            html_frag, svg_cnt = inline_svgs(html_frag, md_path.parent)
            total_svgs += svg_cnt

            sec_id = f"sec-{t_slug}"
            ch_toc_links.append(
                f"<li><a href='#{sec_id}'>"
                f"{html_lib.escape(t['topic'])}</a> "
                f"({t['concept_count']} concepts)</li>"
            )
            ch_topics_html.append(
                f"<section id='{sec_id}' class='topic-block'>"
                f"{html_frag}</section>"
            )
            included_topics += 1
            included_concepts += t["concept_count"]

        if ch_topics_html:
            ch_id = f"chap-{ch_slug}"
            toc_items.append(
                f"<li><a href='#{ch_id}'><strong>"
                f"{html_lib.escape(ch_title)}</strong></a>"
                f"<ul>{''.join(ch_toc_links)}</ul></li>"
            )
            body_sections.append(
                f"<div id='{ch_id}' class='chapter-banner'>"
                f"<h1>Chapter {ch['chapter_index']}: "
                f"{html_lib.escape(ch_title)}</h1></div>"
                + "\n".join(ch_topics_html)
            )

    assert included_topics > 0, "No rendered Markdown files found!"

    with tempfile.TemporaryDirectory() as tmp:
        rendered_math, katex_css, math_repaired = batch_render_math(math_bag, Path(tmp))
        full_body = "\n".join(body_sections)
        for idx, m_html in enumerate(rendered_math):
            full_body = full_body.replace(f"@@MATH_TOKEN_{idx}@@", m_html)

        assert full_body.count("@@MATH_TOKEN_") == 0

        css_block = build_css(katex_css)
        title_str = (
            "TIFR JGEEBILS Pilot Concept Notes (v2)"
            if args.pilot
            else "TIFR JGEEBILS Master Concept Notes (2017-2026)"
        )
        html_doc = "\n".join([
            "<!DOCTYPE html><html><head><meta charset='utf-8'>",
            f"<title>{html_lib.escape(title_str)}</title>",
            f"<style>{css_block}</style></head><body>",
            "<div class='cover'>",
            f"<h1>{html_lib.escape(title_str)}</h1>",
            f"<span class='meta-pill'>Chapters: {len(toc_items)} | "
            f"Topics: {included_topics} | Concepts: {included_concepts} | "
            f"Vector Diagrams: {total_svgs}</span>",
            "</div>",
            "<nav class='toc'><h2>Syllabus Contents</h2>",
            f"<ul>{''.join(toc_items)}</ul></nav>",
            full_body,
            "</body></html>",
        ])

        html_out = Path("compiled_notes.html")
        html_out.write_text(html_doc, encoding="utf-8")
        engine = html_to_pdf_chromium(html_out, out_pdf)

    doc = pymupdf.open(str(out_pdf))
    page_count = len(doc)
    doc.close()

    report = {
        "pdf_file": str(out_pdf),
        "engine": engine,
        "pages": page_count,
        "topics_included": included_topics,
        "concepts_included": included_concepts,
        "svgs_embedded": total_svgs,
        "math_equations_rendered": len(math_bag),
        "math_equations_repaired": math_repaired,
    }
    REPORT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("PDF compilation complete:", json.dumps(report))


if __name__ == "__main__":
    main()

