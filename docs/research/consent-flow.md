# 同意与匿名流程（R0）

- 版本：r0-1.0（policy `RESEARCH_CONSENT_POLICY_VERSION`，默认 `r0-1.0`）
- 关联：[数据字典](data-dictionary.md)、[R0 说明](r0-notes.md)、前端 `web/src/features/research/ConsentCenter.tsx`

## 1. 原则

1. **自愿**：参与研究默认关闭；未同意时学习功能完整可用。
2. **可细分**：`learning_analytics`、`research_exports`、`contact_for_followup` 三项独立开关。
3. **可撤回**：`opt_out` 与 `withdraw` 立即生效；撤回不影响学习、不删除学习记录。
4. **可保留期**：30–3650 天，随同意记录保存；到期后主体自动退出导出集合。
5. **伪匿名**：导出只带 `research_id`，联系邮箱只进加密 vault，且仅在勾选 `contact_for_followup` 时收集。
6. **可审计**：同意流水 append-only，任何修改都是新记录。

## 2. 身份与升级

- 匿名访客由前端生成并持久化 `anonymous_id`（UUID），首次写入同意时后端创建 `research.subjects` 行与随机 `research_id`。
- 登录用户解析顺序：`research_id` → `anonymous_id` → `user_id`。匿名主体登录且账号尚无主体时，直接把匿名主体升级绑定到账号；若账号已有主体，以账号主体为准，绝不合并两个学习者历史。
- 匿名请求必须携带与主体匹配的 `anonymous_id`；登录请求不能操作他人主体。不匹配返回 403，未找到返回 404。
- 前端展示 `research_id` 供用户核对；`user_id`、`anonymous_id`、邮箱不出现在任何研究响应或导出中。

## 3. 同意动作

| action | 语义 | 前端入口 |
| --- | --- | --- |
| `opt_in` | 自愿加入，写入所选 `data_uses`、`retention_days`、`policy_version` | “加入研究” |
| `retention_update` | 只调整保留期（须已 opt-in） | 保留期下拉 + “更新保留期” |
| `opt_out` | 暂停参与；停止后续研究使用，保留历史流水 | “暂停参与” |
| `withdraw` | 撤回参与；停止后续导出，保留历史流水用于审计 | “撤回并退出” |

每次动作带 `client_event_id`（8–80 字符），`UNIQUE(subject_id, client_event_id)` 保证网络重试幂等。请求体还允许 `email`（仅 `contact_for_followup` 时必填）和 `policy_version`（默认服务端当前版本）。

### API

```http
GET  /api/v1/research/consent
POST /api/v1/research/consent
```

`POST` 示例：

```json
{
  "action": "opt_in",
  "data_uses": ["learning_analytics", "research_exports"],
  "retention_days": 180,
  "client_event_id": "consent-2026-12-06-001",
  "email": "learner@example.com"
}
```

响应返回当前 `status`、`data_uses`、`retention_days`、`effective_at`、`expires_at`、`policy_version`，以及固定提示 `learning_unaffected: true`。未同意时 `status = "not_consented"`、`data_uses = []`。

读取当前状态使用 `research.current_consents` 视图（每主体最新一条）；有效导出集合使用 `research.consented_subjects`：最新动作为 `opt_in` 或 `retention_update`，生效时间取最近一次 `opt_in`，到期时间按最新 `retention_days` 计算且未过期。因此单独更新保留期不会中断已生效的同意。

## 4. 前端同意中心

`ResearchPage → 同意中心`（`ConsentCenter.tsx`）：

- 首屏展示说明、三项数据用途、保留期选择、政策版本与当前状态。
- “加入研究 / 更新同意”按所选用途提交 `opt_in`；已有同意时按钮文案为“更新同意”。
- 勾选“联系我参与后续访谈”时才显示邮箱输入；邮箱只提交给 PII vault。
- 显示“暂停参与”“撤回并退出”两个独立动作，均只需一次确认。
- 显示研究编号、生效时间、到期时间、guardrail 说明与“退出不影响学习”提示。
- 所有写请求自动带 CSRF header（cookie 会话）并生成随机 `client_event_id`。

## 5. 后端 PII vault

- `email` 落库前用 Fernet 加密，密钥来自 `RESEARCH_PII_KEY`（默认值仅用于本地开发，生产必须覆盖）。
- 密文与 `subject_id + field` 绑定（AAD 派生），复制到其他主体/字段无法解密。
- vault 与 `subjects` 分表，普通同意查询不读取密文；仅“联系跟进”导出/运营流程显式解密。
- 研究导出 SQL 显式列出列，永远不 SELECT `user_id`、`anonymous_id` 或 vault。

## 6. 撤回与保留

- `opt_out`/`withdraw` 后 `consented_subjects` 不再包含该主体；下一次导出自动排除。
- 历史同意记录、`data_quality_checks`、`data_exports` 元数据保留用于审计。
- 已生成的 Parquet 文件由运维按 `data_exports` 清单与保留期清理；`research_exports` 不进 Git。
- `research.subjects` 只有在没有同意流水时才可删除；有流水的主体因 append-only 触发器无法级联删除。这是审计约束，不是缺陷。

## 7. 政策版本变更

1. 修改 `RESEARCH_CONSENT_POLICY_VERSION`（例如 `r0-1.1`）。
2. 已同意用户下次读取时仍看到其同意时的 `policy_version`；重新提交 `opt_in` 会记录新版本。
3. 质量检查 `consent.policy_metadata` 确保每次动作都有版本号。
4. 版本升级是否需要重新同意由产品决定；R0 不自动强制重新同意。

## 8. 验证点

- 未同意时口语/听力能力接口不受影响（测试 `test_research_api.py::test_consent_does_not_gate_learning`）。
- 同意流水 UPDATE 触发 `DatabaseError`（append-only）。
- vault 密文不包含明文邮箱。
- 导出只含 opt-in 主体，且无 `anonymous_id`/`user_id`/邮箱列。
- 管理看板仅返回聚合值与 `research_id` 计数，不返回主体标识。
