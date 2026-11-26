import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Set

import pymupdf

MANIFEST_PATH = Path("taxonomy_manifest.json")
RENDERED_MD_DIR = Path("output_rendered_md")
SVG_DIR = Path("assets_svg")

PILOT_SLUGS = {
    "05_quantum_mechanics",
    "04_enzymology",
    "04_spectroscopy",
}

BAD_UNICODE_RE = re.compile(
    r"[\u00bd\u2153\u2154\u00bc\u00be\u2206\u0394\u2207\u2192\u2190\u2194"
    r"\u21cc\u21d2\u2264\u2265\u2260\u2248\u00b1\u00d7\u00b7\u221e\u221d"
    r"\u221a\u222b\u2211\u2202\u00b0\u03b1-\u03c9\u03a9\u2080-\u2084\u00b2"
    r"\u00b3\u207b\u207a]"
)
LITERAL_U_RE = re.compile(r"\\u(?:2192|2190|2194|21cc|2206|0394)", re.IGNORECASE)
LEAKED_CHEMFIG_RE = re.compile(r"\\chemfig\s*\{|\\schemestart\b|\\schemestop\b")


def normalize_key(text: str) -> str:
    s = text.lower().replace("&", " and ")
    s = re.sub(r"[\$\^\{\}\\_]", "", s)
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return " ".join(s.split())


def collect_target_topics(manifest: Dict[str, Any], pilot: bool) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for ch in manifest["chapters"]:
        for t in ch["topics"]:
            if pilot and t["topic_slug"] not in PILOT_SLUGS:
                continue
            item = dict(t)
            item["chapter_slug"] = ch["chapter_slug"]
            out.append(item)
    return out


def audit_markdown_files(topics: List[Dict[str, Any]], failures: List[str]) -> Set[str]:
    referenced_svgs: Set[str] = set()
    for t in topics:
        md_path = RENDERED_MD_DIR / t["chapter_slug"] / f"{t['topic_slug']}.md"
        if not md_path.exists():
            failures.append(f"Missing rendered Markdown: {md_path}")
            continue

        txt = md_path.read_text(encoding="utf-8")
        if LEAKED_CHEMFIG_RE.search(txt):
            failures.append(f"Leaked chemfig/schemestart in {md_path}")
        if LITERAL_U_RE.search(txt):
            failures.append(f"Literal \\uXXXX escape in {md_path}")
        if BAD_UNICODE_RE.search(txt):
            failures.append(f"Raw Unicode math/symbol in {md_path}")

        headings = {
            normalize_key(m.group(1))
            for m in re.finditer(r"(?m)^###\s+(.+)$", txt)
            if "topic concept map" not in normalize_key(m.group(1))
        }
        for c in t["concepts"]:
            ckey = normalize_key(c["specific_concept"])
            if not any(ckey in h or h in ckey for h in headings):
                failures.append(f"Missing concept '{c['specific_concept']}' in {md_path.name}")

        for img_m in re.finditer(r"!\[[^\]]*\]\(([^)]+\.svg)\)", txt):
            svg_name = Path(img_m.group(1)).name
            referenced_svgs.add(svg_name)
            svg_file = SVG_DIR / svg_name
            if not svg_file.exists():
                failures.append(f"Missing SVG referenced by {md_path.name}: {svg_file}")
            else:
                svg_txt = svg_file.read_text(encoding="utf-8", errors="ignore")
                if "<svg" not in svg_txt or len(svg_txt) < 200:
                    failures.append(f"Empty/corrupt SVG: {svg_file}")

    return referenced_svgs


def audit_html_and_pdf(html_path: Path, pdf_path: Path, failures: List[str]) -> int:
    if html_path.exists():
        html_txt = html_path.read_text(encoding="utf-8", errors="ignore")
        if "katex-error" in html_txt:
            failures.append("Found 'katex-error' class in compiled_notes.html")
        if "@@MATH_TOKEN_" in html_txt:
            failures.append("Unreplaced @@MATH_TOKEN_ found in compiled_notes.html")

    if not pdf_path.exists():
        failures.append(f"Compiled PDF missing: {pdf_path}")
        return 0

    doc = pymupdf.open(str(pdf_path))
    pages = len(doc)
    if pages == 0:
        failures.append(f"Compiled PDF has 0 pages: {pdf_path}")
        doc.close()
        return 0

    for pno in range(pages):
        page_txt = doc[pno].get_text("text")
        if "\\chemfig{" in page_txt or "\\schemestart" in page_txt:
            failures.append(f"Raw \\chemfig/\\schemestart text on PDF page {pno + 1}")
        if LITERAL_U_RE.search(page_txt):
            failures.append(f"Literal \\uXXXX escape on PDF page {pno + 1}")

    doc.close()
    return pages


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pilot", action="store_true")
    parser.add_argument("--pdf", default=None)
    args = parser.parse_args()

    failures: List[str] = []
    if not MANIFEST_PATH.exists():
        failures.append(f"Missing {MANIFEST_PATH}")
    if failures:
        print("DP5_AUDIT_FAIL:")
        for f in failures:
            print("  -", f)
        sys.exit(1)

    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    topics = collect_target_topics(manifest, pilot=args.pilot)
    audit_markdown_files(topics, failures)

    pdf_path = Path(
        args.pdf
        or ("JGEEBILS_Pilot_Notes.pdf" if args.pilot else "JGEEBILS_Master_Concept_Notes.pdf")
    )
    pages = audit_html_and_pdf(Path("compiled_notes.html"), pdf_path, failures)

    if failures:
        print("DP5_AUDIT_FAIL:")
        for f in failures:
            print("  -", f)
        sys.exit(1)

    print(
        f"DP5_VERIFIED_OK | mode={'pilot' if args.pilot else 'full'} "
        f"| topics={len(topics)} | pdf={pdf_path} | pages={pages}"
    )


if __name__ == "__main__":
    main()

