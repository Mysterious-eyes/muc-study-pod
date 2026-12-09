#!/usr/bin/env bash
# 在服务器上以 root 运行；本机的 scripts/deploy.sh 会自动调用它，一般不用手动跑。可以重复运行。
#   bash server-setup.sh packages   安装系统软件（Python、Nginx、rsync）
#   bash server-setup.sh install    建用户和数据目录、装 Python 依赖、写配置、配 systemd 和 Nginx、检查服务
# 目录约定：代码 /opt/muc-study-pod（每次部署覆盖），数据 /var/lib/studypod，配置 /etc/studypod.env（都不会被部署覆盖）。
set -euo pipefail
APP=/opt/muc-study-pod
DATA=/var/lib/studypod
ENV_FILE=/etc/studypod.env
PUBLIC_ORIGIN="${PUBLIC_ORIGIN:-}"
PIP_INDEX="${PIP_INDEX_URL:-https://pypi.tuna.tsinghua.edu.cn/simple}"   # 国内服务器默认用清华镜像
log() { printf '\n==> %s\n' "$*"; }
[ "$(id -u)" = 0 ] || { echo '请用 root 运行（或在前面加 sudo）'; exit 1; }

do_packages() {
  log '安装系统软件'
  if command -v apt-get >/dev/null; then
    export DEBIAN_FRONTEND=noninteractive
    apt-get update -qq
    apt-get install -y -qq python3 python3-venv python3-pip nginx rsync curl >/dev/null
  elif command -v dnf >/dev/null; then
    dnf install -y -q python3 python3-pip nginx rsync curl
  elif command -v yum >/dev/null; then
    yum install -y -q python3 python3-pip nginx rsync curl
  else
    echo '不认识这台服务器的包管理器（需要 apt、dnf 或 yum）'; exit 1
  fi
}

do_install() {
  local py
  py="$(command -v python3.12 || command -v python3.11 || command -v python3.10 || command -v python3)"
  "$py" -c 'import sys; sys.exit(sys.version_info < (3, 10))' || { echo "需要 Python 3.10 以上，这台服务器是 $("$py" -V)"; exit 1; }

  log '服务用户和数据目录'
  id studypod >/dev/null 2>&1 || useradd --system --home-dir "$DATA" --shell /usr/sbin/nologin studypod
  install -d -o studypod -g studypod -m 750 "$DATA"

  log "Python 依赖（$("$py" -V)）"
  [ -x "$APP/.venv/bin/python" ] || "$py" -m venv "$APP/.venv"
  "$APP/.venv/bin/pip" install -q --upgrade pip -i "$PIP_INDEX"
  "$APP/.venv/bin/pip" install -q -r "$APP/requirements.txt" -i "$PIP_INDEX"

  log "配置 $ENV_FILE"
  if [ ! -f "$ENV_FILE" ]; then
    cat > "$ENV_FILE" <<CONF
# 民大智学舱配置。改完运行 systemctl restart studypod 生效。
STUDYPOD_HOST=127.0.0.1
STUDYPOD_PORT=8780
STUDYPOD_DATA=$DATA
# 不读代码目录里的 .env，配置只看这个文件
STUDYPOD_DOTENV=0
# 浏览器访问平台用的地址（用 IP 访问时是 http://IP，有域名后改成 https://域名）
STUDYPOD_PUBLIC_ORIGIN=$PUBLIC_ORIGIN
STUDYPOD_CRAWL_MINUTES=120
STUDYPOD_PAPERNEST_FEATURES=discover,search,classics,library,reader,notes,study,courses,directions,settings,jobs
# 大模型：推荐用管理员账号在网页“管理后台 → 平台大模型接口”里填，加密存进数据库；也可以写在下面
# STUDYPOD_LLM_BASE_URL=https://api.deepseek.com
# STUDYPOD_LLM_API_KEY=
# STUDYPOD_LLM_MODEL=deepseek-chat
CONF
  elif [ -n "$PUBLIC_ORIGIN" ]; then
    sed -i "s|^STUDYPOD_PUBLIC_ORIGIN=.*|STUDYPOD_PUBLIC_ORIGIN=$PUBLIC_ORIGIN|" "$ENV_FILE"
  fi
  chown root:studypod "$ENV_FILE"
  chmod 640 "$ENV_FILE"

  log 'systemd 服务'
  install -m 644 "$APP/deploy/studypod.service" /etc/systemd/system/studypod.service
  systemctl daemon-reload
  systemctl enable -q studypod
  systemctl restart studypod

  log 'Nginx'
  install -m 644 "$APP/deploy/nginx-studypod.conf" /etc/nginx/conf.d/studypod.conf
  [ -L /etc/nginx/sites-enabled/default ] && rm /etc/nginx/sites-enabled/default   # Debian/Ubuntu 自带的默认站点会占用 80 端口
  nginx -t
  systemctl enable -q nginx
  systemctl reload nginx 2>/dev/null || systemctl restart nginx
  if command -v ufw >/dev/null && ufw status | grep -q 'Status: active'; then ufw allow 80/tcp >/dev/null; fi
  if command -v firewall-cmd >/dev/null && firewall-cmd --state >/dev/null 2>&1; then
    firewall-cmd -q --permanent --add-service=http && firewall-cmd -q --reload
  fi

  log '检查服务'
  for _ in $(seq 1 60); do
    if curl -fs -o /dev/null http://127.0.0.1:8780/api/platform; then  # 刚启动时连不上是正常的，静默重试
      curl -fsS -o /dev/null http://127.0.0.1/api/platform && echo 'Nginx → 后端 正常' || echo 'Nginx 转发失败，运行 nginx -t 和 journalctl -u nginx 查看'
      echo "部署完成。浏览器打开 ${PUBLIC_ORIGIN:-http://服务器IP}，第一个注册的账号自动成为管理员。"
      return 0
    fi
    sleep 2
  done
  echo '后端两分钟内没有起来，最近的日志：'; journalctl -u studypod -n 40 --no-pager; exit 1
}

case "${1:-}" in
  packages) do_packages ;;
  install) do_install ;;
  *) echo '用法：bash server-setup.sh packages|install'; exit 1 ;;
esac
