"""CLI: push a trained SFT run (LoRA adapter + checkpoints) to a private Hugging Face model repo.

Uploads the ``best/`` and ``last/`` subfolders of a training run — each holding the PEFT
adapter (``adapter_config.json`` + ``adapter_model.safetensors``), tokenizer, and ``meta.json``
written by :func:`slm_coach.training.model.save_checkpoint`. The base model id is read from the
adapter config, so nothing is hardcoded; a minimal model card is generated so consumers know to
load with ``subfolder="best"``.

    # dry run: resolve + print the upload plan, no network
    uv run python scripts/push_to_hub.py --dry-run

    # real push (private model repo, token from env HF_TOKEN)
    uv run python scripts/push_to_hub.py --repo-id Dinhthixuanbinh/sft-qwen-sml
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from rich.console import Console

from slm_coach.utils.logging import configure_logging, get_logger
from slm_coach.utils.runtime import bootstrap

console = Console()
logger = get_logger(__name__)


def _resolve_token(token: str | None) -> str | None:
    """Return the HF token: explicit ``--token`` wins, else env ``HF_TOKEN`` (loaded from .env)."""
    return token or os.environ.get("HF_TOKEN")


def _read_base_model(adapter_config: Path) -> str | None:
    """Read ``base_model_name_or_path`` from an adapter's ``adapter_config.json`` (best effort)."""
    try:
        cfg = json.loads(adapter_config.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return cfg.get("base_model_name_or_path")


def _model_card(repo_id: str, base_model: str | None, subfolders: list[str]) -> str:
    """Build a minimal model card documenting the base model and how to load each subfolder."""
    base = base_model or "the original base model"
    primary = "best" if "best" in subfolders else subfolders[0]
    yaml_base = f"base_model: {base_model}\n" if base_model else ""
    folders = ", ".join(f"`{s}/`" for s in subfolders)
    return (
        "---\n"
        "library_name: peft\n"
        "tags:\n"
        "  - lora\n"
        "  - sft\n"
        f"{yaml_base}"
        "---\n\n"
        f"# {repo_id}\n\n"
        f"LoRA (PEFT) adapters from an SFT run, fine-tuned on top of `{base}`.\n\n"
        f"This repo contains {len(subfolders)} checkpoint folder(s): {folders} — "
        "`best/` is the checkpoint selected by lowest `eval_loss`; `last/` is the final step.\n\n"
        "## Load\n\n"
        "```python\n"
        "from peft import PeftModel\n"
        "from transformers import AutoModelForCausalLM, AutoTokenizer\n\n"
        f'base = AutoModelForCausalLM.from_pretrained("{base}")\n'
        f'model = PeftModel.from_pretrained(base, "{repo_id}", subfolder="{primary}")\n'
        f'tokenizer = AutoTokenizer.from_pretrained("{repo_id}", subfolder="{primary}")\n'
        "```\n"
    )


def build_parser() -> argparse.ArgumentParser:
    """Build the argparse parser for the push-to-hub CLI."""
    parser = argparse.ArgumentParser(
        description="Push a trained run (adapter + checkpoints) to HF."
    )
    parser.add_argument(
        "--repo-id",
        default="Dinhthixuanbinh/sft-qwen-sml",
        help="Target HF model repo (namespace/name).",
    )
    parser.add_argument(
        "--checkpoint",
        type=Path,
        default=Path("checkpoints/sft_qwen"),
        help="Training run dir holding best/ + last/.",
    )
    parser.add_argument(
        "--include",
        default="best,last",
        help="Comma list of subfolders to upload (e.g. best,last).",
    )
    parser.add_argument(
        "--token",
        default=None,
        help="HF token; defaults to env HF_TOKEN (loaded from .env).",
    )
    private = parser.add_mutually_exclusive_group()
    private.add_argument(
        "--private",
        dest="private",
        action="store_true",
        default=True,
        help="Create the repo as private (default).",
    )
    private.add_argument(
        "--public",
        dest="private",
        action="store_false",
        help="Create the repo as public.",
    )
    parser.add_argument(
        "--no-readme", action="store_true", help="Skip generating the model card."
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="Resolve + print the plan; no upload."
    )
    parser.add_argument(
        "--json-logs", action="store_true", help="Emit JSON-structured logs."
    )
    return parser


def main(argv: list[str] | None = None) -> None:
    """Create the (private) model repo and upload each selected checkpoint subfolder."""
    parser = build_parser()
    args = parser.parse_args(argv)
    repo_id = args.repo_id
    checkpoint = args.checkpoint
    private = args.private
    no_readme = args.no_readme
    dry_run = args.dry_run

    bootstrap()  # loads .env so HF_TOKEN reaches the process
    configure_logging(json_logs=args.json_logs)

    subfolders = [s.strip() for s in args.include.split(",") if s.strip()]
    if not subfolders:
        parser.error("--include resolved to no subfolders")
    if not checkpoint.exists():
        parser.error(f"checkpoint dir not found: {checkpoint}")

    # Validate each subfolder holds an adapter before touching the network.
    resolved: list[Path] = []
    for name in subfolders:
        sub = checkpoint / name
        if not sub.is_dir():
            parser.error(f"subfolder not found: {sub}")
        if not (sub / "adapter_config.json").is_file():
            parser.error(f"no adapter_config.json in {sub} (is this a LoRA checkpoint?)")
        resolved.append(sub)

    base_model = _read_base_model(resolved[0] / "adapter_config.json")
    logger.info(
        "Push plan",
        extra={
            "repo_id": repo_id,
            "private": private,
            "base_model": base_model,
            "subfolders": subfolders,
            "readme": not no_readme,
        },
    )

    if dry_run:
        console.print(f"[green]Dry run OK[/green] — would push to [bold]{repo_id}[/bold] "
                      f"(private={private}, repo_type=model)")
        for sub, name in zip(resolved, subfolders):
            console.print(f"  • {sub}  ->  {name}/")
        if not no_readme:
            console.print("  • generated README.md  ->  README.md")
        return

    hf_token = _resolve_token(args.token)
    if not hf_token:
        console.print("[yellow]No --token and no HF_TOKEN in env; relying on cached "
                      "`huggingface-cli login` (fails if absent).[/yellow]")

    from huggingface_hub import HfApi

    api = HfApi(token=hf_token)
    api.create_repo(repo_id=repo_id, repo_type="model", private=private, exist_ok=True)
    logger.info("Repo ready", extra={"repo_id": repo_id, "private": private})

    if not no_readme:
        card = _model_card(repo_id, base_model, subfolders)
        api.upload_file(
            path_or_fileobj=card.encode("utf-8"),
            path_in_repo="README.md",
            repo_id=repo_id,
            repo_type="model",
            commit_message="Add model card",
        )
        logger.info("Uploaded README.md", extra={"repo_id": repo_id})

    for sub, name in zip(resolved, subfolders):
        api.upload_folder(
            folder_path=str(sub),
            path_in_repo=name,
            repo_id=repo_id,
            repo_type="model",
            commit_message=f"Upload {name} checkpoint",
        )
        logger.info("Uploaded subfolder", extra={"path": str(sub), "path_in_repo": name})

    console.print(f"[green]Pushed[/green] {', '.join(subfolders)} -> "
                  f"https://huggingface.co/{repo_id} (private={private})")


if __name__ == "__main__":
    main()
