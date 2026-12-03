#!/usr/bin/env bash
# 產生要發布的網站：
#   site/          ← main 分支（正式版）
#   site/preview/  ← preview 分支（預覽版，若存在）；資料一律用 main 的 data/
set -euo pipefail
python src/build_site.py
if git fetch -q --depth=1 origin preview 2>/dev/null; then
  rm -rf /tmp/pv && git worktree add -q --detach /tmp/pv FETCH_HEAD
  rm -rf /tmp/pv/data && cp -r data /tmp/pv/data
  BASE=$(python -c "import json;print((json.load(open('config.json')).get('site_url') or 'https://bochen0816.github.io/tw-deal-tracker').rstrip('/'))")
  (cd /tmp/pv && PREVIEW=1 SITE_BASE="${SITE_BASE:-$BASE}/preview" python src/build_site.py)
  mv /tmp/pv/site site/preview
  git worktree remove --force /tmp/pv
  echo "已產生預覽版 site/preview/"
else
  echo "沒有 preview 分支，只產生正式版"
fi
