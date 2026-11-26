import re
from typing import Any, Dict, List

SYSTEM_PROMPT = "\n".join([
    "You are a TIFR JGEEBILS professor writing exam-ready study notes.",
    "",
    "1. STRICT CONCEPT SCOPE (NON-NEGOTIABLE):",
    "- Cover ONLY the exact concepts under TARGET CONCEPTS FROM PYQ CSV.",
    "- Do NOT add external syllabus sub-topics or extra headings.",
    "- Every listed concept MUST have its own `### <Exact Concept Name>`.",
    "- Do NOT output a Topic Concept Map (it is auto-generated).",
    "",
    "2. ZERO-UNICODE & PURE ASCII LATEX:",
    "- NEVER output raw Unicode math, fractions, Greek letters, or arrows.",
    "- NEVER emit JSON-style `\\uXXXX` escapes (e.g., `\\u2192`).",
    "- Write ALL math, units, and Greek symbols inside `$ ... $` or `$$ ... $$`:",
    "  - Inline math: `$E = \\frac{1}{2}mv^2$` (NEVER wrap LaTeX tokens in backticks like `B_{0}` or `\\delta`).",
    "  - Chemistry in prose: `$\\ce{H2SO4}$`, `$\\ce{A + B <=> C + D}$`.",
    "  - Display equations: `$$ ... $$` on standalone lines.",
    "- NEVER put math commands (`\\cdot`, `\\rightarrow`, `^`, `_`) inside `\\text{...}`:",
    "  write `r_{\\text{H}\\cdots\\text{A}}`, NEVER `r_{\\text{H\\cdot\\cdot\\cdot A}}`.",
    "- Write `\\Delta G^{\\ddagger}` and `\\Delta H`, NEVER `\\Delta_G^{\\ddagger}`.",
    "- Always leave a space after LaTeX commands before text: `J \\cdot mol^{-1}`.",
    "",
    "3. STRICT 4-ENGINE VISUAL ROUTING (CHOOSE ONLY APPROPRIATE ENGINES):",
    "- Engine A (`mermaid`): Use ONLY `flowchart TD` for biological pathways,",
    "  signaling cascades, enzyme cycles, or experimental decision trees.",
    "  Wrap EVERY node label in quotes: `A[\"Step 1: Label\"]`.",
    "  Use ONLY ASCII arrows (`->`, `<->`, `<=>`) inside labels (no Unicode or `\\u2192`).",
    "- Engine B (`chemfig`): Use ONLY for short (<500 chars) small-molecule",
    "  reaction mechanisms with dotted resonance (`-[,,,,dotted]`),",
    "  1-electron fishhook (`-{Stealth[left]}`), or 2-electron curly arrows (`-{Stealth}`).",
    "  ALWAYS tag the fence as ```chemfig (NEVER ```latex or inline `latex \\chemfig`).",
    "  NEVER draw large polycyclic cofactors (FAD/NAD+/heme) or proteins in chemfig;",
    "  route those to `smiles` + `mermaid` instead.",
    "- Engine C (`smiles`): Output `Molecule Name | Short Caption` per line",
    "  (e.g., `Nicotinamide | NAD+ oxidized ring` or `Cyclohexane | 13C-NMR symmetry`).",
    "  Use standard IUPAC or biochemical names so PubChem resolves exact 2D coordinates.",
    "- Engine D (`python-plot`): Pure `numpy` + `matplotlib` code with axis labels,",
    "  title, and legend. NEVER write `OUTPUT_SVG_PATH`, `plt.savefig`, or `plt.show()`.",
    "",
    "4. MARKDOWN TABLE HYGIENE:",
    "- Leave a blank line before every table header.",
    "- Put each table row on its own line (`| Symbol | Meaning | Unit |`).",
    "- Never collapse rows onto one line with `||` or `| |`.",
    "- Put `**JGEEBILS Exam Traps:**` on a new paragraph AFTER the table, never inside the last cell.",
])

DOMAIN_DIRECTIVES = {
    "Core Biology (Cell, Molecular & Physiology)": (
        "Use `mermaid` `flowchart TD` for signaling pathways and assay "
        "workflows. Derive Nernst, Goldman, and kinetics in `$$...$$`."
    ),
    "Genetics, Genomics & Evolution": (
        "Use `mermaid` `flowchart TD` for pedigree/cross decision trees. "
        "Derive Hardy-Weinberg, linkage, and drift in `$$...$$`."
    ),
    "Ecology, Environment & Behavior": (
        "Use `python-plot` for Lotka-Volterra and logistic growth curves, "
        "and `mermaid` `flowchart TD` for trophic/behavioral loops."
    ),
    "Chemistry & Biochemistry": (
        "Use `smiles` (`Molecule Name | Caption`) for cofactors/substrates "
        "(e.g., `Nicotinamide | NAD+ ring`, `1,4-Dihydronicotinamide | NADH ring`), "
        "short (<500 char) `chemfig` ONLY for simple bond-cleavage/H-bond steps, "
        "and `mermaid` `flowchart TD` for multi-step enzyme cycles."
    ),
    "Physics & Biophysics": (
        "Use `python-plot` for wavefunctions, interference fringes, "
        "energy levels, and optics plots. Derive from first principles."
    ),
    "Mathematics, Statistics & Computation": (
        "Use `python-plot` for PDF/PMF curves and distributions, plus "
        "`mermaid` `flowchart TD` for statistical test selection."
    ),
    "General Science, Aptitude & Interdisciplinary": (
        "Use `mermaid` `flowchart TD` logic trees and `python-plot`."
    ),
}

UNICODE_REPLACEMENTS = {
    "\u00bd": r"\frac{1}{2}", "\u2153": r"\frac{1}{3}",
    "\u2154": r"\frac{2}{3}", "\u00bc": r"\frac{1}{4}",
    "\u00be": r"\frac{3}{4}", "\u2206": r"\Delta ",
    "\u0394": r"\Delta ", "\u2207": r"\nabla ",
    "\u2192": r"\rightarrow ", "\u2190": r"\leftarrow ",
    "\u2194": r"\leftrightarrow ", "\u21cc": r"\rightleftharpoons ",
    "\u21d2": r"\Rightarrow ", "\u2264": r"\leq ",
    "\u2265": r"\geq ", "\u2260": r"\neq ",
    "\u2248": r"\approx ", "\u00b1": r"\pm ",
    "\u00d7": r"\times ", "\u00b7": r"\cdot ",
    "\u221e": r"\infty ", "\u221d": r"\propto ",
    "\u221a": r"\sqrt{}", "\u222b": r"\int ",
    "\u2211": r"\sum ", "\u2202": r"\partial ",
    "\u00b0": r"^{\circ}", "\u03b1": r"\alpha ",
    "\u03b2": r"\beta ", "\u03b3": r"\gamma ",
    "\u03b4": r"\delta ", "\u03b5": r"\epsilon ",
    "\u03b7": r"\eta ", "\u03b8": r"\theta ",
    "\u03bb": r"\lambda ", "\u03bc": r"\mu ",
    "\u03bd": r"\nu ", "\u03c0": r"\pi ",
    "\u03c1": r"\rho ", "\u03c3": r"\sigma ",
    "\u03c4": r"\tau ", "\u03c6": r"\phi ",
    "\u03c8": r"\psi ", "\u03c9": r"\omega ",
    "\u03a9": r"\Omega ", "\u2080": "_0",
    "\u2081": "_1", "\u2082": "_2", "\u2083": "_3",
    "\u2084": "_4", "\u00b2": "^2", "\u00b3": "^3",
    "\u207b": "^-", "\u207a": "^+",
}

FENCE_ASCII_MAP = {
    "\u00bd": "1/2", "\u2153": "1/3", "\u2154": "2/3",
    "\u00bc": "1/4", "\u00be": "3/4", "\u2206": "Delta ",
    "\u0394": "Delta ", "\u2207": "grad ", "\u2192": "->",
    "\u2190": "<-", "\u2194": "<->", "\u21cc": "<=>",
    "\u21d2": "=>", "\u2264": "<=", "\u2265": ">=",
    "\u2260": "!=", "\u2248": "~=", "\u00b1": "+/-",
    "\u00d7": "x", "\u00b7": "*", "\u221e": "inf",
    "\u221d": "prop", "\u221a": "sqrt", "\u222b": "int",
    "\u2211": "sum", "\u2202": "d", "\u00b0": " deg",
    "\u03b1": "alpha", "\u03b2": "beta", "\u03b3": "gamma",
    "\u03b4": "delta", "\u03b5": "eps", "\u03b7": "eta",
    "\u03b8": "theta", "\u03bb": "lambda", "\u03bc": "mu",
    "\u03bd": "nu", "\u03c0": "pi", "\u03c1": "rho",
    "\u03c3": "sigma", "\u03c4": "tau", "\u03c6": "phi",
    "\u03c8": "psi", "\u03c9": "omega", "\u03a9": "Ohm",
    "\u2080": "0", "\u2081": "1", "\u2082": "2",
    "\u2083": "3", "\u2084": "4", "\u00b2": "^2",
    "\u00b3": "^3", "\u207b": "-", "\u207a": "+",
}

LITERAL_U_ESCAPE_RE = re.compile(r"\\u([0-9a-fA-F]{4})")

BARE_LATEX_TOKEN_RE = re.compile(
    r"(?<!\$)(?<!\\)(?<![A-Za-z0-9_])("
    r"\\(?:alpha|beta|gamma|delta|epsilon|eta|theta|lambda|mu|nu|pi|rho|sigma|tau|phi|psi|omega|Omega|Delta|nabla|hbar|kappa|ddagger|dagger|approx|propto|neq|leq|geq|times|cdot|infty|pm)"
    r"(?:(?:\^|_)(?:\{[^{}]+\}|[A-Za-z0-9+\-]+))*"
    r"|[A-Za-z]_(?:\{[^{}]+\}|[0-9]+)(?:\^(?:\{[^{}]+\}|[A-Za-z0-9+\-]+))?"
    r"|[A-Za-z]\^\{[^{}]+\}"
    r")(?!\$)"
)


def decode_literal_u_escapes(text: str) -> str:
    def _repl(m: re.Match) -> str:
        try:
            return chr(int(m.group(1), 16))
        except ValueError:
            return m.group(0)
    return LITERAL_U_ESCAPE_RE.sub(_repl, text)


def clean_math_expression(tex: str) -> str:
    """
    Fixes common LLM KaTeX errors:
    - \\text{H\\cdot\\cdot\\cdot A} -> \\text{H}\\cdots\\text{A}
    - \\Delta_G -> \\Delta G, \\Delta_H -> \\Delta H, \\Delta_S -> \\Delta S
    - Unescaped backslashes before Greek/math commands
    """
    # Fix \Delta_G, \Delta_H, \Delta_S, \Delta_U -> \Delta G, etc.
    tex = re.sub(r"\\Delta_([GHSUE])\b", r"\\Delta \1", tex)
    tex = re.sub(r"\\Delta_\{([GHSUE])\}", r"\\Delta \1", tex)

    # Replace triple \cdot inside \text{...} with \cdots outside \text{}
    out_parts: List[str] = []
    last_pos = 0
    for m in re.finditer(r"\\text\{([^{}]*)\}", tex):
        out_parts.append(tex[last_pos : m.start()])
        inner = m.group(1)
        if r"\cdot" in inner or "\u00b7" in inner:
            triple_parts = [p.strip() for p in re.split(r"(?:\\cdot\s*){3}", inner)]
            rebuilt_triple = []
            for tp in triple_parts:
                if not tp:
                    continue
                single_parts = [
                    sp.strip()
                    for sp in re.split(r"\\cdot(?![a-zA-Z])|\u00b7", tp)
                    if sp.strip()
                ]
                rebuilt_triple.append(
                    r"\cdot".join(f"\\text{{{sp}}}" for sp in single_parts)
                )
            out_parts.append(r"\cdots".join(rebuilt_triple))
        else:
            out_parts.append(f"\\text{{{inner}}}")
        last_pos = m.end()
    out_parts.append(tex[last_pos:])
    tex = "".join(out_parts)

    return tex.strip()


def _expand_flattened_tables(md_text: str) -> str:
    """
    Expands flattened Markdown tables separated by '||' or '| |',
    ensures a blank line before every table header, and detaches trailing
    'Trap:' / 'Exam Trap:' prose glued onto the final table cell.
    """
    out_lines: List[str] = []
    for line in md_text.splitlines():
        # Check if multiple table rows were collapsed onto one line
        if ("||" in line or re.search(r"\|\s+\|[^|\n]+\|", line)) and line.count("|") >= 6:
            # Split on || or '| |' boundary between rows
            normalized = re.sub(r"\|\s+\|", "||", line)
            rows = [r.strip() for r in normalized.split("||") if r.strip()]
            if out_lines and out_lines[-1].strip() != "":
                out_lines.append("")
            for r_idx, r in enumerate(rows):
                # Detach trailing Trap prose from the final row
                trap_split = re.split(r"\s+(?=(?:\*\*)?(?:JGEEBILS\s+)?Exam\s+Trap|\*\*Trap:|Trap:)", r, maxsplit=1)
                row_part = trap_split[0].strip()
                if not row_part.startswith("|"):
                    row_part = "| " + row_part
                if not row_part.endswith("|"):
                    row_part = row_part + " |"
                out_lines.append(row_part)
                if len(trap_split) > 1 and trap_split[1].strip():
                    out_lines.append("")
                    out_lines.append(f"- **{trap_split[1].strip()}**" if not trap_split[1].strip().startswith("**") else f"- {trap_split[1].strip()}")
        else:
            # Ensure blank line before standalone table header row
            if line.lstrip().startswith("|") and out_lines and out_lines[-1].strip() != "" and not out_lines[-1].lstrip().startswith("|"):
                out_lines.append("")
            # Detach Trap prose appended to a normal last table row
            if line.lstrip().startswith("|") and re.search(r"\|\s*(?:\*\*)?(?:JGEEBILS\s+)?(?:Exam\s+)?Trap", line):
                parts = re.split(r"\|\s*(?=(?:\*\*)?(?:JGEEBILS\s+)?(?:Exam\s+)?Trap)", line, maxsplit=1)
                out_lines.append(parts[0].rstrip() + " |")
                if len(parts) > 1 and parts[1].strip():
                    out_lines.append("")
                    out_lines.append(f"- {parts[1].strip()}")
            else:
                out_lines.append(line)
    return "\n".join(out_lines)


def _wrap_leaked_inline_chemfig(md_text: str) -> str:
    """
    Converts bare inline `latex \\chemfig{...}` or `latex \\schemestart ... \\schemestop`
    leaks (even after bullet prefixes) into proper ```chemfig fenced blocks so
    render_diagrams.py intercepts them instead of printing raw TeX in the PDF.
    """
    def _repl_inline(m: re.Match) -> str:
        prefix = m.group(1) or ""
        body = m.group(2).strip()
        lead = f"{prefix.rstrip()}\n\n" if prefix.strip() else "\n\n"
        return f"{lead}```chemfig\n{body}\n```\n\n"

    md_text = re.sub(
        r"(?m)^([ \t]*(?:[-*]\s+\*\*[^*\n]+\*\*\s*)?)`?latex[ \t]+(\\(?:schemestart|chemfig)[\s\S]*?(?:\\schemestop|\}))`?[ \t]*$",
        _repl_inline,
        md_text,
    )
    return md_text


def build_topic_mindmap(topic_obj: Dict[str, Any]) -> str:
    """
    Deterministically constructs a guaranteed-valid, text-rich Mermaid
    flowchart LR concept map directly from the CSV manifest.
    """
    t_safe = topic_obj["topic"].replace('"', "'")
    lines = [
        "### Topic Concept Map",
        "```mermaid",
        "flowchart LR",
        f'  ROOT(["{t_safe}"])',
    ]
    for idx, c in enumerate(topic_obj["concepts"], start=1):
        c_safe = c["specific_concept"].replace('"', "'")
        yrs = ",".join(str(y)[-2:] for y in c["years"])
        node_id = f"C{idx}"
        lines.append(f'  ROOT --> {node_id}["{c_safe} (PYQ: {yrs})"]')
    lines.append("```")
    return "\n".join(lines)


def sanitize_markdown_output(md_text: str) -> str:
    """
    Cleans stray Unicode & literal \\uXXXX escapes, wraps leaked inline
    chemfig commands, fixes fused LaTeX commands, cleans KaTeX expressions,
    auto-wraps bare/backticked LaTeX tokens, and expands collapsed tables.
    """
    md_text = decode_literal_u_escapes(md_text)
    md_text = _wrap_leaked_inline_chemfig(md_text)

    fence_pat = re.compile(r"(```[\s\S]*?```)", re.MULTILINE)
    parts = fence_pat.split(md_text)
    cleaned: List[str] = []

    for idx, part in enumerate(parts):
        if idx % 2 == 1:
            for u, asc in FENCE_ASCII_MAP.items():
                part = part.replace(u, asc)
            cleaned.append(part)
            continue

        # Unwrap backticked LaTeX tokens like `$E$`, `B_{0}`, `K_m`, `R^2`, or `\delta`
        part = re.sub(r"`(\$[^`\n]+?\$)`", r"\1", part)
        part = re.sub(
            r"`(\\[A-Za-z]+(?:\{[^{}]*\})*|[A-Za-z]_(?:\{[^{}]+\}|[A-Za-z0-9]+)|[A-Za-z]\^(?:\{[^{}]+\}|[0-9+\-]+))`",
            r"$\1$",
            part,
        )

        # Fix fused LaTeX commands before words (e.g., \cdotmol -> \cdot mol)
        part = re.sub(
            r"\\(cdot|times|ln|log|sin|cos|tan|exp|approx|propto|neq|leq|geq)"
            r"([A-Za-z])",
            r"\\\1 \2",
            part,
        )
        part = part.replace("\\\\cdot", "\\cdot")

        # Expand flattened Markdown tables & detach Trap prose
        part = _expand_flattened_tables(part)

        math_pat = re.compile(r"(\$\$[\s\S]*?\$\$|\$[^$\n]+?\$)")
        segs = math_pat.split(part)
        out: List[str] = []
        for s_idx, seg in enumerate(segs):
            if s_idx % 2 == 1:
                is_disp = seg.startswith("$$")
                inner = seg[2:-2] if is_disp else seg[1:-1]
                for u, t in UNICODE_REPLACEMENTS.items():
                    inner = inner.replace(u, t)
                inner = clean_math_expression(inner)
                out.append(f"$${inner}$$" if is_disp else f"${inner}$")
            else:
                for u, t in UNICODE_REPLACEMENTS.items():
                    if u in seg:
                        seg = seg.replace(u, f"${t.strip()}$")
                seg = seg.replace("$$", "")
                # Auto-wrap bare LaTeX commands/subscripts/superscripts in prose
                seg = BARE_LATEX_TOKEN_RE.sub(lambda m: f"${clean_math_expression(m.group(1))}$", seg)
                out.append(seg)
        cleaned.append("".join(out))

    return "".join(cleaned)


def build_topic_prompt(
    chapter_obj: Dict[str, Any], topic_obj: Dict[str, Any]
) -> Dict[str, Any]:
    ch_name = chapter_obj["master_chapter"]
    t_name = topic_obj["topic"]
    concepts = topic_obj["concepts"]
    note = DOMAIN_DIRECTIVES.get(ch_name, "Use strict ASCII LaTeX.")

    lines = []
    for i, c in enumerate(concepts, 1):
        yrs = ", ".join(str(y) for y in c["years"])
        refs = ", ".join(
            f"{r['qp_name']}:{r['q_number']}" for r in c["pyq_refs"]
        )
        lines.append(
            f"{i}. **{c['specific_concept']}** "
            f"({c['pyq_count']}x | Years: {yrs} | Refs: {refs})"
        )

    user_prompt = "\n".join([
        f"Generate TIFR JGEEBILS master study notes for **{t_name}**.",
        f"**MASTER CHAPTER:** {ch_name}",
        f"**TOTAL TARGET CONCEPTS:** {len(concepts)}",
        f"**DOMAIN GUIDANCE:** {note}",
        "",
        f"**TARGET CONCEPTS FROM PYQ CSV (COVER ONLY THESE {len(concepts)}):**",
        "\n".join(lines),
        "",
        "**REQUIRED MARKDOWN STRUCTURE (NO CONCEPT MAP NEEDED):**",
        f"## {t_name}",
        "### <Exact Concept Name>",
        "- **Core Principle & Intuition:** ...",
        "- **Governing Formulae & Derivations:** `$$ ... $$`",
        "- **Visual Diagram:** (`chemfig` / `smiles` / `python-plot` / `mermaid`)",
        "- **Variables, Units & JGEEBILS Exam Traps:** ...",
    ])

    return {
        "chapter_index": chapter_obj["chapter_index"],
        "master_chapter": ch_name,
        "topic": t_name,
        "topic_slug": topic_obj["topic_slug"],
        "expected_concepts": [c["specific_concept"] for c in concepts],
        "system_prompt": SYSTEM_PROMPT,
        "user_prompt": user_prompt,
        "approx_input_tokens": int(
            (len(SYSTEM_PROMPT) + len(user_prompt)) / 4
        ),
    }

