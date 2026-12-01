"""Rewrite staged template fields listed in commit-replacements.yaml."""

import sys
from pathlib import Path

from attack_range.commit_templates import CommitTemplateError, stage_replacements


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    try:
        changed = stage_replacements(root)
    except CommitTemplateError as error:
        print(error, file=sys.stderr)
        return 1
    for path in changed:
        print(f"replaced template fields in {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
