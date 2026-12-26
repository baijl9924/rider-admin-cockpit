# Rider Admin Cockpit — 骑手招聘 Agent 化信息收集平台 · 任务 4/5：管理驾驶舱与配置后台

[![Python 3.12](https://img.shields.io/badge/python-3.12-blue.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.168-009688.svg)](https://fastapi.tiangolo.com/)
[![React 18 + Ant Design 5](https://img.shields.io/badge/React%2018-Ant%20Design%205-1677ff.svg)](https://ant.design/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

面向「骑手招聘 Agent 化信息收集平台」的可运行、生产级 **管理驾驶舱与配置后台（任务 4/5）**，严格遵循 **「共用接口契约 v1」** 与全部 8 项验收标准（AC #0–#7）。

- 与同项目已交付模块 **任务 5/5（[`rider-privacy-vault`](https://github.com/baijl9924/rider-privacy-vault)）**、**任务 1/5（[`rider-recruiting-agent`](https://github.com/baijl9924/rider-recruiting-agent)）** 共享同一套 JWT RBAC 载荷、错误信封 `{code, message}`、HMAC-SHA256 Outbox/Webhook 签名协议与配置同步契约。
- **许可与安全合规**：35 个 Python 依赖 + 139 个前端依赖均为 MIT / Apache-2.0 / BSD / PSF / PostgreSQL 许可，**0 GPL / AGPL / LGPL 依赖**，**0 已知 OSV CVE 漏洞**；全仓 100% 合成数据，零真实个人信息。

---

## 核心模块一览

| 模块 | 实现位置 | 关键能力 |
|---|---|---|
| **1. 指标与聚合服务（强制零 PII）** | `app/services/metrics_service.py`, `app/api/cockpit.py`, `app/middleware/zero_pii.py`, `scripts/sql/verify_core_metrics.sql` | 计算 **7 大核心指标**（进线、AI 接待率、报名完整率、AI 首响均值与 Nearest-Rank P95、预约到面率、转人工率、入职人数/转化率）；支持按 `渠道 / 城市 / 站点 / 日期` 任意组合筛选；SQLite 与 PostgreSQL 16 结果 **100% 精确一致**；三层零 PII 护栏（纯聚合 SQL + Pydantic `extra="forbid"` + 运行时 `ZeroPIIResponseGuardMiddleware` 递归扫描键名与手机号/身份证/掩码姓名/保险箱令牌正则，并附 `X-Zero-PII-Verified: true` 响应头）。 |
| **2. 管理驾驶舱 PC 页面（React + Ant Design）** | `frontend/src/components/CockpitDashboard.tsx`, `frontend/src/components/EChartBox.tsx` | 全局 4 维筛选条（渠道/城市/站点/日期+粒度）、7 张核心 KPI 卡、**招聘漏斗图**（进线→完报→预约→到面→入职）、**会话并发曲线对照设计容量红虚线**、**渠道效果对比表**、**站点名额缺口表**、**AI 质检摘要**（抽检数、违规数、违规分类分布图、知识缺口 TOP 榜）。支持身份切换器现场演示 RBAC 范围隔离与双人复核。 |
| **3. 配置后台 + 强制双人复核发布与回滚** | `app/services/config_service.py`, `app/api/config_center.py`, `frontend/src/components/ConfigCenter.tsx`, `frontend/src/components/ReviewAndSyncCenter.tsx` | 覆盖全 5 大配置域：**采集字段**（必填/选填、L1–L3 分级、大模型可见性、保留期）、**对话流程节点**（开关/顺序、`end_minor` 未成年人终止分支）、**政策知识库**（按城市/版本管理与 Markdown/JSON 上传）、**站点与名额**（经纬度、`open_quota`、`design_capacity`）、**账号与角色**（5 类 RBAC 角色对齐任务 5）。强制执行 **草稿 → 提审 → 第二人复核（`reviewer_id != author_id`，自批返回 `403 SELF_REVIEW_FORBIDDEN`）→ 发布**；提供结构化字段级差异对比（`added / removed / modified`）与一键回滚。 |
| **4. 任务 1 契约导出与签名 Outbox Webhook** | `app/services/config_service.py`, `app/services/outbox_service.py`, `app/api/webhooks.py` | 导出给任务 1 的配置 JSON（`GET /api/v1/config/export/task1`）与每次发布/回滚触发的 **HMAC-SHA256 签名 Webhook** 中，所有「大模型可见 = 否」的字段均显式标记 `llm_visible: false`、`send_to_llm: false`、`forbid_llm: true`、`llm_policy: "FORBID_LLM"` 并写入 `llm_guardrails.forbidden_llm_fields`；内置 Mock 任务 1 接收器实时验签并落库回执。 |
| **5. 带水印 CSV / Excel 导出与审计台账** | `app/services/export_service.py`, `app/api/exports.py`, `frontend/src/components/ExportAuditCenter.tsx` | 支持汇总报表导出 **CSV（UTF-8 BOM + `# WATERMARK` 元数据头）** 与 **Excel `.xlsx`（MIT 许可 `openpyxl`：每页首行高亮水印横幅 + 打印页眉页脚水印 + 工作簿元数据属性 + 独立 `Watermark_Audit` 审计工作表）**；导出前强制过零 PII 扫描，每次导出写入不可篡改的 `export_audit_logs` 台账并记录 SHA-256 摘要。 |
| **6. 合成数据生成与 SQL 校验套件** | `scripts/generate_synthetic_events.py`, `scripts/verify_metrics_sql.py`, `scripts/sql/verify_core_metrics.sql` | 确定性脚本秒级生成 **≥12,500 条招聘事件 + ~960 条 AI 质检事件（总计 13,465 条，零真实 PII）**；独立 SQL 校验脚本在全局与多维筛选切片下验证驾驶舱 7 项指标与裸 SQL 100% 一致。 |

---

## 一键启动（Quick Start）

### 方式 A：Docker Compose 一键启动（PostgreSQL 16 + pgvector + Redis 7.2 + Python 3.12 + React/Ant Design）

```bash
cp .env.example .env
docker compose up --build -d

# 服务启动时若数据库为空将自动生成 12,507 条合成事件 + 958 条质检事件
curl http://127.0.0.1:8000/healthz
```

浏览器直接访问：
- **管理驾驶舱 & 配置后台 PC UI**：`http://127.0.0.1:8000/`
- **OpenAPI 3.1 交互文档**：`http://127.0.0.1:8000/docs`

### 方式 B：本地零外部数据库快速启动（SQLite + 内置前端静态资源）

```bash
# 1. 安装后端依赖（Python 3.11+ / 3.12）
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 2. 生成 ≥12,500 条合成事件（~1.5s）
python scripts/generate_synthetic_events.py --target-events 12500 --seed 20261226

# 3. 构建 React + Ant Design 前端（可选；若只启动 API 可跳过，开发模式可用 npm run dev）
cd frontend && npm install && npm run build && cd ..

# 4. 启动服务（同时提供 /api/v1 接口与 PC 驾驶舱页面）
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

---

## 一条命令全绿验证（Automated Verification）

```bash
# 运行全部 54 个自动化单元测试、契约测试、Zero-PII 响应体扫描、双人复核与水印导出测试
pytest

# 或执行完整 5 步一键验收流水线（单测 + 12,507 事件生成 + SQL 精确一致性校验 + OpenAPI 导出 + 许可/CVE 审计）
./scripts/verify_all.sh

# 对运行中的服务执行端到端 HTTP 冒烟测试
python scripts/smoke_test_live.py --base-url http://127.0.0.1:8000
```

完整可复现验收记录（含每条命令、输入参数、期望输出与实测输出）见 **[VERIFICATION.md](VERIFICATION.md)**。

---

## API 路由清单（前缀 `/api/v1`，统一错误体 `{code, message}`）

- **认证与演示身份（Mock 任务 5 RBAC）**：`GET /api/v1/auth/demo-accounts`、`POST /api/v1/auth/staff/token`、`GET /api/v1/auth/me`
- **管理驾驶舱聚合接口（强制 Zero-PII 护栏）**：
  - `GET /api/v1/cockpit/overview`（一次返回全部 7 指标 + 5 业务模块 + 筛选项）
  - `GET /api/v1/cockpit/kpis`、`GET /api/v1/cockpit/funnel`、`GET /api/v1/cockpit/channels`、`GET /api/v1/cockpit/stations`、`GET /api/v1/cockpit/concurrency`、`GET /api/v1/cockpit/qa-summary`、`GET /api/v1/cockpit/filters`
- **配置中心与双人复核发布**：
  - `GET /api/v1/config/{domain}/published`、`GET /api/v1/config/{domain}/revisions`、`GET /api/v1/config/revisions`
  - `POST /api/v1/config/{domain}/drafts`、`POST /api/v1/config/revisions/{id}/submit`、`POST /api/v1/config/revisions/{id}/review`
  - `GET /api/v1/config/{domain}/diff`、`POST /api/v1/config/{domain}/rollback`、`POST /api/v1/config/policy-kb/upload`
  - `GET /api/v1/config/export/task1`（任务 1 契约导出 JSON，显式标注 `FORBID_LLM` 字段）
- **带水印报表导出与审计**：`POST /api/v1/exports/generate`、`GET /api/v1/exports/records`
- **Outbox 签名通知与契约事件接入**：`POST /api/v1/webhooks/subscriptions`、`GET /api/v1/webhooks/subscriptions`、`GET /api/v1/webhooks/outbox`、`POST /api/v1/webhooks/dispatch`、`GET /api/v1/webhooks/mock-task1/deliveries`、`POST /api/v1/webhooks/ingest`

完整 OpenAPI 3.1.0 规范文件见 **[docs/openapi.json](docs/openapi.json)**（29 个接口路径）。

---

## 明确不含（与其它任务边界）

- 候选人明细列表与单人详情页（任务 3 负责，本服务聚合接口硬性禁止返回个体信息）
- 招聘对话引擎与多轮 Agent 编排实现（任务 1 负责，本服务通过契约 JSON 与签名 Webhook 向任务 1 推送生效配置）

---

## 开源组件许可清单

- **后端**：FastAPI (MIT), Uvicorn (BSD-3-Clause), Pydantic (MIT), SQLAlchemy (MIT), aiosqlite (MIT), asyncpg (Apache-2.0), PyJWT (MIT), redis-py (MIT), httpx (BSD-3-Clause), openpyxl (MIT), python-multipart (Apache-2.0), pytest (MIT)
- **前端**：React 18 (MIT), Ant Design 5 (MIT), @ant-design/icons (MIT), Apache ECharts 5 (Apache-2.0), dayjs (MIT), TypeScript (Apache-2.0), Vite (MIT)
- **基础设施**：PostgreSQL 16 + pgvector (PostgreSQL License), Redis 7.2-alpine (BSD-3-Clause)
