# 墨污 · 古董钢笔笔囊出墨斑迹凝集排检

墨岸修复台接收同批九支钢笔，登记笔囊年代和墨液来源。旧手工做法按颜色分组，可能把不同年代笔囊混洗、仍有敞口旧墨上架，也容易把一次失败的快洗误记为已交接。系统保存实物序号与封袋，把斑迹分组与材料兼容规则合并，监督逐位置复测后释放工作台。演示数据均为合成数据。

| 角色 | 能力 |
|---|---|
| operator | 录笔、光学斑、旧墨封条，运行聚类，编排水洗架并登记复测 |
| admin | 审计与独立交接签发 |
| viewer | 查接修、模型分组和架位证据 |

## 一班剧本

1. 09:00 查看 `INKBANK-B4` 接修记录与古式 `BENCH-V` 架位。
2. 09:08 按台架传感器抄 `INKLOG-01.csv` 和 `INKLOG-02.csv`，两点墨密约 0.35、0.32。
3. 09:15 核查旧墨封袋。未封的 `PEN-05` 需要隔离处理。
4. 09:20 估计两组墨斑，较窄渗透组有多个年代和墨源。
5. 09:25 按实际兼容性只编同年代同墨源的 `SPOT-01`、`SPOT-02` 至古式架。
6. 09:34 架位一编号样卡仍有 0.16 的墨密，登记复洗。
7. 09:42 两孔量到 0.03、0.04 且均通过，主管独立签交接。
8. 09:45 签发释放古式工作台，接下一批。

## 运行

```sh
cp .env.example .env
docker compose config --quiet
docker compose up -d --build --wait
docker compose exec -T backend python -m scripts.seed_demo
```

用 `docker compose port gateway 80` 找网关，`GET /health` 健康检查，`GET /openapi.json` 为契约。 `POST /auth/login` 接收 `username`、`password`。后续带 Bearer Token。默认账号 `admin`、`operator`、`viewer`，依次使用 `admin-wangxu-demo`、`operator-wangxu-demo`、`viewer-wangxu-demo`。

`GET /repair-intake` 查实物和封袋，`POST /blot-cluster-jobs` 计算待排组，`GET /jobs/{id}` 查任务。通过 `/rinse-batches` 指定样斑和台架，用 `/rinse-batches/{code}/members/{speckle}/specimens` 复验，主管在 `/rinse-batches/{code}/handoff` 签交接。

## 古式架逐位交接与后补

古式 `BENCH-V` 为四孔架。复测后部分架位返洗、部分已清时，不必整批等待：已清架位由主管逐位签交，空位再放入同年代、同水性且已封袋的后补笔。架位台账（迁移 `040` 的 `rack_occupancies` / `rack_position_handoffs`）按“架位 + 占用世代”留痕，复测卡始终绑定实物斑迹。

| 接口 | 角色 | 说明 |
|---|---|---|
| `GET /racks/{bench}`（别名 `/rack-slots/{bench}`、`/benches/{bench}/rack`、`/racks/{bench}/positions`） | 任意登录 | 架位回读：`positions` 逐位状态与历史，`handed_over` 已交接、`rewash` 返洗、`backfill` 后补、`cleared` 已清待签，成员带最新 `result` 复测结论与签交记录；`rack` 为当前在架逐位行 |
| `GET /rinse-batches/{code}/rack`（别名 `/rack-positions`、`/positions`、`/slot-ledger`） | 任意登录 | 按批次所在台架回读同一台账；`GET /rinse-batches/{code}` 的 `rack_ledger` 字段也含该视图 |
| `POST /rinse-batches/{code}/positions/{position}/handoff`（别名 `/sign`、`/sign-off`；台架级 `/racks/{bench}/positions/{position}/handoff`） | admin | 仅当该位当前占用笔最新样卡为 `clear` 且签发人不同于批次录入人时，签交该占用世代并释放架位；返洗位返回 409 |
| `POST /rinse-batches/{code}/positions/{position}/backfill`（别名 `/replenish`、`/occupy`、`/replace`；台架级同名路径） | operator/admin | 向已签交释放的空位补入后补笔；请求体 `{"speckle": "SPOT-.."}` 或 `{"pen": "PEN-.."}`。强制封袋、年代匹配台架、墨族与原批次同水性，且该笔未在任何架位/批次；返洗位仍被占用时 409，不得换位或顶替 |
| `POST /rinse-batches/{code}/positions/{position}/cards`（别名 `/specimens`；台架级同名路径） | operator/admin | 架位复测卡，体同样卡 `card_ref`/`residual_density`，可带 `speckle` 指定该位某一世代的占位笔；缺省记当前在架笔。阈值仍为原斑四分之一与 0.08 取严 |

关键不变量：

- 返洗两支保留原 `rack_position` 与全部原复测、签交记录；系统没有任何移动或顶替在架返洗笔的路径。
- 每次放笔生成一条占用世代；同一架位同一时刻至多一条 `occupied`（部分唯一索引 + 行锁），签交后才允许后补。
- 卡片按 `rinse_specimens.speckle → ink_speckles → repair_pens` 身份绑定；晚到的旧卡显式带旧斑迹时仍记在旧笔名下，绝不会因架位已易主而串到后补笔。同一架位并发提交两张卡（旧世代/新世代各一）在批次行锁与斑迹绑定下各认各的占位笔；并发补位只有一笔成功。
- 整批 `/handoff` 仍要求全部原成员 clear，签发后把该批剩余在架世代一并置为 `handed_over` 并释放台架，下一批可在同架位开启新世代，历史世代完整保留。

| 组件 | 职责 |
|---|---|
| Python 3.12 / FastAPI | 接修、隔离、编排和验收 |
| NumPy / scikit-learn | 周期色角、标准缩放、Ward 聚类 |
| PostgreSQL | 封袋、笔囊、实物和交接 |
| Redis | worker 心跳 |
| Nginx | API 网关 |
| Docker Compose | 五服务部署和健康检查 |

`.env.example` 保存三端口、数据库和令牌配置。初次自动 seed 可覆盖 `DEMO_ADMIN_PASSWORD`、`DEMO_OPERATOR_PASSWORD`、`DEMO_VIEWER_PASSWORD`，`SEED_DEMO=false` 禁用。进入 `backend/` 安装 `requirements.txt`，配置 `DATABASE_URL`、`REDIS_URL`、`JWT_SECRET`、`PROJECT_ID` 后启动 `uvicorn main:app` 和 `python -m core.queue_worker`。

## 分组

墨密、色角正余弦、渗透宽度和轮廓长标准化后，使用 Ward 凝聚聚类拟合待洗样斑。按组内中位渗透宽度赋稳定编号，记录训练 SHA-256 及最后合并距离。至少需要六件与足够差异；聚类只是编架条件。年代、墨类、封袋、台架容量独立检验。复测以原斑四分之一和 0.08 两者中较严的阈值判定。

`backend/domain/` 含接修、聚类、兼容和复测，`backend/migrations/` 定义实物状态。 `Era`、`InkFamily`、`WashResult` 定义于 `domain/contracts.py` 与迁移 010/030。MIT License，见 [LICENSE](LICENSE)。

## 目录结构

```text
├── backend/                        FastAPI 应用、业务处理和后台任务
│   ├── main.py                     应用入口，注册 API 路由并在启动时执行数据库迁移
│   ├── Dockerfile                  构建 API 和 worker 共用的 Python 镜像
│   ├── requirements.txt            Python 依赖清单
│   ├── core/                       运行配置、权限、数据库、审计与任务队列
│   │   ├── config.py               读取数据库、Redis 和应用运行配置
│   │   ├── auth_routes.py          登录和身份查询接口
│   │   ├── jobs.py                 后台任务入队与状态查询
│   │   └── queue_worker.py         从 PostgreSQL 取任务，执行后记录结果并更新 Redis 心跳
│   ├── domain/                     笔囊登记、墨迹聚类、清洗材料兼容和复测
│   │   ├── routes.py               业务 API 的路由入口
│   │   ├── speckle_scans.py        接收笔囊斑迹扫描的测量值
│   │   ├── residue_clustering.py   对残墨斑迹进行聚类
│   │   ├── rinse_compatibility.py  检查清洗与材料、残墨的兼容性
│   │   ├── bench_handoffs.py       核验复测证据并交接工位
│   │   ├── rack_positions.py       架位占用世代、逐位签交、合架补位与回读
│   │   ├── rack_routes.py          架位接口（回读、逐位交接、后补、架位卡）
│   │   ├── tasks.py                为 worker 注册本项目的异步任务
│   │   └── seed.py                 准备业务演示数据
│   ├── migrations/                 按编号执行的 PostgreSQL 迁移，覆盖接修登记、清洗批次、冲洗验收与架位台账
│   │   └── 001_core.sql            创建账号、审计事件和任务队列表
│   │   └── 040_rack_positions.sql  架位占用世代、架位签交与卡片斑迹外键
│   └── scripts/                    演示环境初始化命令
│       └── seed_demo.py            初始化演示账号并导入业务样例
├── gateway/                        Nginx 网关配置
│   └── default.conf                转发 HTTP 请求到 API，并限制登录频率
├── .env.example                    本地启动所需的环境变量示例
└── docker-compose.yml              编排网关、API、worker、PostgreSQL 与 Redis
```
