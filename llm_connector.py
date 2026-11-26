import re
import sys
from pathlib import Path
from typing import Optional

BROUTE_DIR = Path.home() / "broutegpt"
if str(BROUTE_DIR) not in sys.path:
    sys.path.insert(0, str(BROUTE_DIR))

from broutegpt import FreeLLMRouter  # type: ignore

MAX_CHEMFIG_CHARS = 600
CHEMFIG_BLOCK_RE = re.compile(
    r"```(?:chemfig|latex|tex)[ \t]*\r?\n([\s\S]*?)```", re.IGNORECASE
)


def init_jgeebils_router(
    option: str = "deep",
    force_refresh: bool = False,
    timeout: int = 120,
) -> FreeLLMRouter:
    local_env = Path(".env")
    broutegpt_env = BROUTE_DIR / ".env"
    env_path = str(local_env if local_env.exists() else broutegpt_env)
    cache_path = str(BROUTE_DIR / ".free_models_cache.json")

    router = FreeLLMRouter(
        env_path=env_path,
        cache_path=cache_path,
        force_refresh=force_refresh,
        timeout=timeout,
    )
    total_models = sum(len(v) for v in router.models_by_option.values())
    if total_models == 0:
        raise RuntimeError(
            f"0 free models found. Add a key in {env_path} or start Ollama."
        )

    # Default to quality-tiered 'deep' routing rather than speed-first Option 8
    target_opt = "deep" if str(option).strip() in ("", "8", "deep") else str(option).strip()
    router.configure_non_interactive(target_opt)
    return router


def validate_jgeebils_chunk(text: str) -> Optional[str]:
    """
    Returns a concise error string if the LLM chunk has severe structural
    defects (triggers automatic fallback in FreeLLMRouter.query), else None.
    """
    if not text or len(text.strip()) < 80:
        return "Response too short"

    # 1. Aggressive 20-char repetition loop detector (>8 repeats), ignoring table dividers & template labels
    scrubbed = re.sub(r"\|[-:\s|]{10,}\|", " ", text)
    scrubbed = re.sub(
        r"(?:\*{0,2})?(?:JGEEBILS\s+)?Exam\s+Traps?(?:\*{0,2})?:?",
        " ",
        scrubbed,
        flags=re.IGNORECASE,
    )
    scrubbed = re.sub(
        r"(?:Core\s+Principle\s*&\s*Intuition|Governing\s+Formulae\s*&\s*Derivations|Visual\s+Diagram|Variables,\s*Units)",
        " ",
        scrubbed,
        flags=re.IGNORECASE,
    )
    sample = scrubbed[:6000]
    for i in range(0, len(sample) - 20, 10):
        sub = sample[i : i + 20]
        if len(sub.strip()) >= 12 and scrubbed.count(sub) > 8:
            return f"Repetition loop detected on substring: {sub!r}"

    # 2. Reject oversized \chemfig / \schemestart blocks (>600 chars)
    for m in CHEMFIG_BLOCK_RE.finditer(text):
        body = m.group(1)
        if ("\\chemfig" in body or "\\schemestart" in body) and len(body) > MAX_CHEMFIG_CHARS:
            return f"Oversized chemfig block ({len(body)} chars > {MAX_CHEMFIG_CHARS})"

    # 3. Ensure at least one concept heading is present
    if "### " not in text:
        return "Missing ### concept headings"

    return None


def query_jgeebils(
    router: FreeLLMRouter,
    user_prompt: str,
    system_prompt: Optional[str] = None,
    temperature: float = 0.2,
    max_tokens: int = 8192,
    validate_chunk: bool = True,
) -> tuple[str, str]:
    validator = validate_jgeebils_chunk if validate_chunk else None
    return router.query(
        user_prompt,
        system_prompt=system_prompt,
        temperature=temperature,
        max_tokens=max_tokens,
        validator=validator,
    )

