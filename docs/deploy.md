# 部署到服务器

把后端（含数据库、论文模块和网页版）装到一台 Linux 服务器上，网页版和微信小程序都连它。数据库是 SQLite，跟着后端一起，不用另装数据库软件。

## 服务器要求

- 64 位 Linux：Ubuntu 22.04 / 24.04、Debian 12、CentOS Stream / Rocky / Alibaba Cloud Linux 3 都可以；Python 3.10 以上（Ubuntu 22.04 起自带）。
- 建议 2 核 2 GB 内存以上；论文 PDF 和数据库放在 `/var/lib/studypod`，按每位同学几十到上百 MB 预留磁盘。
- 云服务器控制台的**安全组 / 防火墙**放行 22（SSH）和 80（网页）端口；以后配 HTTPS 再放行 443。后端自己的 8780 端口只在本机监听，**不要**对外开放。

## 目录约定

| 位置 | 内容 | 部署时会不会被覆盖 |
| --- | --- | --- |
| `/opt/muc-study-pod` | 代码、构建好的网页、Python 虚拟环境 | 每次部署覆盖 |
| `/var/lib/studypod` | 数据库、论文库和 PDF、加密密钥 `secret.key`、论文备份 | 不会 |
| `/etc/studypod.env` | 配置（公网地址、抓取频率、可选的大模型密钥） | 不会（只更新公网地址一行） |

后端以 `studypod` 用户运行（systemd 服务 `studypod`），只能写 `/var/lib/studypod`；Nginx 在 80 端口把请求转给本机的 8780。

## 第一次部署

**1. 让这台电脑能免密登录服务器**（只做一次）。生成一把只用于部署的密钥，把公钥装到服务器上：

```bash
ssh-keygen -t ed25519 -f ~/.ssh/studypod_deploy -N "" -C studypod-deploy
ssh-copy-id -i ~/.ssh/studypod_deploy.pub root@服务器IP     # 这里输入服务器密码（只输这一次）
ssh -i ~/.ssh/studypod_deploy root@服务器IP true && echo 可以登录
```

没有 `ssh-copy-id` 时，也可以在云服务器控制台的网页终端里，把 `~/.ssh/studypod_deploy.pub` 的那一行内容追加到服务器的 `/root/.ssh/authorized_keys`。

**2. 一条命令部署**（在项目根目录运行）：

```bash
bash scripts/deploy.sh root@服务器IP
```

它会：本机构建前端 → 服务器安装 Python、Nginx → 上传代码（本机的 `data/`、`.env`、小程序代码不上传）→ 安装 Python 依赖（默认用清华 PyPI 镜像，海外服务器可以设 `PIP_INDEX_URL=https://pypi.org/simple`）→ 写 `/etc/studypod.env`、配置 systemd 和 Nginx → 检查服务。最后看到“部署完成”就好了。

**3. 打开网页**：浏览器访问 `http://服务器IP`，**第一个注册的账号自动成为管理员**（请马上用自己的账号注册）。然后在“管理后台 → 平台大模型接口”里填大模型的接口地址、模型和 API Key，保存后立即生效。

## 小程序连服务器

- 把 `miniprogram/config.js` 里的 `API_BASE` 改成 `http://服务器IP`，再在微信开发者工具里上传。仓库是公开的，不想让服务器地址进仓库时，改完运行一次 `git update-index --skip-worktree miniprogram/config.js`，之后 git 不会提交它。登录页底部的“服务器”也能在单台手机上临时改，“恢复默认”回到 `config.js` 里的地址。
- 用 IP + HTTP 时，微信只允许开发版和体验版在**打开调试**后连接：手机上打开小程序，右上角“···”→“开发调试”→“打开调试”，重新进入。
- 要让别人不开调试就能用（以及正式发布），需要一个**已备案的域名**配上 HTTPS，并在小程序后台“开发管理 → 开发设置 → 服务器域名”里把它加进 request 合法域名和 downloadFile 合法域名。

## 以后更新

本机改完代码，再跑一次同样的命令即可，数据和配置不受影响：

```bash
bash scripts/deploy.sh root@服务器IP
```

## 日常运维（在服务器上）

```bash
systemctl status studypod                 # 服务状态
journalctl -u studypod -f                 # 实时日志
systemctl restart studypod                # 改了 /etc/studypod.env 之后重启
nano /etc/studypod.env                    # 改配置
```

备份：管理后台的“论文模块数据存储 → 立即备份全部”会把论文数据打包到 `/var/lib/studypod/backups/`。整个平台的数据就是 `/var/lib/studypod` 这个目录，停服务后整体打包即可完整备份（里面的 `secret.key` 和数据库含学生的登录状态，不要外传）。

## 以后加域名和 HTTPS

域名解析到服务器 IP（大陆服务器需先备案）后：

```bash
# 1. 把 /etc/nginx/conf.d/studypod.conf 里的 server_name _; 改成 server_name 你的域名;
apt install -y certbot python3-certbot-nginx      # CentOS 系用 dnf install certbot python3-certbot-nginx
certbot --nginx -d 你的域名                         # 自动申请证书、改 Nginx 配置、定期续期
# 2. /etc/studypod.env 里改 STUDYPOD_PUBLIC_ORIGIN=https://你的域名，然后
systemctl restart studypod
```

在本机以后部署时带上地址：`PUBLIC_ORIGIN=https://你的域名 bash scripts/deploy.sh root@服务器IP`，小程序的 `API_BASE` 也改成这个地址。

## 安全

- 同学会在平台上输入统一认证密码，务必只部署在自己能控制的服务器上，有条件尽快上 HTTPS。
- 只对外开放 22、80（和 443）端口。
- 不再需要这台电脑部署时，在服务器的 `~/.ssh/authorized_keys` 里删掉 `studypod-deploy` 那一行，部署密钥就失效了。
