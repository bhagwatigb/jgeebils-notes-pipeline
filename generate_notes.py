import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

from llm_connector import (
    FreeLLMRouter,
    init_jgeebils_router,
    query_jgeebils,
)
from prompt_templates import (
    build_topic_mindmap,
    build_topic_prompt,
    sanitize_markdown_output,
)

MANIFEST_PATH = "taxonomy_manifest.json"
OUTPUT_DIR = Path("output_md")
STATE_FILE = Path("progress_state.json")
CHUNK_SIZE = 3


def normalize_concept_key(text: str) -> str:
    s = text.lower().replace("&", " and ")
    s = re.sub(r"[\$\^\{\}\\_]", "", s)
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return " ".join(s.split())


def balance_code_fences(md_text: str) -> str:
    if md_text.count("```") % 2 == 1:
        md_text = md_text.rstrip() + "\n```\n"
    return md_text


def call_router(
    router: FreeLLMRouter, sys_prompt: str, usr_prompt: str
) -> str:
    try:
        text, used = query_jgeebils(
            router,
            usr_prompt,
            system_prompt=sys_prompt,
            temperature=0.2,
            max_tokens=8192,
            validate_chunk=True,
        )
        print(f"    [broutegpt] Generated via {used}")
        return balance_code_fences(text)
    except SystemExit as exc:
        raise RuntimeError(f"broutegpt router halted: {exc}") from exc


def extract_and_dedup_sections(
    raw_blocks: List[str],
) -> Tuple[List[str], Set[str]]:
    """
    Parses all `### <Heading>` sections across chunks, drops any LLM
    concept maps, and deduplicates by normalized concept key.
    """
    sec_re = re.compile(r"(?m)^###\s+(.+)$")
    seen_keys: Set[str] = set()
    kept_sections: List[str] = []

    for block in raw_blocks:
        matches = list(sec_re.finditer(block))
        if not matches:
            continue
        for idx, m in enumerate(matches):
            title = m.group(1).strip()
            start = m.end()
            end = (
                matches[idx + 1].start()
                if idx + 1 < len(matches)
                else len(block)
            )
            body = block[start:end].strip()
            key = normalize_concept_key(title)
            if not key or "topic concept map" in key:
                continue
            if key in seen_keys:
                continue
            seen_keys.add(key)
            kept_sections.append(f"### {title}\n\n{body}")

    return kept_sections, seen_keys


def synthesize_topic(
    router: FreeLLMRouter, ch_obj: Dict[str, Any], t_obj: Dict[str, Any]
) -> str:
    concepts = t_obj["concepts"]
    t_name = t_obj["topic"]
    raw_blocks: List[str] = []

    if len(concepts) <= CHUNK_SIZE:
        payload = build_topic_prompt(ch_obj, t_obj)
        raw_blocks.append(
            call_router(
                router, payload["system_prompt"], payload["user_prompt"]
            )
        )
    else:
        chunks = [
            concepts[i : i + CHUNK_SIZE]
            for i in range(0, len(concepts), CHUNK_SIZE)
        ]
        for idx, chunk in enumerate(chunks, start=1):
            sub_topic = dict(t_obj)
            sub_topic["concepts"] = chunk
            payload = build_topic_prompt(ch_obj, sub_topic)
            usr = payload["user_prompt"]
            if idx > 1:
                usr += (
                    "\nNOTE: Continuing an existing topic. Omit `##` title; "
                    "start directly with `### <Exact Concept Name>`."
                )
            raw_blocks.append(
                call_router(router, payload["system_prompt"], usr)
            )

    sections, seen_keys = extract_and_dedup_sections(raw_blocks)

    # Fuzzy-check for genuinely missing concepts
    missing_objs = []
    for c in concepts:
        ckey = normalize_concept_key(c["specific_concept"])
        if not any(ckey in sk or sk in ckey for sk in seen_keys):
            missing_objs.append(c)

    if missing_objs:
        print(
            f"    [audit] Recovering {len(missing_objs)} missing concept(s)..."
        )
        sub_topic = dict(t_obj)
        sub_topic["concepts"] = missing_objs
        payload = build_topic_prompt(ch_obj, sub_topic)
        repair_usr = (
            payload["user_prompt"]
            + "\nOmit `##` title. Output ONLY the missing "
            "`### <Exact Concept Name>` sections."
        )
        patch = call_router(
            router, payload["system_prompt"], repair_usr
        )
        extra_secs, _ = extract_and_dedup_sections([patch])
        for sec in extra_secs:
            first_line = sec.splitlines()[0].replace("###", "").strip()
            k = normalize_concept_key(first_line)
            if k not in seen_keys:
                seen_keys.add(k)
                sections.append(sec)

    mindmap_md = build_topic_mindmap(t_obj)
    assembled = (
        f"## {t_name}\n\n{mindmap_md}\n\n" + "\n\n".join(sections) + "\n"
    )
    return balance_code_fences(sanitize_markdown_output(assembled))


def load_state() -> Dict[str, Any]:
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    return {"completed_slugs": []}


def save_state(state: Dict[str, Any]) -> None:
    STATE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pilot", action="store_true")
    parser.add_argument("--chapter", type=int, default=None)
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--option", default="deep")
    parser.add_argument("--refresh", action="store_true")
    args = parser.parse_args()

    with open(MANIFEST_PATH, "r", encoding="utf-8") as f:
        manifest = json.load(f)

    router = init_jgeebils_router(args.option, args.refresh)
    state = load_state()
    done = set(state.get("completed_slugs", []))
    pilot_targets = {"Quantum Mechanics", "Spectroscopy", "Enzymology"}

    tasks = []
    for ch in manifest["chapters"]:
        if args.chapter and ch["chapter_index"] != args.chapter:
            continue
        for t in ch["topics"]:
            if args.pilot and t["topic"] not in pilot_targets:
                continue
            if not args.pilot and not args.all and args.chapter is None:
                continue
            tasks.append((ch, t))

    print(f"Queued {len(tasks)} topic(s) via broutegpt Option {args.option}.")
    for idx, (ch, t) in enumerate(tasks, start=1):
        slug = t["topic_slug"]
        out_file = OUTPUT_DIR / ch["chapter_slug"] / f"{slug}.md"
        if slug in done and out_file.exists() and not args.pilot:
            print(f"[{idx}/{len(tasks)}] Skipping cached: {t['topic']}")
            continue

        print(
            f"[{idx}/{len(tasks)}] Generating '{t['topic']}' "
            f"({len(t['concepts'])} concepts)..."
        )
        md_out = synthesize_topic(router, ch, t)
        out_file.parent.mkdir(parents=True, exist_ok=True)
        out_file.write_text(md_out, encoding="utf-8")

        if slug not in done:
            done.add(slug)
            state["completed_slugs"] = sorted(done)
            save_state(state)

    print("Synthesis run finished.")


if __name__ == "__main__":
    main()

