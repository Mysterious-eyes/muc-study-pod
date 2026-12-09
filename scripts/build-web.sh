#!/usr/bin/env bash
# 构建平台前端（含嵌入的 PaperNest 前端）。
#
# 正常机器上直接：npm install && npm run build
# 若项目放在不能执行二进制 / 不支持符号链接的磁盘（如挂载的 Windows 盘），用本脚本：
# 把源码同步到家目录下的构建镜像（那里装 node_modules），构建完再把 dist 拷回项目。
set -euo pipefail
SRC="$(cd "$(dirname "$0")/.." && pwd)"
MIRROR="${STUDYPOD_BUILD_MIRROR:-$HOME/.cache/muc-study-pod-build}"
mkdir -p "$MIRROR"
cp "$SRC/package.json" "$SRC/vite.config.ts" "$SRC/tsconfig.json" "$MIRROR/"
[ -f "$SRC/package-lock.json" ] && cp "$SRC/package-lock.json" "$MIRROR/"
[ -d "$MIRROR/node_modules" ] || (cd "$MIRROR" && npm ci --no-audit --no-fund)
rsync -a --delete --exclude dist "$SRC/web/" "$MIRROR/web/"
mkdir -p "$MIRROR/papernest/frontend"
rsync -a --delete --exclude node_modules --exclude dist "$SRC/papernest/frontend/" "$MIRROR/papernest/frontend/"
cd "$MIRROR"
node node_modules/typescript/bin/tsc -p tsconfig.json
node node_modules/vite/bin/vite.js build
rsync -a --delete "$MIRROR/web/dist/" "$SRC/web/dist/"
echo "built -> $SRC/web/dist"
