# 可复现验收与验证记录（VERIFICATION.md）

本文档记录「骑手招聘 Agent 化信息收集平台 · 任务 4/5：管理驾驶舱与配置后台（`rider-admin-cockpit`）」针对全部 8 项验收标准（AC #0–#7）的完整验证命令、输入参数、期望输出与实测结果，任意干净环境复跑均可获得一致结论。

---

## 验证环境

- OS: Linux x86_64
- Python: 3.11+ / Docker 镜像 `python:3.12-slim`
- Node.js: 22.23.5 / npm 10.9.9
- 数据库模式: 本地零外部依赖 SQLite (`aiosqlite`) 及 Docker Compose `pgvector/pgvector:pg16` + `redis:7.2-alpine`

---

## 逐项验收标准（AC #0–#7）验证矩阵

| AC | 验收要求 | 对应验证命令 / 测试文件 | 实测结论 |
|---|---|---|---|
| **AC #0** | 成果优先：带可运行源码仓库 + 启动说明 | `git ls-files`, `docker compose config --quiet`, `uvicorn app.main:app` | **PASS**（完整前后端源码 + `Dockerfile` + `docker-compose.yml` + 实测启动） |
| **AC #1** | 合成脚本生成 ≥1 万条事件，驾驶舱 7 个核心指标与仓内 SQL 校验脚本结果完全一致 | `python scripts/generate_synthetic_events.py --target-events 12500 --seed 20261226` + `python scripts/verify_metrics_sql.py` + `tests/test_metrics_and_sql_parity.py` | **PASS**（12,507 招聘事件 + 958 质检事件 = 13,465 条；6 个全局/多维切片 **6/6 EXACT_MATCH**） |
| **AC #2** | 聚合接口在任何参数下都不返回手机号、姓名等个人信息字段（自动化用例扫描响应体） | `tests/test_zero_pii_guardrail.py` + `app/middleware/zero_pii.py` | **PASS**（8 个聚合端点 × 7 组参数全量递归扫描 0 泄漏；模拟泄漏被中间件强制拦截返回 `500 PII_LEAK_BLOCKED`） |
| **AC #3** | 漏斗、渠道、站点、并发曲线、质检五块可按渠道 / 城市 / 站点 / 日期筛选 | `tests/test_metrics_and_sql_parity.py::test_all_five_cockpit_blocks_support_4d_filters` + Headless Chrome 实测 | **PASS**（7 组单维/组合筛选全覆盖，动态容量线随城市/站点筛选实时联动） |
| **AC #4** | 配置修改必须经第二人复核才能发布；可查看版本差异并一键回滚 | `tests/test_config_dual_review_and_rollback.py` + `tests/test_edge_cases_and_contracts.py` | **PASS**（自批返回 `403 SELF_REVIEW_FORBIDDEN`；第二人批准发布；差异对比精准输出 `added/removed/modified`；一键回滚恢复目标版本并拒绝回滚未审草稿） |
| **AC #5** | 「大模型可见 = 否」的字段，在导出给任务 1 的配置 JSON 中被标记为禁止送模型（契约测试） | `tests/test_task1_contract_and_webhooks.py` | **PASS**（默认及动态修改 `llm_visible=false` 后，导出 JSON 与 HMAC-SHA256 签名 Webhook 均标注 `forbid_llm: true`, `send_to_llm: false`, `llm_policy: "FORBID_LLM"` 并列入 `forbidden_llm_fields`） |
| **AC #6** | 导出文件带水印并写入导出记录 | `tests/test_watermarked_exports.py` + `tests/test_edge_cases_and_contracts.py` | **PASS**（CSV 带 `# WATERMARK` 头；Excel `.xlsx` 带逐页首行横幅水印、打印页眉页脚水印、文档属性及 `Watermark_Audit` 工作表；全量写入 `export_audit_logs` 并核对 SHA-256） |
| **AC #7** | 单元测试一条命令全绿；附验证记录 | `pytest`（54 项全绿） + `./scripts/verify_all.sh` | **PASS**（**54 passed, 0 failed, 0 warnings**） |

---

## 可复现命令与实测记录

### 1. 一条命令全绿单测与契约测试

**命令：**
```bash
pytest -v
```
**期望输出：** 所有测试项 `PASSED`，退出码 `0`。  
**实测输出：** `54 passed in ~23s`（覆盖 AC #1–#7 及 Auth/RBAC/OpenAPI/Webhook 验签）。

### 2. 合成数据生成（≥12,500 事件）与独立 SQL 一致性校验（AC #1）

**命令：**
```bash
python scripts/generate_synthetic_events.py --target-events 12500 --seed 20261226
python scripts/verify_metrics_sql.py
```
**输入：** `target_events=12500, seed=20261226, days=14`，校验查询 `scripts/sql/verify_core_metrics.sql`。  
**实测输出摘要：**
- 合成数据耗时：`~1.46s`，生成 `2,412` 名合成候选人、`12,507` 条招聘事件、`958` 条 AI 质检事件（总计 `13,465` 条，100% 零真实 PII）。
- 6 个切片（`global_all`, `channel_douyin`, `city_shanghai`, `station_pudong`, `date_window`, `combined_4d`）7 项核心指标 API 与独立 SQL **全部 `EXACT_MATCH`**：
  - `global_all`（12,507 条事件）：进线 `2,412` | AI 接待率 `94.32%` | 报名完整率 `72.84%` | AI 首响均值 `1021.61 ms` / P95 `2442.0 ms` | 预约到面率 `76.99%` | 转人工率 `12.00%` | 入职 `601` 人。

### 3. React + Ant Design 前端构建与 Headless Chrome 实测

**命令：**
```bash
cd frontend && npm run build
```
**实测输出：** `tsc -b && vite build` 零 TypeScript 报错，生成 `frontend/dist/index.html` 与 `frontend/dist/assets/*`。

**Headless Chrome 端到端渲染验证（1440×1080，连接运行中的 `uvicorn` 与 12,507 条合成事件库）：**
- 页面标题：`管理驾驶舱 · 实时汇总分析 | 骑手招聘 Agent 管理平台`
- 渲染核心 KPI 卡：`7` 张
- 渲染 Apache ECharts 图表画布：`3` 个（招聘漏斗、会话并发曲线与设计容量红虚线、AI 质检违规分布）
- 浏览器 `console.error`：**0**
- 未捕获页面异常 `pageerror`：**0**
- 失败 HTTP 请求（状态码 ≥400）：**0**
- 人工视觉检查 5 张完整页面截图（驾驶舱顶部、渠道/站点/质检区、配置后台、双人复核与任务 1 同步、水印导出审计台账），布局清晰无截断。

### 4. 实时 HTTP 端到端冒烟验证

**命令：**
```bash
uvicorn app.main:app --host 127.0.0.1 --port 8000
python scripts/smoke_test_live.py --base-url http://127.0.0.1:8000
```
**实测输出：** `SMOKE_PASS`（验证 `/healthz`、`/` SPA、JWT 签发、Zero-PII 头、`FORBID_LLM` 契约字段、带水印 Excel 字节校验及导出审计台账）。

### 5. 依赖许可（零 GPL/AGPL）与 OSV CVE 漏洞审计

**命令：**
```bash
python scripts/audit_dependencies.py
```
**实测输出：**
```json
{
  "python_packages_checked": 35,
  "node_packages_checked": 139,
  "license_violations": [],
  "osv_vulnerabilities": [],
  "status": "PASS"
}
```

### 6. OpenAPI 3.1 导出与 Docker Compose 校验

**命令：**
```bash
python scripts/export_openapi.py
docker compose config --quiet
```
**实测输出：** 导出 OpenAPI `3.1.0`（29 个 `/api/v1` 路径）至 `docs/openapi.json`；`docker-compose.yml` 语法与依赖健康检查配置校验通过。
