"""Print the ClutterAI_Organized folder tree directly from CATEGORY_TREE."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import OUTPUT_DIR_NAME
from app.domain.categories import CATEGORY_TREE


def render_tree_markdown() -> str:
    """Return a Markdown code block describing every category folder under OUTPUT_DIR_NAME."""
    lines = [f"{OUTPUT_DIR_NAME}/"]
    for category, subcategories in CATEGORY_TREE.items():
        if category == "Needs_Review":
            continue
        if category == "Other":
            lines.append("├── Other/")
            lines.append("│   └── General/")
            continue
        lines.append(f"├── {category}/")
        for idx, sub in enumerate(subcategories):
            branch = "└──" if idx == len(subcategories) - 1 else "├──"
            lines.append(f"│   {branch} {sub}/")
    lines.append("└── Needs_Review/  (preview only in v1.0; files stay untouched)")
    return "\n".join(lines)


if __name__ == "__main__":
    print(render_tree_markdown())
