import json
from prompt_templates import build_topic_prompt, enforce_pure_latex

with open("taxonomy_manifest.json", "r", encoding="utf-8") as f:
    manifest = json.load(f)

targets = {"Quantum Mechanics", "Organic Chemistry"}
found = {}
for ch in manifest["chapters"]:
    for t in ch["topics"]:
        if t["topic"] in targets:
            found[t["topic"]] = build_topic_prompt(ch, t)

assert len(found) == 2
for name, payload in found.items():
    for c in payload["expected_concepts"]:
        assert c in payload["user_prompt"], f"Missing: {c}"
    for eng in ("mermaid", "chemfig", "smiles", "python-plot"):
        assert eng in payload["system_prompt"], f"Missing: {eng}"

dirty = (
    "KE is \u00bdmv\u00b2, \u2206G \u2264 0, H\u2082O \u2192 H\u207a, "
    "$E = \u00bdh\\nu$.\n```chemfig\n\\chemfig{*6(=-=-=-)}\n```"
)
cleaned = enforce_pure_latex(dirty)
bad_chars = [
    "\u00bd", "\u00b2", "\u2206", "\u2264",
    "\u2082", "\u2192", "\u207a"
]
for b in bad_chars:
    assert b not in cleaned, f"Stray char: {repr(b)}"
assert "\\chemfig{*6(=-=-=-)}" in cleaned

print("DP 2 VERIFICATION PASSED")
print("Sanitized:", cleaned.splitlines()[0])
for name, p in found.items():
    cnt = len(p["expected_concepts"])
    tok = p["approx_input_tokens"]
    print(f"  Topic: {name} | Concepts: {cnt} | ~Tokens: {tok}")

