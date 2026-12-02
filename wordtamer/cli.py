"""CLI: serve / preview / eval / profiles.

    wordtamer serve --port 8788 --upstream https://api.deepseek.com/v1
    wordtamer preview --profile concise "объясни, почему небо синее"
    wordtamer eval --profile concise --dataset prompts.txt --model deepseek-chat
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys

from .evaluate import evaluate, load_prompts
from .policies import apply_profile, load_profiles


def _profiles_dir() -> str:
    return os.environ.get("WORDTAMER_PROFILE_DIR",
                          os.path.join(os.path.dirname(__file__), "..", "profiles"))


def cmd_serve(args) -> int:
    os.environ.setdefault("WORDTAMER_UPSTREAM", args.upstream)
    os.environ.setdefault("WORDTAMER_DEFAULT_PROFILE", args.profile)
    import uvicorn
    uvicorn.run("wordtamer.proxy:app", host=args.host, port=args.port, log_level="info")
    return 0


def cmd_preview(args) -> int:
    profiles = load_profiles(_profiles_dir())
    profile = profiles.get(args.profile)
    if not profile:
        print(f"нет профиля «{args.profile}»; доступны: {sorted(profiles)}", file=sys.stderr)
        return 2
    messages = apply_profile([{"role": "user", "content": args.prompt}], profile)
    if args.json:
        print(json.dumps(messages, ensure_ascii=False, indent=2))
    else:
        for m in messages:
            print(f"--- {m['role']} ---\n{m['content']}\n")
    return 0


def cmd_profiles(args) -> int:
    for p in load_profiles(_profiles_dir()).values():
        print(f"{p.name:16} {len(p.system):4} симв. merge={p.merge:8} {p.description}")
    return 0


def cmd_eval(args) -> int:
    profiles = load_profiles(_profiles_dir())
    profile = profiles.get(args.profile)
    if not profile:
        print(f"нет профиля «{args.profile}»", file=sys.stderr)
        return 2
    api_key = os.environ.get("WORDTAMER_API_KEY") or os.environ.get("DEEPSEEK_API_KEY") or ""
    if not api_key:
        print("нужен WORDTAMER_API_KEY (или DEEPSEEK_API_KEY) в окружении", file=sys.stderr)
        return 2
    prompts = load_prompts(args.dataset)
    result = asyncio.run(evaluate(prompts, profile, args.upstream, api_key,
                                  args.model, baseline=None))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="wordtamer", description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("serve", help="запустить прокси")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8788)
    p.add_argument("--upstream", default=os.environ.get("WORDTAMER_UPSTREAM",
                                                        "https://api.openai.com/v1"))
    p.add_argument("--profile", default=os.environ.get("WORDTAMER_DEFAULT_PROFILE", "default"))
    p.set_defaults(func=cmd_serve)

    p = sub.add_parser("preview", help="показать запрос после применения профиля")
    p.add_argument("prompt")
    p.add_argument("--profile", default="default")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_preview)

    p = sub.add_parser("profiles", help="список профилей")
    p.set_defaults(func=cmd_profiles)

    p = sub.add_parser("eval", help="сравнить ответы с профилем и без")
    p.add_argument("--profile", default="default")
    p.add_argument("--dataset", required=True)
    p.add_argument("--model", default="deepseek-chat")
    p.add_argument("--upstream", default=os.environ.get("WORDTAMER_UPSTREAM",
                                                        "https://api.deepseek.com/v1"))
    p.set_defaults(func=cmd_eval)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
