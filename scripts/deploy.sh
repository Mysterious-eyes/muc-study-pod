#!/usr/bin/env bash
# 把民大智学舱部署到一台 Linux 服务器（Ubuntu / Debian / CentOS 系）。第一次部署和以后每次更新都用这一条：
#
#   scripts/deploy.sh root@服务器IP
#   SSH_PORT=2222 scripts/deploy.sh root@服务器IP              # SSH 不是 22 端口时
#   PUBLIC_ORIGIN=https://域名 scripts/deploy.sh root@服务器IP   # 配好域名和 HTTPS 以后
#
# 做的事：本机构建前端 → 服务器装系统软件 → 上传代码到 /opt/muc-study-pod → 服务器装 Python 依赖、配 systemd 和 Nginx → 检查服务。
# 服务器上的数据（/var/lib/studypod）和配置（/etc/studypod.env）不会被覆盖；本机的 data/、.env 不会上传。
# 默认用 ~/.ssh/studypod_deploy 这把密钥登录（没有就用 SSH 默认的密钥）；用非 root 账号时需要免密 sudo。
set -euo pipefail
export LC_ALL=C.UTF-8 LANG=C.UTF-8   # SSH 会把本机语言环境带到服务器，服务器上不一定装了本机的语言包
TARGET="${1:?用法：scripts/deploy.sh 用户@服务器IP}"
SRC="$(cd "$(dirname "$0")/.." && pwd)"
KEY="${SSH_KEY:-$HOME/.ssh/studypod_deploy}"
SSH=(ssh -p "${SSH_PORT:-22}" -o StrictHostKeyChecking=accept-new -o BatchMode=yes)
[ -f "$KEY" ] && SSH+=(-i "$KEY")
HOST="${TARGET#*@}"
ORIGIN="${PUBLIC_ORIGIN:-http://$HOST}"
APP=/opt/muc-study-pod
SUDO=""
[ "${TARGET%%@*}" = root ] || SUDO="sudo -n"

echo "==> 构建前端"
[ "${SKIP_BUILD:-0}" = 1 ] || bash "$SRC/scripts/build-web.sh"
[ -f "$SRC/web/dist/index.html" ] || { echo 'web/dist 不存在，先构建前端'; exit 1; }
[ -f "$SRC/papernest/backend/embed.py" ] || { echo 'papernest/ 子模块是空的：git submodule update --init'; exit 1; }

echo "==> 服务器：安装系统软件"
"${SSH[@]}" "$TARGET" "$SUDO bash -s -- packages" < "$SRC/deploy/server-setup.sh"

echo "==> 上传代码到 $TARGET:$APP"
"${SSH[@]}" "$TARGET" "$SUDO mkdir -p $APP"
rsync -az --delete --rsync-path="$SUDO rsync" -e "${SSH[*]}" \
  --exclude '.git' --exclude '/data/' --exclude '/.env' --exclude '/.venv/' --exclude 'node_modules/' \
  --exclude '__pycache__/' --exclude '.pytest_cache/' --exclude '/miniprogram/' --exclude '/tests/' \
  --exclude '/papernest/data/' --exclude '/papernest/tests/' --exclude '/papernest/frontend/dist/' \
  --exclude '/*.zip' --exclude '/*.patch' \
  "$SRC/" "$TARGET:$APP/"

echo "==> 服务器：安装依赖、配置服务"
"${SSH[@]}" "$TARGET" "$SUDO env PUBLIC_ORIGIN='$ORIGIN' bash $APP/deploy/server-setup.sh install"
