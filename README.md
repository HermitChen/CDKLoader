# CDK Loader

CDK Loader 是一个面向账号库存管理和按额度交付的 Web 服务。管理员可以批量导入账号、验证凭据、生成 CDK 并查看兑换记录；使用者通过公开提取页提交 CDK，系统在交付前实时验活账号，并生成一次性下载文件。

## 主要功能

- **账号导入**：支持 JSON、CSV、TXT 和 ZIP，提供导入预览、重复账号处理和可选的导入后预验活。
- **凭据验活**：远端验活会校验 OAuth 身份及实际 ChatGPT 接口，支持 Refresh Token 刷新；兑换时会再次实时验证候选账号并自动补位。
- **CDK 管理**：按邮箱类型、数量和账号额度生成 CDK，支持微软邮箱（Hotmail/Outlook 各国家后缀）、苹果邮箱、谷歌邮箱和通用邮箱；支持有效期、状态、额度筛选、复制和批量删除。兑换时会按 CDK 类型自动从对应邮箱库存交付账号。
- **兑换交付**：支持一次提交多个 CDK、幂等任务、进度查询和一次性下载；已兑换 CDK 可在限时窗口内补发其首次关联账号。
- **双格式 JSON 包**：JSON 交付会生成带时间戳的 ZIP，同时包含 `cpa/` 和 `sub2api/` 两种目录格式，不生成 `manifest.json`。
- **运营后台**：提供账号池、CDK、兑换记录的服务端筛选、分页、当前页全选和批量操作，账号池可按有无 Refresh Token 筛选，并由管理员勾选账号后导出。
- **凭据保护**：账号敏感字段使用 AES-GCM 加密后写入数据库，CDK 使用带密钥摘要匹配。

## 技术栈

- FastAPI、SQLAlchemy、SQLite
- Vue 3、Nanocat UI、Vite 7
- Docker、Docker Compose
- Python 3.12、Node.js 22

## 快速部署

### 环境要求

- Docker Engine 或 Docker Desktop
- Docker Compose v2

### 启动服务

```bash
cp .env.example .env
```

启动前至少修改 `.env` 中的以下配置：

```dotenv
ADMIN_PASSWORD=替换为强密码
ADMIN_TOKEN=替换为随机长字符串
CREDENTIAL_SECRET=替换为随机长字符串
CDK_PEPPER=替换为另一段随机长字符串
```

服务启动后，登录管理后台的“系统参数”页面设置公开服务地址、验活参数、导入限制和自动清理策略。

可以使用 OpenSSL 生成随机值：

```bash
openssl rand -hex 32
```

拉取并启动已发布镜像：

```bash
docker compose pull
docker compose up -d
```

检查运行状态：

```bash
docker compose ps
docker compose logs -f cdkloader
curl http://127.0.0.1:1456/health
```

默认访问地址：

- 公开提取页：`http://127.0.0.1:1456/`
- 管理后台：`http://127.0.0.1:1456/admin`
- API 文档：`http://127.0.0.1:1456/docs`

SQLite 数据保存在宿主机的 `./data` 目录中。停止服务不会删除数据：

```bash
docker compose down
```

## 镜像版本

默认镜像仓库为 `ghcr.io/hermitchen/cdkloader`。可以在 `.env` 中使用固定日期版本或最新版：

```dotenv
CDK_LOADER_IMAGE=ghcr.io/hermitchen/cdkloader:20260801
# 或
CDK_LOADER_IMAGE=ghcr.io/hermitchen/cdkloader:latest
```

固定日期标签适合生产环境回滚，`latest` 适合跟随最新发布版本。

## 配置说明

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `CDK_LOADER_IMAGE` | `ghcr.io/hermitchen/cdkloader:latest` | Docker Compose 使用的镜像 |
| `CDK_LOADER_PORT` | `1456` | 映射到宿主机的端口 |
| `DATABASE_URL` | `sqlite:///./data/cdkloader.db` | SQLite 数据库连接地址 |
| `ADMIN_PASSWORD` | `change-me` | 管理后台登录密码，生产环境必须修改 |
| `ADMIN_TOKEN` | `change-me-admin-token` | 管理 API Bearer Token，生产环境必须修改 |
| `CREDENTIAL_SECRET` | 开发占位值 | 账号凭据加密密钥，修改后无法解密已有数据 |
| `CDK_PEPPER` | 开发占位值 | CDK 和任务凭证摘要密钥，应与凭据密钥不同 |
其余运行参数均保存在数据库中，由管理后台“系统参数”页面维护。包括验活模式、超时、并发、代理与重试策略；CDK 补发窗口与公开地址；导入文件大小和数量限制；任务日志、账号、耗尽 CDK 及导出文件的自动清理时间。账号和耗尽 CDK 的清理参数设为 `0` 可关闭对应自动删除。

环境文件只保留容器端口、镜像、数据库地址和启动所需的认证/加密密钥；完整示例见 [.env.example](.env.example)。

## 账号导入

支持以下文件类型：

- `JSON`：单个对象、对象数组或包含账号数组的常见导出结构。
- `CSV`：使用表头识别账号与凭据字段。
- `TXT`：每行使用 `email----password----refresh_token` 格式。
- `ZIP`：批量读取包内的 JSON、CSV 和 TXT 文件；不允许嵌套 ZIP。

CPA JSON 会识别顶层的 `password` 和 `2fa` 字段；Sub2API JSON 会识别 `accounts[].notes` JSON 字符串中的 `mailbox.password` 和 `2fa`。这两种来源的账号导出时会继续同时生成兼容的 CPA 与 Sub2API 文件，并按各自格式写回字段；未带来源格式的历史账号保持原有导出行为。

每条账号至少需要 `email` 或 `account_id`，并至少包含 `access_token` 或 `refresh_token`。重复账号可以选择跳过、补充空字段或替换已有凭据。

## JSON 交付结构

使用 JSON 格式的 CDK 兑换成功后，下载文件名类似：

```text
accounts_20260801_153045_<redemption-task-id>.zip
```

压缩包结构：

```text
accounts_20260801_153045_<redemption-task-id>.zip
├── cpa/
│   └── user@example.com.json
├── sub2api/
│   └── user@example.com_sub2api.json
└── accounts_email_password_2fa_20260801_153045.txt
```

管理后台选中导出和 JSON 兑换导出都会在 ZIP 根目录附带账号清单，文件名中的时间和 ZIP 内文件的修改时间均采用东八区。TXT 使用 UTF-8 编码，无表头，每行一条账号，格式为 `email----password----2fa`。缺失的密码或 2FA 保留为空。清单仅包含本次导出的账号，多 CDK 的 JSON 账号合并到同一个清单中。CSV、TXT 格式的 CDK 仍按配置的字段导出。

重新导入完整 ZIP 时会自动跳过这份清单，避免将 2FA 误识别为 Refresh Token。清单本身不含令牌，不支持单独作为账号导入文件；TXT 导入仍使用上文的 `email----password----refresh_token` 格式。已落盘的历史兑换文件和补发复用文件保持原样，新生成的 ZIP 才会包含清单。

原始下载链接只能成功使用一次。若 CDK 已成功兑换，在管理后台“系统参数”的补发窗口内再次提交同一 CDK，系统会直接复用首次兑换任务已经落盘的文件，不会重新打包、验活、分配账号或扣减额度；每次补发仍使用新的单次下载链接。窗口结束后，公开页面不再支持补发，管理员可在账号池中按关联关系二次导出。已交付文件包含敏感凭据，请在受控环境中保存和传输。

## 验活行为

完整调用链、旧冷却提示来源和迁移核对见 [Token 验证迁移说明](docs/token-validation.md)。

系统当前不执行定时全量验活：

- 导入账号时，可以选择立即预验活。
- 用户兑换时，系统会从可用和已隔离账号中选择候选并实时验活；隔离只表示上次验活暂无法确认，有效账号可以恢复为可用，失效账号不会交付并会继续从库存补位。
- 导入预验活、管理后台批量验活和公开兑换会按“并发验活数量”并行处理多个账号；单个账号内部的多阶段请求和重试仍按顺序执行。
- `remote` 模式采用 codex-manager 的完整验活链路：OAuth `userinfo → conversation/init → accounts/check`。使用 curl_cffi 当前支持的最新 Chrome 指纹及匹配的 Windows User-Agent、设备 Cookie 和请求头，每个请求超时 30 秒；临时失败时新建会话重跑完整链路，最多三次，间隔 0.25、0.75 秒，没有跨账号的全局冷却。
- 始终先检测当前 Access Token，仅明确失效或缺失时才尝试 Refresh Token，并完整复检新 AT。AT 检测、RT 刷新及复检共用本轮选定的出口；OAuth 客户端优先取账号导入元数据，Platform 客户端不发送 redirect_uri。
- 临时无法确认时保留账号原状态，刷新后即使复检失败也保存已轮换的加密凭据；兑换不会交付本轮未通过验活的账号，也不会在同一轮反复检测同一个候选。
- RT 刷新沿用 manager 的 Token 字段补全逻辑（账号/工作区、JWT 元数据及兼容 ID Token），凭据统一写入加密列，附加元数据移除明文凭据。兼容 ID Token 只用于下游字段解析。任务详情区分当前 AT 与刷新后 AT 的结果，并单独统计 RT 恢复数量；批量并发默认 10、最多 50，可由单次验活请求覆盖。
- 与 codex-manager 相同，账号验活不请求 Sentinel，Sentinel 属于注册/登录流程。相同请求流程仍可能因出口、账号或上游策略遇到 Cloudflare、429；诊断保留响应阶段、状态码和 CF 请求标识。旧版探测模式、自定义指纹、重试及全局冷却参数不再生效。
- 管理后台“系统参数”中的结构检查模式只适合本地开发和自动化测试，不应作为生产验活模式。

## 从源码开发

### 环境要求

- Python 3.11 或更高版本
- [uv](https://docs.astral.sh/uv/)
- Node.js `^20.19.0` 或 `>=22.12.0`
- npm

项目默认将 Python 环境放在仓库外的 `../venv`，也可以通过环境变量覆盖：

```bash
UV_PROJECT_ENVIRONMENT=/path/to/venv make sync
make frontend-install
make test
make check
make frontend-build
```

应用运行统一使用 Docker Compose。修改代码后，本地重建镜像并重启服务：

```bash
make docker-rebuild
```

等价命令：

```bash
bash build.sh
docker compose up -d --force-recreate --remove-orphans
```

`build.sh` 默认生成当天的 `YYYYMMDD` 标签和 `latest` 标签并加载到本地 Docker，不会推送镜像。

维护者发布多架构镜像时使用：

```bash
bash build.sh -push
```

该命令构建并推送 `linux/amd64` 与 `linux/arm64`。补发历史版本且不更新 `latest` 时使用：

```bash
bash build.sh -tag YYYYMMDD -push -nolatest
```

## 项目结构

```text
app/                 FastAPI 路由、模型和业务服务
frontend/            Vue 3 管理后台与公开提取页
tests/               后端自动化测试
Dockerfile           前端与后端多阶段镜像构建
docker-compose.yml   容器运行配置
build.sh             本地与多架构镜像构建脚本
```

## 安全与备份

- 不要提交 `.env`、`data/`、账号导入文件或兑换下载包。
- 首次生产部署必须替换所有开发占位密码和密钥。
- `CREDENTIAL_SECRET` 和 `CDK_PEPPER` 应分别生成并长期保存；随意修改会导致已有凭据或 CDK 无法继续使用。
- 建议通过反向代理启用 HTTPS，并限制管理后台和 API 文档的访问范围。
- `./data` 包含业务数据库。升级前应停止服务并备份整个目录。
- 为兼容 Linux 绑定挂载目录，容器默认以镜像默认用户运行；对隔离要求较高的环境建议配合 rootless Docker 或额外的容器运行策略。

## 许可证

本项目使用 [MIT License](LICENSE) 开源协议。
