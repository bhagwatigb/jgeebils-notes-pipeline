# JGEEBILS Concept Notes & KaTeX PDF Pipeline

A multi-stage, zero-cost LLM study-notes and textbook PDF compilation pipeline built to synthesize, diagram, validate, and compile Past Year Question (PYQ) taxonomies into publication-grade PDFs.

## Pipeline Architecture (5 Stages)

1. **`build_manifest.py` — Taxonomy & Manifest Builder**
   - Parses `jgeebils_master_17_26.csv` into hierarchical chapters, topics, and specific concepts (`taxonomy_manifest.json`).
2. **`llm_connector.py` & `generate_notes.py` — Quality-Tiered Synthesis**
   - Routes concept chunks (`CHUNK_SIZE = 3`) through `broutegpt` (`Option deep`) with domain validators rejecting repetition loops and oversized `\chemfig` blocks, checkpointing progress in `progress_state.json`.
3. **`render_diagrams.py` — Automated SVG Diagramming**
   - Renders `mermaid`, `python-plot`, `\chemfig` (guarded at 600 chars), and PubChem-first RDKit `smiles` blocks into standalone SVGs (`assets_svg/`) and rewrites Markdown links (`output_rendered_md/`).
4. **`compile_pdf.py` — Strict KaTeX & Headless Ch4. **`compile_pdf.py` — Strict KaTeX & Headless Ch4. **`compile_pdf.py` — Strict KaTeX & Headless Ch4. **`compile_pdf.py` — Strict KaTeX & Headless Ch4. **`compile_pdf.py` — Strict KaTeXen compiles via headless Chrome.
5. **`verify_v2_dp5.py` — Fail-Closed Pre-PDF Audit Gate**
   - Enforces full concept coverage, valid non-empty SVGs, zero `.katex-error` spans, and zero leaked LaTeX/Unicode escapes across Markdown, HTML, and extracted PDF text.

## Usage

```bash
# 1. Build taxonomy manifest from PYQ CSV
python3 build_manifest.py

# 2. Synthesize notes (resumable via progress_state.json)
python3 generate_notes.py --all

# 3. Render Mermaid, Matplotlib, and PubChem-first RDKit SVGs
python3 render_diagrams.py

# 4. Compile PDF (pass --no-llm-repair for offline builds)
python3 compile_pdf.py --no-llm-repair

# 5. Run fail-closed audit gate
python3 verify_v2_dp5.py
