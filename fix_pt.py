from pathlib import Path

p = Path("prompt_templates.py")
src = p.read_text(encoding="utf-8")

old = """    def _fix_text_block(m: re.Match) -> str:
        inner = m.group(1)
        if r"\\cdot" in inner or "\\u00b7" in inner:
            inner = inner.replace(r"\\cdot\\cdot\\cdot", r"}\\cdots\\text{")
            inner = inner.replace(r"\\cdot", r"}\\cdot\\text{")
            inner = inner.replace("\\u00b7", r"}\\cdot\\text{")
        return f"\\\\text{{{inner}}}" """.rstrip()

new = """    def _fix_text_block(m: re.Match) -> str:
        inner = m.group(1)
        if r"\\cdot" in inner or "\\u00b7" in inner:
            inner = inner.replace(r"\\cdot\\cdot\\cdot", "}\\\\cdots\\\\text{")
            inner = inner.replace(r"\\cdot", "}\\\\cdot\\\\text{")
            inner = inner.replace("\\u00b7", "}\\\\cdot\\\\text{")
        return f"\\\\text{{{inner}}}" """.rstrip()

assert old in src, "Anchor not found in prompt_templates.py"
p.write_text(src.replace(old, new, 1), encoding="utf-8")
print("Patched _fix_text_block cleanly.")

