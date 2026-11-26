import os
import shutil
import subprocess
import tempfile
from pathlib import Path
import pymupdf

# 1. Smoke-test RDKit 2D molecular SVG
from rdkit import Chem
from rdkit.Chem.Draw import rdMolDraw2D

mol = Chem.MolFromSmiles("CC(=O)Oc1ccccc1C(=O)O")
assert mol is not None
drawer = rdMolDraw2D.MolDraw2DSVG(320, 200)
drawer.DrawMolecule(mol)
drawer.FinishDrawing()
rdkit_svg = drawer.GetDrawingText()
assert "<svg" in rdkit_svg and "<path" in rdkit_svg
print("[1/4] RDKit 2D molecule SVG: OK")

# 2. Smoke-test Tectonic + chemfig curly-arrow & dotted resonance SVG
tectonic = shutil.which("tectonic")
assert tectonic, "tectonic not found! Run: brew install tectonic"
tex_src = "\n".join([
    r"\documentclass[border=4pt]{standalone}",
    r"\usepackage{chemfig}",
    r"\usetikzlibrary{arrows.meta}",
    r"\begin{document}",
    r"\chemfig{@{a}O=[,,,,dotted]C(-[6]O^{-})-[2]CH_3}",
    r"\chemmove{\draw[-{Stealth},red,shorten <=2pt,shorten >=2pt]",
    r"  (a) ..controls +(120:6mm) and +(60:6mm).. (a);}",
    r"\end{document}",
])
with tempfile.TemporaryDirectory() as tmp:
    tdir = Path(tmp)
    (tdir / "chem.tex").write_text(tex_src, encoding="utf-8")
    res = subprocess.run(
        [tectonic, "chem.tex"],
        cwd=str(tdir),
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert res.returncode == 0, f"Tectonic failed: {res.stderr[-300:]}"
    doc = pymupdf.open(str(tdir / "chem.pdf"))
    chem_svg = doc[0].get_svg_image(text_as_path=True)
    doc.close()
    assert "<svg" in chem_svg and "<path" in chem_svg
print("[2/4] Tectonic chemfig + curly-arrow SVG: OK")

# 3. Smoke-test Mermaid with visible SVG text labels
mmdc = shutil.which("mmdc") or shutil.which("npx")
assert mmdc, "mmdc/npx not found"
mmd_src = "\n".join([
    "flowchart TD",
    '  A["Substrate E+S"] -->|"k1"| B["ES Complex"]',
])
with tempfile.TemporaryDirectory() as tmp:
    tdir = Path(tmp)
    in_f = tdir / "test.mmd"
    out_f = tdir / "test.svg"
    in_f.write_text(mmd_src, encoding="utf-8")
    cmd = (
        [mmdc]
        if shutil.which("mmdc")
        else [mmdc, "-y", "@mermaid-js/mermaid-cli"]
    ) + ["-i", str(in_f), "-o", str(out_f), "-c", "mermaid_config.json"]
    r_mmd = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    assert r_mmd.returncode == 0 and out_f.exists()
    svg_txt = out_f.read_text(encoding="utf-8")
    assert "Substrate" in svg_txt and "Complex" in svg_txt, (
        "Mermaid SVG missing text labels!"
    )
print("[3/4] Mermaid text-bearing SVG: OK")

# 4. Smoke-test Chromium headless PDF renderer
chrome_app = Path(
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
)
with tempfile.TemporaryDirectory() as tmp:
    tdir = Path(tmp)
    html_f = tdir / "test.html"
    pdf_f = tdir / "test.pdf"
    html_f.write_text(
        f"<html><body><h1>Test</h1>{chem_svg}</body></html>",
        encoding="utf-8",
    )
    if chrome_app.exists():
        subprocess.run(
            [
                str(chrome_app),
                "--headless=new",
                "--disable-gpu",
                f"--print-to-pdf={pdf_f}",
                html_f.resolve().as_uri(),
            ],
            capture_output=True,
            timeout=30,
        )
    else:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            b = p.chromium.launch()
            page = b.new_page()
            page.goto(html_f.resolve().as_uri())
            page.pdf(path=str(pdf_f), format="A4")
            b.close()
    assert pdf_f.exists() and pdf_f.stat().st_size > 1000
print("[4/4] Chromium headless PDF export: OK")
print("v2-DP 1 VERIFICATION PASSED")

