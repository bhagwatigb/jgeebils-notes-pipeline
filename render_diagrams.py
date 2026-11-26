import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pymupdf
from rdkit import Chem, RDLogger
from rdkit.Chem import AllChem
from rdkit.Chem.Draw import rdMolDraw2D

RDLogger.DisableLog("rdApp.*")

from llm_connector import MAX_CHEMFIG_CHARS, init_jgeebils_router

IN_MD_DIR = Path("output_md")
OUT_MD_DIR = Path("output_rendered_md")
SVG_DIR = Path("assets_svg")
MMD_CFG = Path("mermaid_config.json")
REPORT_FILE = Path("render_report.json")

FENCE_RE = re.compile(
    r"```(mermaid|chemfig|latex|tex|smiles|python-plot|python)[ \t]*\r?\n([\s\S]*?)```",
    re.IGNORECASE,
)


def get_repair_router() -> Any:
    try:
        return init_jgeebils_router(option="deep", force_refresh=False, timeout=90)
    except Exception as exc:
        print(f"    [router-warn] {exc}")
        return None


def sanitize_mermaid(code: str) -> str:
    decoded = (
        code.replace("\\u21cc", "<=>")
        .replace("\\u2194", "<->")
        .replace("\\u2192", "->")
        .replace("\\u2190", "<-")
        .replace("\\u2206", "Delta ")
        .replace("\\u0394", "Delta ")
    )
    clean = textwrap.dedent(decoded).strip()
    lines = clean.splitlines()
    if not lines:
        return clean
    header = lines[0].strip()
    out: List[str] = [header]

    for raw in lines[1:]:
        line = raw.replace("$", "")
        # Ensure node labels inside [...] or ([...]) are double-quoted
        def _q_rect(m: re.Match) -> str:
            nid, inner = m.group(1), m.group(2).strip()
            if inner.startswith('"') and inner.endswith('"'):
                return f"{nid}[{inner}]"
            safe = inner.replace('"', "'")
            return f'{nid}["{safe}"]'

        line = re.sub(r"\b([A-Za-z0-9_]+)\[([^\[\]\"]+)\]", _q_rect, line)
        out.append(line)
    return "\n".join(out) + "\n"


def render_mermaid(code: str, out_svg: Path) -> Tuple[bool, str]:
    clean_code = sanitize_mermaid(code)
    mmdc = shutil.which("mmdc")
    npx = shutil.which("npx")
    if not mmdc and not npx:
        return False, "Neither mmdc nor npx found in PATH."

    with tempfile.TemporaryDirectory() as tmp:
        in_mmd = Path(tmp) / "diagram.mmd"
        in_mmd.write_text(clean_code, encoding="utf-8")
        cmd = (
            [mmdc] if mmdc else [npx, "-y", "@mermaid-js/mermaid-cli"]
        ) + [
            "-i",
            str(in_mmd),
            "-o",
            str(out_svg),
            "-b",
            "transparent",
        ]
        if MMD_CFG.exists():
            cmd.extend(["-c", str(MMD_CFG.resolve())])

        res = subprocess.run(
            cmd, capture_output=True, text=True, timeout=60
        )
        if res.returncode == 0 and out_svg.exists():
            svg_txt = out_svg.read_text(encoding="utf-8", errors="ignore")
            if len(svg_txt) > 150 and "<text" in svg_txt:
                return True, "mmdc"
            return False, "Mermaid SVG compiled without <text> labels."
        err = (res.stderr or res.stdout or "mmdc error")[-450:]
        return False, err


def render_python_plot(code: str, out_svg: Path) -> Tuple[bool, str]:
    dedented = textwrap.dedent(code).strip()
    kept: List[str] = []
    for ln in dedented.splitlines():
        low = ln.strip().lower()
        if any(
            bad in low
            for bad in ("plt.show(", "plt.savefig(", "output_svg_path")
        ):
            continue
        kept.append(ln)

    script = "\n".join(kept)
    with tempfile.TemporaryDirectory() as tmp:
        py_file = Path(tmp) / "plot_job.py"
        wrapper = "\n".join([
            "import matplotlib",
            "matplotlib.use('Agg')",
            "import matplotlib.pyplot as plt",
            script,
            "plt.tight_layout()",
            f"plt.savefig({repr(str(out_svg.resolve()))}, format='svg',",
            "            bbox_inches='tight', dpi=200)",
            "plt.close('all')",
        ])
        py_file.write_text(wrapper + "\n", encoding="utf-8")
        res = subprocess.run(
            [sys.executable, str(py_file)],
            capture_output=True,
            text=True,
            timeout=45,
        )
        if res.returncode == 0 and out_svg.exists():
            if out_svg.stat().st_size > 300:
                return True, "matplotlib"
        err = (res.stderr or res.stdout or "plot error")[-450:]
        return False, err


def render_chemfig(code: str, out_svg: Path) -> Tuple[bool, str]:
    body = textwrap.dedent(code).strip()
    if ("\\chemfig" in body or "\\schemestart" in body) and len(body) > MAX_CHEMFIG_CHARS:
        return False, (
            f"chemfig block too large ({len(body)} > {MAX_CHEMFIG_CHARS} chars); "
            "convert to ```mermaid flowchart TD or ```smiles instead."
        )
    if "\\chemfig" not in body and "\\schemestart" not in body:
        return False, "No \\chemfig or \\schemestart found in block."

    tectonic = shutil.which("tectonic")
    if not tectonic:
        return False, "tectonic not installed"
    # Strip accidental \documentclass or \begin{document} wrappers
    if r"\begin{document}" in body:
        m = re.search(
            r"\\begin\{document\}([\s\S]*?)\\end\{document\}", body
        )
        if m:
            body = m.group(1).strip()

    tex_doc = "\n".join([
        r"\documentclass[border=6pt]{standalone}",
        r"\usepackage{chemfig}",
        r"\usetikzlibrary{arrows.meta}",
        r"\begin{document}",
        body,
        r"\end{document}",
    ])
    with tempfile.TemporaryDirectory() as tmp:
        tdir = Path(tmp)
        (tdir / "chem.tex").write_text(tex_doc, encoding="utf-8")
        res = subprocess.run(
            [tectonic, "chem.tex"],
            cwd=str(tdir),
            capture_output=True,
            text=True,
            timeout=90,
        )
        pdf_f = tdir / "chem.pdf"
        if res.returncode != 0 or not pdf_f.exists():
            err = (res.stderr or res.stdout or "tectonic error")[-500:]
            return False, err

        doc = pymupdf.open(str(pdf_f))
        svg_txt = doc[0].get_svg_image(text_as_path=True)
        doc.close()
        if "<svg" in svg_txt and len(svg_txt) > 200:
            out_svg.write_text(svg_txt, encoding="utf-8")
            return True, "tectonic-chemfig"
        return False, "Empty SVG from tectonic PDF"


def lookup_pubchem_smiles(name: str) -> Optional[str]:
    q = urllib.parse.quote(name.strip())
    url = (
        "https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/name/"
        f"{q}/property/CanonicalSMILES/JSON"
    )
    try:
        req = urllib.request.Request(
            url, headers={"User-Agent": "Mozilla/5.0"}
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            props = data["PropertyTable"]["Properties"][0]
            return props.get("CanonicalSMILES") or props.get(
                "ConnectivitySMILES"
            )
    except Exception:
        return None


def _extract_molecule_query_name(label: str) -> str:
    # Strip parenthetical notes like "NAD+ oxidized ring" -> "NAD+" or "Nicotinamide"
    base = re.sub(r"\([^)]*\)", "", label).strip()
    if " ring" in base.lower() and len(base.split()) > 1:
        base = re.sub(r"\s+ring\b.*", "", base, flags=re.IGNORECASE).strip()
    return base or label.strip()


def render_smiles(code: str, out_svg: Path) -> Tuple[bool, str]:
    mols = []
    legends = []
    for raw in textwrap.dedent(code).strip().splitlines():
        ln = raw.strip().strip("`")
        if not ln or ln.lower().startswith("smiles"):
            continue
        parts = [p.strip() for p in ln.split("|")]
        first_tok = parts[0]
        second_tok = parts[1] if len(parts) > 1 else ""

        # True PubChem-first resolution: query PubChem by name before trusting raw SMILES
        mol = None
        name_first = Chem.MolFromSmiles(first_tok) is None
        legend = (
            f"{first_tok} ({second_tok})" if (name_first and second_tok)
            else (second_tok or first_tok[:24])
        )
        query_names: List[str] = []
        if name_first:
            query_names.append(_extract_molecule_query_name(first_tok))
        if second_tok and Chem.MolFromSmiles(second_tok) is None:
            query_names.append(_extract_molecule_query_name(second_tok))

        for qname in query_names:
            fetched = lookup_pubchem_smiles(qname)
            if fetched:
                cand_mol = Chem.MolFromSmiles(fetched)
                if cand_mol is not None:
                    mol = cand_mol
                    break

        if mol is None:
            mol = Chem.MolFromSmiles(first_tok)

        if mol is not None:
            AllChem.Compute2DCoords(mol)
            mols.append(mol)
            legends.append(legend)

    if not mols:
        return False, f"No valid molecules parsed from: {code[:120]}"

    cols = min(len(mols), 3)
    rows = (len(mols) + cols - 1) // cols
    w, h = 280 * cols, 220 * rows
    drawer = rdMolDraw2D.MolDraw2DSVG(w, h, 280, 220)
    opts = drawer.drawOptions()
    opts.clearBackground = False
    opts.bondLineWidth = 2.0
    drawer.DrawMolecules(mols, legends=legends)
    drawer.FinishDrawing()
    out_svg.write_text(drawer.GetDrawingText(), encoding="utf-8")
    return True, "rdkit"


def render_block(lang: str, code: str, out_svg: Path) -> Tuple[bool, str]:
    lg = lang.lower()
    if lg == "mermaid":
        return render_mermaid(code, out_svg)
    if lg in ("python-plot", "python"):
        return render_python_plot(code, out_svg)
    if lg == "chemfig":
        return render_chemfig(code, out_svg)
    if lg == "smiles":
        return render_smiles(code, out_svg)
    return False, f"Unsupported engine: {lang}"


def repair_code_via_llm(
    router: Any, lang: str, bad_code: str, err_msg: str
) -> Optional[str]:
    if router is None:
        return None
    extra = ""
    if lang == "chemfig":
        extra = (
            "Output ONLY valid \\chemfig{...} or \\schemestart...\\schemestop "
            "LaTeX commands (no \\documentclass). If the concept is a large "
            "protein or non-chemical diagram, convert it to a valid "
            "```mermaid flowchart TD block instead."
        )
    elif lang == "python-plot":
        extra = (
            "Fix the Python/Matplotlib error. Do NOT call plt.savefig() or "
            "plt.show()."
        )
    elif lang == "smiles":
        extra = (
            "Output valid canonical SMILES as `SMILES | Molecule Name` on "
            "each line."
        )

    prompt = (
        f"Fix this `{lang}` diagram block so it compiles without errors.\n"
        f"COMPILER ERROR:\n{err_msg}\n\n"
        f"BROKEN CODE:\n```{lang}\n{textwrap.dedent(bad_code).strip()}\n```\n\n"
        f"{extra}\nReturn ONLY the corrected fenced code block."
    )
    try:
        reply, _ = router.query(prompt, temperature=0.1, max_tokens=2048)
        m = FENCE_RE.search(reply)
        if m:
            return f"{m.group(1).lower()}@@SPLIT@@{m.group(2).strip()}"
    except Exception:
        return None
    return None


def process_file(
    md_path: Path, router_box: Dict[str, Any]
) -> Dict[str, Any]:
    rel = md_path.relative_to(IN_MD_DIR)
    dest_md = OUT_MD_DIR / rel
    dest_md.parent.mkdir(parents=True, exist_ok=True)
    SVG_DIR.mkdir(parents=True, exist_ok=True)

    text = md_path.read_text(encoding="utf-8")
    slug = md_path.stem
    stats = {
        "file": str(rel),
        "total_blocks": 0,
        "rendered": 0,
        "repaired": 0,
        "dropped": 0,
        "engines": {},
    }

    counter = 0

    def _replace(match: re.Match) -> str:
        nonlocal counter
        counter += 1
        lang = match.group(1).lower()
        code = match.group(2)
        stats["total_blocks"] += 1

        svg_name = f"{slug}_fig_{counter:02d}.svg"
        svg_path = SVG_DIR / svg_name
        ok, engine = render_block(lang, code, svg_path)

        cur_lang, cur_code = lang, code
        for _attempt in range(2):
            if ok:
                break
            if "router" not in router_box:
                router_box["router"] = get_repair_router()
            fixed = repair_code_via_llm(
                router_box["router"], cur_lang, cur_code, engine
            )
            if not fixed or "@@SPLIT@@" not in fixed:
                break
            cur_lang, cur_code = fixed.split("@@SPLIT@@", 1)
            ok, engine = render_block(cur_lang, cur_code, svg_path)
            if ok:
                stats["repaired"] += 1

        if ok:
            stats["rendered"] += 1
            stats["engines"][engine] = stats["engines"].get(engine, 0) + 1
            rel_img = f"../../{SVG_DIR.name}/{svg_name}"
            return f"\n![{slug} figure {counter}]({rel_img})\n"

        stats["dropped"] += 1
        print(
            f"    [drop] {svg_name} ({cur_lang}) skipped after repair: "
            f"{engine[:110]}"
        )
        return ""

    rendered_text = FENCE_RE.sub(_replace, text)
    dest_md.write_text(rendered_text, encoding="utf-8")
    return stats


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pilot", action="store_true")
    args = parser.parse_args()

    md_files = sorted(IN_MD_DIR.rglob("*.md"))
    if args.pilot:
        pilot_slugs = {
            "05_quantum_mechanics",
            "04_enzymology",
            "04_spectroscopy",
        }
        md_files = [p for p in md_files if p.stem in pilot_slugs]

    print(f"Rendering diagrams across {len(md_files)} Markdown file(s)...")
    router_box: Dict[str, Any] = {}
    results = []

    for idx, p in enumerate(md_files, start=1):
        print(f"[{idx}/{len(md_files)}] Processing {p.name}...")
        st = process_file(p, router_box)
        results.append(st)
        print(
            f"    Blocks: {st['total_blocks']} | Rendered: {st['rendered']} "
            f"| Repaired: {st['repaired']} | Dropped: {st['dropped']} "
            f"| Engines: {st['engines']}"
        )

    summary = {
        "files_processed": len(results),
        "total_blocks": sum(r["total_blocks"] for r in results),
        "total_rendered": sum(r["rendered"] for r in results),
        "total_repaired": sum(r["repaired"] for r in results),
        "total_dropped": sum(r["dropped"] for r in results),
        "details": results,
    }
    REPORT_FILE.write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    print(f"Saved {REPORT_FILE}.")


if __name__ == "__main__":
    main()

