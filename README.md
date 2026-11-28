# 会展布展协作平台

策展人、设计师和施工团队共同编排展位布局、展品运输与搭建进度，按同一版执行方案完成布展交付。

这是一个前后端分离的管理平台：前端 Vue 3 + Vite + TypeScript，后端 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/views/MaterialLedgerView.vue 可领/暂借/报损三栏用料台账
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   ├── app/services/material_ledger.py 用料余量台账（可领/暂借/报损）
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
| 场馆规划 | `venue` | 场馆 | 场馆名称、可用面积、层高限制 |
| 展位编排 | `booth` | 展位 | 展位编号、面积尺寸、开口方向 |
| 参展商管理 | `exhibitor` | 参展商 | 企业名称、展品类别、联系人 |
| 方案设计 | `design` | 设计方案 | 设计风格、结构材料、搭建高度 |
| 搭建物料 | `material` | 物料 | 物料名称、规格型号、配额数量 |
| 展品运输 | `transport` | 运输单 | 展品名称、运输方式、预计到达 |
| 搭建进度 | `construction` | 进度节点 | 节点名称、计划日期、完成日期 |
| 用电配置 | `electrical` | 用电回路 | 回路编号、额定功率、所属展位 |
| 安全巡检 | `safety` | 巡检记录 | 检查点位、隐患等级、整改措施 |
| 灯光编排 | `lighting` | 灯光方案 | 灯位坐标、色温设定、光束角度 |
| 影音布置 | `audio_visual` | 影音设备 | 设备型号、安装位置、信号线路 |
| 家具配置 | `furniture` | 家具方案 | 家具类型、摆放位置、数量需求 |
| 导视系统 | `signage` | 导视牌 | 指示内容、安装点位、尺寸规格 |
| 验收清单 | `checklist` | 验收项 | 验收条目、验收标准、负责班组 |
| 变更指令 | `change_order` | 变更单 | 变更内容、影响展位、施工班组 |
| 布展排期 | `schedule` | 排期计划 | 活动名称、布展起始、撤展截止 |
| 交场确认 | `handover` | 交场单 | 交出班组、接收人员、遗留事项 |
| 突发事件 | `incident` | 事件记录 | 事件类型、发生位置、处置班组 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 每个模块仍保留独立`backend/app/services/<模块>.py`；纯前端保留
  `frontend/src/domain/<模块>.ts`，用于承载真实业务差异并维持36题位容量。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 搭建用料余量台账

物料登记里的「配额数量」只是登记上限，现场能不能领要看台账：

```text
可领余量 = 配额数量 - 已领用 - 暂借（借出未结清） - 报损
```

- 前端页面：`/material-ledger`（`frontend/src/views/MaterialLedgerView.vue`），
  按「可领 / 暂借 / 报损」三栏展示，并可核对施工节点的领用门禁。
- 领域逻辑：`backend/app/services/material_ledger.py`；接口在
  `backend/app/routers/material_routes.py`，前缀 `/api/material-ledger`。
- 台账流水表（`material_borrow`、`material_count_receipt`、`material_request`、
  `material_damage`）是内部表，不计入概览的业务模块数量。

主要接口：

| 接口 | 说明 |
| --- | --- |
| `GET /api/material-ledger/booth/{展位}` | 展位三栏台账与借入借出明细 |
| `GET /api/material-ledger/borrows/{id}/settlement` | 原借用结清数（归还、报损、未结清） |
| `POST /api/material-ledger/borrows/{id}/receipts` | 提交清点回执，同一回执号只入账一次 |
| `GET /api/material-ledger/requests/{id}/eligibility` | 领用资格（可领余量扣除同规格其他待批申请） |
| `POST /api/material-ledger/requests/{id}/issue` | 给施工班组办理开工用料 |
| `GET /api/material-ledger/nodes?booth_no=` | 施工节点的三栏余量与领用门禁 |
| `GET /api/material-ledger/verify/{展位}` | 重复回执后同时核对库存台账与施工节点 |

规则要点：

1. 每笔借用归还只在清点回执首次提交时入账一次，重复提交按回执号幂等忽略，
   不会二次扣减或释放余量。
2. 报损（含清点时补报的变形构件）计入报损栏，永久退出可领余量，不再发放。
3. 跨展位借用必须同时登记移交人与接收人。
4. 搭建进度节点只有收到覆盖节点用料的有效领用（已确认且数量足够）才能推进，
   没有有效领用的节点会被「更新进度」拒绝。

领域：应用开发
子方向：web前端/全栈开发
