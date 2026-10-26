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

## 硬性约束（改代码前必读）

1. **需求以 `specs/yuqing-analysis-platform.specs.md` 为准**，改动需求须走增量修订：版本号 +1 并追加变更日志，不静默删除旧内容。
2. **统计口径唯一**：有效数据 = 未软删除 且 非误报 且 未被审核冻结（`moderation_conclusion <> 'block'`，v1.27 起）；误报标记会撤回其已产生的预警记录。口径实现只有一处：`backend/app/services/stats.py`。风险分等级映射见规约附录 12.3。
3. **预警区间左闭右开、最高档闭区间且覆盖 100**；允许最低档自 0 以上起步（低于阈值不预警）。
4. **接口统一**：全部走 `/api/v1`，响应体固定为 `{code, message, data, traceId}`；写接口按需带幂等与乐观锁 `version`。
5. **权限双端校验**：前端按权限码渲染菜单与按钮，后端同步做 RBAC，越权返回 403 并记录操作日志。
6. **密钥与手机号不得明文出接口或进日志**，统一走脱敏函数。
7. **AI 与向量服务不得阻塞请求链路**：LLM 异常回落规则打分并标 `rule-fallback`；语义模型仅在启动期后台探测，请求路径零阻塞。
8. 不要提交 `backend/.env`、`backend/storage/`、`node_modules/`、`dist/`（已在 `.gitignore` 中）。
