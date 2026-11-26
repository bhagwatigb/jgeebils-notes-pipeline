import json
import re
from pathlib import Path
from generate_notes import normalize_concept_key
from prompt_templates import UNICODE_REPLACEMENTS

manifest = json.loads(Path("taxonomy_manifest.json").read_text(encoding="utf-8"))
targets = {"Quantum Mechanics", "Spectroscopy", "Enzymology"}

topic_lookup = {}
for ch in manifest["chapters"]:
    for t in ch["topics"]:
        if t["topic"] in targets:
            topic_lookup[t["topic_slug"]] = t

md_files = sorted(Path("output_md").rglob("*.md"))
assert len(md_files) == 3, f"Expected 3 pilot files, found {len(md_files)}"

for p in md_files:
    t_obj = topic_lookup[p.stem]
    txt = p.read_text(encoding="utf-8")
    assert txt.count("```") % 2 == 0, f"Unclosed code fence in {p}"
    assert "flowchart LR" in txt, f"Missing deterministic mindmap in {p}"
    for u in UNICODE_REPLACEMENTS:
        assert u not in txt, f"Stray Unicode {repr(u)} in {p}"

    headings = re.findall(r"(?m)^###\s+(.+)$", txt)
    concept_heads = [h for h in headings if "topic concept map" not in h.lower()]
    norm_heads = [normalize_concept_key(h) for h in concept_heads]
    assert len(norm_heads) == len(set(norm_heads)), (
        f"Duplicate headings in {p}: {concept_heads}"
    )

    expected = [c["specific_concept"] for c in t_obj["concepts"]]
    for exp in expected:
        ek = normalize_concept_key(exp)
        assert any(ek in nh or nh in ek for nh in norm_heads), (
            f"Missing concept '{exp}' in {p}"
        )
    print(
        f"  OK: {p.name} | Unique Sections: {len(concept_heads)}/{len(expected)}"
    )

print("v2-DP 3 VERIFICATION PASSED")

