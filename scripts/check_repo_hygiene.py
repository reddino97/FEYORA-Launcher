"""Reject proprietary Discord Social SDK files and likely credentials in Git changes."""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import PurePosixPath


SDK_PATH = re.compile(
    r"(?:discord[-_ ]social[-_ ]sdk|discordsocialsdk|discord_partner_sdk|discordpp\.h)", re.I
)
SENSITIVE_PATH = re.compile(
    r"(?:^|/)(?:\.env(?:\..*)?|secrets?[^/]*|credentials?[^/]*|[^/]*\.(?:pem|key|p12|pfx))$",
    re.I,
)
SECRET_PATTERNS = (
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    re.compile(r"(?i)\b(client[_-]?secret|discord[_-]?token)\s*[:=]\s*['\"]?\S{8,}"),
    re.compile(r"(?i)\bmfa\.[A-Za-z0-9_-]{80,}"),
    re.compile(r"\b[A-Za-z0-9_-]{24}\.[A-Za-z0-9_-]{6}\.[A-Za-z0-9_-]{27,}\b"),
    re.compile(r"(?i)\b(?:api[_-]?key|access[_-]?token|refresh[_-]?token|secret[_-]?key|password)\s*[:=]\s*['\"]?[A-Za-z0-9_./+-]{24,}"),
    re.compile(r"(?i)\b(?:sk_live_|gh[pousr]_|AKIA)[A-Za-z0-9_\-/+=]{16,}"),
)
SELF = "scripts/check_repo_hygiene.py"
ALLOWED_SDK_REFERENCES = {"DISCORD_SOCIAL_SDK.md", "THIRD_PARTY_NOTICES.md"}
ALLOWED_ENV_EXAMPLES = {".env.example"}


def git(*args: str) -> bytes:
    return subprocess.check_output(["git", *args], stderr=subprocess.DEVNULL)


def staged_files() -> list[str]:
    raw = git("diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z")
    return [p.decode("utf-8", "surrogateescape") for p in raw.split(b"\0") if p]


def tracked_files() -> list[str]:
    raw = git("ls-files", "--cached", "--others", "--exclude-standard", "-z")
    return [p.decode("utf-8", "surrogateescape") for p in raw.split(b"\0") if p]


def staged_content(path: str) -> bytes:
    return git("show", f":{path}")


def current_content(path: str) -> bytes:
    from pathlib import Path

    return Path(path).read_bytes()


def inspect(paths: list[str], read_content) -> list[str]:
    failures: list[str] = []
    for path in paths:
        normalized = str(PurePosixPath(path))
        if SDK_PATH.search(normalized) and path not in ALLOWED_SDK_REFERENCES:
            failures.append(f"Percorso che sembra contenere il Discord Social SDK: {path}")
            continue
        if SENSITIVE_PATH.search(normalized) and path not in ALLOWED_ENV_EXAMPLES:
            failures.append(f"Percorso che può contenere credenziali: {path}")
            continue
        if path == SELF or path.lower().endswith((".png", ".jpg", ".jpeg", ".ico", ".woff2", ".mp3", ".ogg")):
            continue
        try:
            content = read_content(path).decode("utf-8", "ignore")
        except (OSError, subprocess.CalledProcessError):
            continue
        for pattern in SECRET_PATTERNS:
            if pattern.search(content):
                failures.append(f"Possibile credenziale in {path} (regola: {pattern.pattern})")
                break
    return failures


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--all", action="store_true", help="scansiona i file tracciati e non ignorati del checkout")
    args = parser.parse_args()
    try:
        paths = tracked_files() if args.all else staged_files()
        failures = inspect(paths, current_content if args.all else staged_content)
    except (subprocess.CalledProcessError, FileNotFoundError) as exc:
        print(f"Controllo Git non riuscito: {exc}", file=sys.stderr)
        return 2
    if failures:
        print("Controllo sicurezza repository fallito:", file=sys.stderr)
        print("\n".join(f"- {item}" for item in failures), file=sys.stderr)
        return 1
    print(f"Controllo sicurezza superato ({len(paths)} file).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
