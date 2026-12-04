# 地质灾害隐患点管理系统

地质工程师、监测员和应急指挥员共同管理地质灾害隐患点巡查监测，记录变形数据和触发因素，核验预警等级后启动应急响应方案。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 隐患点登记 | `hazard_point` | 隐患点 | 隐患点编号、灾害类型、地理位置 |
| 监测设备 | `monitor_device` | 仪器档案 | 设备编号、设备类型、安装位置 |
| 位移监测 | `displacement_data` | 位移数据 | 关联设备、水平位移、垂直位移 |
| 降雨记录 | `rainfall_record` | 降雨数据 | 监测站点、小时雨量、日累计雨量 |
| 巡查路线 | `patrol_route` | 巡查方案 | 路线名称、途经隐患点、巡查周期 |
| 现场检查 | `site_inspect` | 检查记录 | 检查隐患点、检查项目、检查结果 |
| 应急方案 | `emergency_plan` | 应急预案 | 方案名称、适用灾种、响应级别 |
| 疏散演练 | `evacuation_drill` | 演练记录 | 演练方案、演练区域、参与人数 |
| 预警发布 | `early_warning` | 预警信息 | 预警编号、隐患点、预警等级 |
| 避让搬迁 | `relocate_record` | 搬迁档案 | 隐患点、受威胁户数、受威胁人数 |
| 地质调查 | `geology_survey` | 调查报告 | 调查区域、地层岩性、构造特征 |
| 专家评审 | `expert_review` | 评审意见 | 评审项目、评审专家、评审意见 |
| 工程治理 | `engineering_treat` | 治理工程 | 关联隐患点、工程类型、承建单位 |
| 资金拨付 | `fund_allocate` | 资金台账 | 项目名称、资金来源、申请金额 |
| 银行来款 | `bank_receipt` | 银行来款记录 | 原金额文本、币种、银行凭证号、银行入账日期、归属账期 |
| 金额换版对照 | `amount_migration` | 工程金额换版对照单 | 旧账已办金额、待核金额、重复同款、实际可用金额 |
| 无人机巡查 | `drone_survey` | 航拍任务 | 任务区域、飞行路线、拍摄分辨率 |
| 卫星InSAR | `satellite_insar` | 形变分析 | 分析区域、数据源、形变速率 |
| 科普宣传 | `public_education` | 宣传活动 | 活动主题、宣传形式、受众群体 |
| 值班安排 | `duty_schedule` | 值班记录 | 值班人员、值班时段、值班区域 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 金额账换版（AM-735）

工程资金金额存量在换版时同时保存**原币种、原 CSV 金额文本和可核验金额**，旧工作台
（`fund_allocate`）继续按原字段查询，工程治理通过「工程金额换版对照单」确认实际可用金额。

- `bank_receipt`（银行来款）：每条记录保留原金额文本、原订单号、银行凭证号，并拆分金额数值与币种；
  单位无法证明的款项保持「待核」，旧期补记按银行实际入账日期推导归属账期；
  同一银行凭证号的同笔实到新旧格式只计一次，重复同款不能再次确认或核销。
- `amount_migration`（工程金额换版对照单）：实际可用金额 = 旧账已办金额 + 已确认、单位可证、
  非重复的银行来款；待核项与重复同款不进入核销依据，并给出核销凭证号清单与历史补记日期。
- 版本（`legacy`/`am735`）持久化在 `config` 表，切换、回切与待核状态重启后读回，
  待核金额不会因回切误写进实到。

专用接口（固定路径，先于 `/{module}` 动态路由注册）：

| 接口 | 说明 |
| --- | --- |
| `GET/POST /api/amount-ledger/version` | 读取或切换/回切金额账版本 |
| `GET /api/amount-ledger/sheet` | 工程金额换版对照单（可按 `project` 过滤） |
| `POST /api/amount-ledger/sheet/{id}/backfill` | 按银行入账日期补记对照单 |
| `GET /api/amount-ledger/receipts/{id}` | 到账详情，显示原值、币种、归期 |
| `GET /api/amount-ledger/settlements` | 工程结算列表，关联同一银行来款 |

前端「金额换版工作台」（`/amount-ledger`）展示版本切换、对照单、到账详情与工程结算列表；
「银行来款」「金额换版对照」仍可在通用工作台按模块登记与执行动作。
