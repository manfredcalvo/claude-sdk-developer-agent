#!/usr/bin/env bash
set -euo pipefail

# Full setup script for the Claude SDK Developer Agent
# Run from the project root: ./scripts/setup.sh

echo "=== Claude SDK Developer Agent — Full Setup ==="
echo ""

# 1. Install skills
echo "--- Step 1: Install Databricks skills ---"
bash scripts/setup-skills.sh
echo ""

# 2. Create virtual environment and install dependencies
echo "--- Step 2: Install Python dependencies ---"
if command -v uv &> /dev/null; then
    uv venv .venv
    source .venv/bin/activate
    uv pip install -e ".[agent]"
else
    python3 -m venv .venv
    source .venv/bin/activate
    pip install -e ".[agent]"
fi
echo ""

# 3. Generate requirements files
echo "--- Step 3: Generate requirements files ---"
python3 scripts/generate-app-requirements.py
echo ""

echo "=== Setup Complete ==="
echo ""
echo "Activate the environment:"
echo "  source .venv/bin/activate"
echo ""
echo "Next steps:"
echo "  1. Configure .claude/settings.json with your Databricks AI Gateway credentials"
echo "  2. Run: databricks bundle deploy -p <profile>"
echo "  3. Run: scripts/lakebase-role-setup.py to set up DB permissions"
echo "  4. See README.md for full deployment instructions"
