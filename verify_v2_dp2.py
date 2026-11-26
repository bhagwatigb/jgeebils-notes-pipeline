import json
from prompt_templates import (
    build_topic_mindmap,
    build_topic_prompt,
    sanitize_markdown_output,
)

with open("taxonomy_manifest.json", "r", encoding="utf-8") as f:
    manifest = json.load(f)

sample_ch = manifest["chapters"][3]
sample_t = sample_ch["topics"][0]
mmap = build_topic_mindmap(sample_t)
assert "flowchart LR" in mmap
for c in sample_t["concepts"]:
    assert c["specific_concept"] in mmap

dirty = (
    "Unit is $J\\cdotmol^{-1}$ and KE = \u00bdmv\u00b2.\n"
    "| Sym | Unit || x | m || t | s |"
)
clean = sanitize_markdown_output(dirty)
assert "\\cdot mol" in clean, f"Fused cdot not fixed: {clean}"
assert "\u00bd" not in clean and "\u00b2" not in clean
assert "||" not in clean and clean.count("\n|") >= 2

payload = build_topic_prompt(sample_ch, sample_t)
assert "OUTPUT_SVG_PATH" in payload["system_prompt"]

print("v2-DP 2 VERIFICATION PASSED")
print("Sample Mindmap lines:", len(mmap.splitlines()))
print("Cleaned sample:\n" + clean)

