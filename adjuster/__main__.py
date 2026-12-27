"""python -m adjuster intake   — read new receipts from Box and file status notes back."""

from __future__ import annotations

import json
import sys

from . import intake, llm


def main(argv: list[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else "intake"
    if cmd == "intake":
        print(json.dumps(intake.run(ask=llm.chat_json, mail=intake.mail_to_box), indent=2))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
