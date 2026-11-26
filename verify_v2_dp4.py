import json
import re
from pathlib import Path

rep = json.loads(Path("render_report.json").read_text(encoding="utf-8"))
assert rep["files_processed"] == 3
assert rep["total_rendered"] >= 6, f"Too few SVGs rendered: {rep}"

img_re = re.compile(r"!\[[^\]]*\]\(([^)]+\.svg)\)")
verified_svgs = 0

for md in sorted(Path("output_rendered_md").rglob("*.md")):
    txt = md.read_text(encoding="utf-8")
    for bad_fence in ("```mermaid", "```chemfig", "```smiles", "```python-plot"):
        assert bad_fence not in txt, f"Unrendered {bad_fence} in {md}"

    for rel_src in img_re.findall(txt):
        svg_p = (md.parent / rel_src).resolve()
        assert svg_p.exists(), f"Missing SVG: {svg_p}"
        raw = svg_p.read_text(encoding="utf-8", errors="ignore")
        assert "<svg" in raw.lower()
        assert "import numpy" not in raw, f"Code leaked into {svg_p}"
        assert "SMILES: SMILES" not in raw, f"Dummy card in {svg_p}"
        verified_svgs += 1

print("v2-DP 4 VERIFICATION PASSED")
print(
    f"SVGs Rendered: {rep['total_rendered']} | "
    f"Repaired: {rep['total_repaired']} | "
    f"Dropped: {rep['total_dropped']} | Verified: {verified_svgs}"
)

