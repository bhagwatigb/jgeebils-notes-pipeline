import json
from pathlib import Path
import pymupdf

rep = json.loads(Path("pdf_build_report.json").read_text(encoding="utf-8"))
pdf_path = Path(rep["pdf_file"])
assert pdf_path.exists() and pdf_path.stat().st_size > 10000

doc = pymupdf.open(str(pdf_path))
assert len(doc) == rep["pages"] and len(doc) >= 5

full_txt = "\n".join(page.get_text("text") for page in doc)
assert "@@MATH_TOKEN_" not in full_txt, "Unresolved math placeholder!"
assert "$$" not in full_txt, "Raw $$ LaTeX delimiter leaked into PDF!"
assert "\\frac" not in full_txt, "Raw \\frac command leaked into PDF!"
doc.close()

print("DP 5 VERIFICATION PASSED")
print(
    f"PDF: {pdf_path} ({pdf_path.stat().st_size // 1024} KB) | "
    f"Pages: {rep['pages']} | Engine: {rep['engine']} | "
    f"SVGs: {rep['svgs_embedded']} | Eqns: {rep['math_equations_rendered']}"
)

