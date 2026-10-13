# AGENTS.md

## Git 工作流（必须遵守）

- 本仓库托管在 gitee：https://gitee.com/risetto/yuqingfenxi.git ，远程名为 `origin` ，主分支为 `main` 。
- 全局 git 身份已配置：`user.name = risetto` ，`user.email = 17505580+risetto@user.noreply.gitee.com` （无需重复设置）。
- 每次对项目文件做任何修改（新增/编辑/删除）后，都必须提交并推送到 gitee：
  1. `git add -A`
  2. `git commit -m "<符合 conventional commits 的简洁信息>"`
  3. `git push origin main`
- 保持提交粒度适中、信息清晰；不要遗留未提交的改动。
- 在 Windows 上 shell 为 PowerShell：命令用 `;` 分隔，不要用 `&&` ；涉及 `@{u}` 等 git 参数时加单引号（如 `'@{u}'` ）。

---

## 项目速览

校园/单位**负面舆情分析后台平台**。核心策略是「只让负面词入库」：只有「主体词 + 负面触发词」组合命中的内容才采集入库，
在此基础上提供情感分析、热点聚类、传播影响力分析、分级预警与闭环派单处置。

| 层 | 技术 |
| --- | --- |
| 后端 | Python 3.11+ / FastAPI / SQLAlchemy 2.x / Pydantic v2 / PyMySQL / APScheduler |
| 前端 | Vue 3 / Vite / TypeScript / Element Plus / Pinia / Vue Router / ECharts（按需引入） |
| 数据库 | MySQL 8 · `127.0.0.1:3306` · `root` / `123456` · 库名 `yuqingfenxi` · utf8mb4 |
| AI | 规则引擎（jieba + 词典权重 + 传播热度）为主，DeepSeek 增强可降级 |

```
specs/       SDD 规约（唯一需求基线，v1.1 已生效）
backend/     app/{core,db,models,services,api/v1,tasks} · scripts/ · tests/
frontend/    src/{api,components,layouts,views,stores,utils}
code/        参考实现（LangGraph 教学脚本，非运行依赖）
```

## 常用命令

```powershell
# 后端：初始化（幂等）/ 启动 / 测试
cd backend
python -m pip install -r requirements.txt
python scripts/init_db.py --with-demo 300
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
python -m pytest -q                 # 53 passed, 1 skipped
python scripts/smoke_test.py        # 真实启动服务并校验 23 个关键接口

# 前端：开发 / 构建
cd frontend
npm install
npm run dev                         # http://127.0.0.1:5173，/api 已代理到 8000
npm run build
```

运维脚本：`scripts/fix_stuck_tasks.py`（清理滞留任务）、`scripts/reset_alert_rules.py`（恢复预警默认口径）。

演示账号密码均为 `admin123`：`admin`（超管）/ `analyst`（分析员）/ `operator`（值班处置）/ `viewer`（只读）。

## 硬性约束（改代码前必读）

1. **需求以 `specs/yuqing-analysis-platform.specs.md` 为准**，改动需求须走增量修订：版本号 +1 并追加变更日志，不静默删除旧内容。
2. **统计口径唯一**：有效数据 = 未软删除 且 非误报；误报标记会撤回其已产生的预警记录。风险分等级映射见规约附录 12.3。
3. **预警区间左闭右开、最高档闭区间且覆盖 100**；允许最低档自 0 以上起步（低于阈值不预警）。
4. **接口统一**：全部走 `/api/v1`，响应体固定为 `{code, message, data, traceId}`；写接口按需带幂等与乐观锁 `version`。
5. **权限双端校验**：前端按权限码渲染菜单与按钮，后端同步做 RBAC，越权返回 403 并记录操作日志。
6. **密钥与手机号不得明文出接口或进日志**，统一走脱敏函数。
7. **AI 与向量服务不得阻塞请求链路**：LLM 异常回落规则打分并标 `rule-fallback`；语义模型仅在启动期后台探测，请求路径零阻塞。
8. 不要提交 `backend/.env`、`backend/storage/`、`node_modules/`、`dist/`（已在 `.gitignore` 中）。
