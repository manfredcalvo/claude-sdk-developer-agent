#!/usr/bin/env bash
set -euo pipefail

# Downloads Databricks skills from the ai-dev-kit repo into .claude/skills/
# Source: https://github.com/databricks-solutions/ai-dev-kit/tree/main/databricks-skills

REPO_URL="https://github.com/databricks-solutions/ai-dev-kit.git"
SKILLS_DIR=".claude/skills"
CUSTOM_SKILL_DIR="$SKILLS_DIR/etl-developer"

# Skills to install (data engineering focused)
SKILLS=(
    databricks-bundles
    databricks-config
    databricks-dbsql
    databricks-execution-compute
    databricks-jobs
    databricks-python-sdk
    databricks-spark-declarative-pipelines
    databricks-unity-catalog
)

echo "=== Claude SDK Developer Agent — Skills Setup ==="
echo ""

# Clone to temp dir
TMPDIR=$(mktemp -d)
trap "rm -rf $TMPDIR" EXIT

echo "Downloading skills from ai-dev-kit..."
git clone --depth 1 --filter=blob:none --sparse "$REPO_URL" "$TMPDIR/ai-dev-kit" 2>/dev/null
cd "$TMPDIR/ai-dev-kit"
git sparse-checkout set databricks-skills 2>/dev/null
cd - > /dev/null

# Ensure skills directory exists, preserve custom skill
mkdir -p "$SKILLS_DIR"

# Backup custom etl-developer skill if it exists
if [ -d "$CUSTOM_SKILL_DIR" ]; then
    cp -r "$CUSTOM_SKILL_DIR" "$TMPDIR/etl-developer-backup"
fi

# Copy each skill
for skill in "${SKILLS[@]}"; do
    src="$TMPDIR/ai-dev-kit/databricks-skills/$skill"
    if [ -d "$src" ]; then
        rm -rf "$SKILLS_DIR/$skill"
        cp -r "$src" "$SKILLS_DIR/$skill"
        echo "  Installed: $skill"
    else
        echo "  Warning: $skill not found in repo"
    fi
done

# Restore custom skill
if [ -d "$TMPDIR/etl-developer-backup" ]; then
    cp -r "$TMPDIR/etl-developer-backup" "$CUSTOM_SKILL_DIR"
    echo "  Preserved: etl-developer (custom)"
fi

echo ""
echo "Skills installed to $SKILLS_DIR/"
echo "Done."
