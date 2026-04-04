"""Generate requirements files from pyproject.toml.

- src/app/requirements.txt: base + [app] deps (for Streamlit app)
- notebooks/requirements.txt: base + [agent] deps (for Databricks notebook)
"""

import tomllib
from pathlib import Path

ROOT = Path(__file__).parent.parent
PYPROJECT = ROOT / "pyproject.toml"

with open(PYPROJECT, "rb") as f:
    config = tomllib.load(f)

base_deps = config["project"]["dependencies"]
optional = config["project"].get("optional-dependencies", {})

targets = {
    ROOT / "src" / "app" / "requirements.txt": ("app", "Streamlit app"),
    ROOT / "notebooks" / "requirements.txt": ("agent", "Databricks notebook"),
}

for output_path, (group, label) in targets.items():
    group_deps = optional.get(group, [])
    lines = [
        f"# AUTO-GENERATED from pyproject.toml ({label}) — do not edit manually",
        "# Run: python scripts/generate-app-requirements.py",
        "",
    ]
    lines.extend(base_deps)
    lines.extend(group_deps)
    output_path.write_text("\n".join(lines) + "\n")
    print(f"Written {len(base_deps) + len(group_deps)} deps to {output_path}")
