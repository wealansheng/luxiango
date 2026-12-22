# 从零部署：现有 MySQL、固定端口、无需 Docker

本文使用 Ubuntu 22.04 / 24.04、Bash 和 root 终端演示。其他发行版需调整软件安装和 Nginx 配置目录。所有命令均在服务器上执行，微信开发者工具的操作除外。

## 1. 部署结果与准备

| 服务 | 监听地址 | 访问方式 |
| --- | --- | --- |
| miniapp 的 H5 网页 | Nginx `:80` | `http://服务器地址/` |
| 管理后台 | Nginx `:8864` | `http://服务器地址:8864/admin/`，根路径自动跳转 |
| Java backend | `127.0.0.1:8080` | 两个前端通过各自同源的 `/api/` 代理访问 |
| Python Agent | `127.0.0.1:8000` | Java 后端内部访问 |
| MySQL | 已有数据库地址 | 使用项目专用数据库与账号 |
| Redis | 已有 Redis 或本机安装 | 后端和 Agent 使用同一连接、数据库编号与命名空间 |

微信小程序安装包运行在微信内，没有独立 HTTP 监听端口。这里的 miniapp 80 端口指其 H5 网页。

约定代码目录 `/opt/luxiango`，静态目录 `/var/www/luxiango`，服务端配置 `/etc/luxiango/runtime.env`。将示例 `go.example.com` 替换为实际域名或服务器 IP；域名需先解析到服务器。

云服务器安全组和已有主机防火墙需允许 TCP 80、8864，并保留 SSH 通道。8080、8000 保持本机监听。数据库若在远端，需允许应用服务器通过内网访问。

## 2. 安装基础工具和 Java 21

先确认系统：

```bash
cat /etc/os-release
apt-get update
apt-get install -y curl ca-certificates git tar xz-utils nginx nano openssl default-mysql-client redis-tools
apt-get install -y openjdk-21-jdk-headless

java -version
javac -version
```

两项 Java 版本均应为 21。如果 Ubuntu 22.04 提示找不到包，检查是否启用 universe 与更新源，再安装；已有多个 Java 版本时用 `update-alternatives --config java` 和 `update-alternatives --config javac` 选择 21。

Ubuntu 22.04 的软件源可能提供旧版 Maven，这里单独安装 Maven 3.9.16：

```bash
mkdir -p /opt/tools
curl -fL https://downloads.apache.org/maven/maven-3/3.9.16/binaries/apache-maven-3.9.16-bin.tar.gz -o /opt/tools/apache-maven-3.9.16-bin.tar.gz
tar -xzf /opt/tools/apache-maven-3.9.16-bin.tar.gz -C /opt/tools

cat > /etc/profile.d/luxiango-maven.sh <<'EOF'
export PATH="/opt/tools/apache-maven-3.9.16/bin:$PATH"
EOF

. /etc/profile.d/luxiango-maven.sh
mvn -version
```

如果官方镜像已移除此版本，从 [Apache Maven 下载页](https://maven.apache.org/download.cgi)选择可用的 3.9 系列版本，并同时替换下载地址和目录中的版本号。

## 3. 安装 Node.js 22、PM2

已有 Node.js 22 和 PM2 时，可直接检查版本并跳过安装。

```bash
curl -fsSL https://raw.githubusercontent.com/nvm-sh/nvm/v0.41.0/install.sh | bash
export NVM_DIR="$HOME/.nvm"
. "$NVM_DIR/nvm.sh"

nvm install 22
nvm alias default 22
nvm use 22
npm install -g pm2

node --version
npm --version
pm2 --version
```

以上步骤和后续 PM2 命令使用同一 Linux 账号。nvm 和 PM2 都有用户级状态；本文 root 终端对应 `/root`。

## 4. 安装 uv 和独立 Python 3.12

服务器目前只有 Python 3.10、没有 `uv` 或 `python` 命令时，执行：

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
export PATH="$HOME/.local/bin:$PATH"

uv --version
uv python install 3.12
uv python find 3.12
```

项目需要 Python 3.12，后续使用 `agents/.venv/bin/python`。系统 `python3` 保持原有版本即可。重新登录后若找不到 uv，再执行上面的 PATH 命令。

## 5. 放置代码

把准备发布的完整代码上传到 `/opt/luxiango`，或者使用自己的仓库地址：

```bash
git clone '你的仓库URL' /opt/luxiango
cd /opt/luxiango
```

已有代码时直接进入目录。上传应包含 `agents/uv.lock`、两个前端的 `package-lock.json`、源码和 `deploy/`；Linux 上重新安装依赖，不上传 Windows 的 `.venv`、`node_modules`，也不要上传本地服务端 `.env`。

## 6. 使用现有 MySQL，准备 Redis

通过现有 MySQL 管理方式，以有权限的账号执行：

```sql
CREATE DATABASE IF NOT EXISTS luxiango
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;
```

使用已有应用账号时，为它授予 `luxiango` 库所需的读写、建表和迁移权限。如果数据库与应用在同一服务器，并且需要新建专用账号，可由数据库管理员执行：

```sql
CREATE USER 'luxiango'@'127.0.0.1' IDENTIFIED BY '替换为数据库密码';
GRANT ALL PRIVILEGES ON luxiango.* TO 'luxiango'@'127.0.0.1';
```

远端数据库的账号 Host 应匹配应用服务器地址。首次 Java 启动会自动执行 Flyway 迁移，不需要手动导入表结构。

Redis 已配好时直接使用现有连接信息。若还没有 Redis，可以在本机安装：

```bash
apt-get install -y redis-server
nano /etc/redis/redis.conf
```

在该配置文件找到并修改对应项，密码换成实际值：

```text
bind 127.0.0.1 ::1
protected-mode yes
requirepass 替换为Redis密码
appendonly yes
```

新安装的 Redis 配置完成后启动：

```bash
systemctl enable redis-server
systemctl restart redis-server
redis-cli -h 127.0.0.1 -p 6379 --askpass ping
```

输入密码后应返回 `PONG`。如需复用共享 Redis，保留现有服务配置，使用独立 `REDIS_NAMESPACE`。

## 7. 创建服务端配置

首次部署时执行：

```bash
cd /opt/luxiango
install -d -m 700 /etc/luxiango
install -m 600 deploy/.env.example /etc/luxiango/runtime.env
sed -i 's/\r$//' /etc/luxiango/runtime.env
nano /etc/luxiango/runtime.env
```

已有运行配置时直接编辑，避免用模板覆盖真实配置。上面的 `sed` 用于清除 Windows 上传文件可能包含的 CRLF 换行；配置应保存为 UTF-8、LF 换行。填写内容可参考下例，所有占位值均需替换：

```bash
AGENT_API_TOKEN='替换为内部服务凭据'
AGENT_BASE_URL='http://127.0.0.1:8000'

MODEL_BASE_URL='https://你的模型供应商地址/v1'
MODEL_NAME='供应商实际支持的模型名称'
MODEL_API_KEY='替换为模型API密钥'

MYSQL_URL='jdbc:mysql://127.0.0.1:3306/luxiango?connectionTimeZone=UTC&forceConnectionTimeZoneToSession=true&characterEncoding=UTF-8'
MYSQL_USER='luxiango'
MYSQL_PASSWORD='替换为数据库密码'

REDIS_HOST='127.0.0.1'
REDIS_PORT=6379
REDIS_PASSWORD='替换为Redis密码'
REDIS_DATABASE=0
REDIS_NAMESPACE='luxiango:'

ADMIN_BOOTSTRAP_USERNAME='admin'
ADMIN_BOOTSTRAP_PASSWORD='替换为至少8字符的管理员密码'
COOKIE_SECURE=false

TENCENT_MAP_ENABLED=false
TENCENT_MAP_KEY=''
WECHAT_APP_ID=''
WECHAT_APP_SECRET=''
WECHAT_CODE_ENV=release
WECHAT_CODE_CHECK_PATH=true
```

模型需要支持工具调用和流式输出。按供应商要求填写 Base URL，通常包含 `/v1`，不要填写具体聊天接口路径。模板的 `MYSQL_ROOT_PASSWORD` 仅用于可选 Compose，这次部署不使用，可以删除。

可以用 `openssl rand -hex 32` 生成内部凭据，然后手动填入 `AGENT_API_TOKEN`。此处和其他密钥只存放在服务端。

`runtime.env` 使用 Bash 语法：数据库 URL 包含 `&`，必须加引号；密码中的 `$`、`#`、空格也需要正确引用。若值含单引号，应按 Bash 规则转义，不能原样放入一对单引号内。此文件不要复制到 `backend/.env`，后者使用 Java properties 格式。

当前两个前端入口均为 HTTP，`COOKIE_SECURE=false` 才能保持 Cookie 登录。管理员仅在管理员表为空时初始化；修改配置中的初始密码不会重置已有账号。

## 8. 安装项目依赖、检查并构建

在项目根目录执行，逐条确认成功：

```bash
cd /opt/luxiango
uv sync --project agents --locked --no-dev --python 3.12
./agents/.venv/bin/python --version

mvn -f backend/pom.xml package

npm --prefix app/admin ci --ignore-scripts
npm --prefix app/admin test
npm --prefix app/admin run typecheck
npm --prefix app/admin run build

npm --prefix app/miniapp ci --ignore-scripts
npm --prefix app/miniapp test
npm --prefix app/miniapp run typecheck
VITE_API_BASE_URL= npm --prefix app/miniapp run build:h5
```

H5 的 API 根地址留空，通过当前网站 `/api/` 代理。管理端同样使用同源 API。这样在 80 和 8864 两个入口均可保持登录，无需配置跨域。

产物应为：

```text
backend/target/luxiango-backend-0.1.0.jar
agents/.venv/bin/python
app/miniapp/dist/build/h5/index.html
app/admin/dist/index.html
```

## 9. 用 PM2 启动 backend 与 Agent

```bash
cd /opt/luxiango
bash -n /etc/luxiango/runtime.env

set -a
. /etc/luxiango/runtime.env
set +a

pm2 start deploy/ecosystem.config.cjs
pm2 status

curl -fsS http://127.0.0.1:8000/health/ready
curl -fsS http://127.0.0.1:8080/health/ready
```

两个 PM2 进程应为 `luxiango-agents`、`luxiango-backend`，状态为 online；Java 首次迁移期间需等待启动完成再检查。Agent 的响应还应检查 `usage_reporting`，确认 Redis 用量回传正常。若失败，查看对应日志：

```bash
pm2 logs luxiango-agents --lines 100
pm2 logs luxiango-backend --lines 100
```

日志查看按 Ctrl+C 退出，不会停止服务。健康检查不会主动调用付费模型，通过后仍需要实际聊天验收。交通能力内置在 Agent 中，无需额外交通进程。

正常启动后保存并配置开机恢复：

```bash
pm2 save
pm2 startup
```

执行 `pm2 startup` 输出的完整安装命令，再执行一次 `pm2 save`。使用 nvm 时，输出命令包含当前 Node 路径，后续更换 Node 路径后需重新生成启动配置。PM2 不会自动读取 `runtime.env`，开机恢复使用已保存的进程环境；修改配置后按第 13 节重启并保存。

## 10. 发布前端与安装 Nginx 配置

```bash
cd /opt/luxiango
install -d -m 755 /var/www/luxiango/h5 /var/www/luxiango/admin
cp -a app/miniapp/dist/build/h5/. /var/www/luxiango/h5/
cp -a app/admin/dist/. /var/www/luxiango/admin/
chmod -R u=rwX,go=rX /var/www/luxiango

install -d -m 755 /etc/nginx/snippets
install -m 644 deploy/nginx/luxiango-api.conf /etc/nginx/snippets/luxiango-api.conf
install -m 644 deploy/nginx/luxiango.conf /etc/nginx/sites-available/luxiango
nano /etc/nginx/sites-available/luxiango
```

把两个 `server_name go.example.com;` 都改成实际域名或服务器公网 IP。例如：

```nginx
server_name 你的服务器公网IP;
```

同一入口同时支持域名和 IP 时，写成 `server_name 实际域名 实际公网IP;`。通过 Host 匹配站点，避免 IP 请求落到系统默认站点。

启用配置：

```bash
ln -s /etc/nginx/sites-available/luxiango /etc/nginx/sites-enabled/luxiango
nginx -t
systemctl enable nginx
systemctl reload nginx
```

已有同名软链接时跳过 `ln -s`。若 `nginx -t` 失败，先修复再重载。使用宝塔或自定义 Nginx 时，将站点配置放进其实际加载的 `http {}` 目录，并相应调整 snippet 路径，不要同时创建重复监听的站点。

配置包含两个监听端口，以及两端共用的 API 代理；聊天流已关闭响应缓冲、缓存和压缩。`proxy_pass` 保留 `/api/` 前缀。不要给前端配置 `http://127.0.0.1:8080`，用户浏览器中的 localhost 指向用户设备。

## 11. 验证外部访问

把以下地址替换成实际域名或公网 IP：

```bash
ss -lntp | grep -E ':(80|8864|8080|8000)\b'
curl -I http://go.example.com/
curl -I http://go.example.com:8864/admin/
curl -fsS http://go.example.com/api/v1/auth/csrf
curl -fsS http://go.example.com:8864/api/admin/v1/auth/csrf
```

若前端请求返回 HTML 而不是 API JSON，检查 API snippet 是否安装、Nginx 是否加载正确站点。若本机可访问而外网超时，检查云安全组、主机防火墙和端口占用。

浏览器打开 H5 和后台。后台使用配置的初始化账号登录，并按页面提示修改密码；再验证真实模型聊天、会话保存、路线查询、人机确认和用量记录。H5 用户账号按现有用户名密码登录或微信登录流程准备。

HTTP 公网访问无法验证 H5 的浏览器定位能力；定位需要 HTTPS。微信真机也需要 HTTPS 合法域名，见下一节。

## 12. 微信小程序与后续 HTTPS

80 端口的 H5 可先用于 HTTP 联调。微信小程序发布前需准备可访问的 HTTPS API 域名：可在同一 Nginx 增加 443，也可由现有 HTTPS 网关转发到本机 80。部署证书时保留聊天流代理设置。若使用网关，确认其连接超时与 SSE 转发行为。

H5、后台改为通过 HTTPS 访问后，将 `COOKIE_SECURE=true` 并重新加载运行配置；该变量同时作用于两个前端入口，要一起切换或限制剩余的 HTTP 登录入口。证书申请和续期参考 [Certbot Nginx 官方说明](https://certbot.eff.org/instructions?os=snap&ws=nginx)。

微信相关服务端配置：

```bash
WECHAT_APP_ID='实际小程序AppID'
WECHAT_APP_SECRET='实际AppSecret'
WECHAT_CODE_ENV=release
WECHAT_CODE_CHECK_PATH=true
```

在 `app/miniapp/src/manifest.json` 的 `mp-weixin.appid` 填写同一个真实 AppID。构建时指定 HTTPS 根地址，不带 `/api`：

```bash
cd /opt/luxiango
VITE_API_BASE_URL=https://实际HTTPS域名 npm --prefix app/miniapp run build:mp-weixin
```

将 `app/miniapp/dist/build/mp-weixin` 下载到开发电脑，导入微信开发者工具。配置 request 合法域名、定位声明及所需权限，完成真机检查后上传、审核、发布。H5 扫码登录需要发布包包含 `pages/login/confirm`，且服务端 AppID 与小程序一致。密钥不能放进任何 `VITE_` 变量。

## 13. 更新与排障

更新前记录当前发布版本，并备份数据库与服务端配置。数据库迁移可能使旧程序无法直接回退，不要修改已经执行过的 Flyway 迁移文件。

上传或拉取已确认的代码版本，重复第 8 节安装与构建步骤。在单目录部署中，更新正在运行的 Python 代码、环境或 JAR 前，应安排维护窗口并停止这两个应用：

```bash
cd /opt/luxiango
pm2 stop deploy/ecosystem.config.cjs
```

完成构建和静态文件复制后，重新加载配置并启动：

```bash
cd /opt/luxiango
set -a
. /etc/luxiango/runtime.env
set +a

pm2 restart deploy/ecosystem.config.cjs --update-env
```

检查两个健康接口与实际登录、聊天后，执行 `pm2 save`。仅更新前端时重新构建并复制对应静态目录即可；修改 Nginx 时先执行 `nginx -t` 再重载。

| 现象 | 优先检查 |
| --- | --- |
| `uv: command not found` | `$HOME/.local/bin` 是否加入当前终端 PATH |
| Python 显示 3.10 | 用 `./agents/.venv/bin/python --version` 验证项目解释器 |
| 后端启动失败 | MySQL URL、密码、库是否存在、迁移权限、Java 21 |
| Agent 返回 503 | 模型密钥、内部凭据；地图开启时是否填写 Key |
| Redis 或用量回传异常 | 两端连接、密码、`REDIS_DATABASE` 和 `REDIS_NAMESPACE` |
| 内部接口 401 | 两端 `AGENT_API_TOKEN` 是否一致，修改后是否更新 PM2 环境 |
| HTTP 登录后仍未登录 | 当前 HTTP 配置是否为 `COOKIE_SECURE=false` |
| 后台白屏、资源 404 | `/admin/` 路径、静态复制位置、Nginx 8864 站点 |
| Nginx 502 | PM2 状态与本机 8080 健康接口 |
| 聊天内容集中出现或提前断开 | 每层代理的缓冲、压缩、超时配置 |

安装命令参考 [uv 官方安装文档](https://docs.astral.sh/uv/getting-started/installation/)、[nvm 官方说明](https://github.com/nvm-sh/nvm)、[Maven 安装说明](https://maven.apache.org/install.cgi)、[PM2 开机恢复说明](https://pm2.keymetrics.io/docs/usage/startup/)。本文中的项目端口与目录以仓库实际配置为准。
