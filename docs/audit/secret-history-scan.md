# Git 历史密钥扫描记录

- **日期**：2026-12-06
- **工具**：gitleaks 8.30.1（官方 release，临时下载到 `/tmp/gitleaks`）
- **范围**：`/data/shared/langlab` 全部 Git 历史（33 commits，约 15.09 MB）
- **命令**：

```bash
/tmp/gitleaks git --redact --no-banner \
  --report-format json \
  --report-path /tmp/gitleaks-history.json .
```

## 结果

- 扫描提交：33；扫描字节：约 15.09 MB；耗时约 1.6 s。
- 命中：**88 条，全部为 `generic-api-key` 规则**。
- 命中分布：
  - `artifacts/v0.4/stage4-three-layers.json`：52 条（`start_token_id` / `end_token_id` 的 UUID 被通用规则误判）。
  - `docs/audit/project-audit.html`：12 条（内嵌健康证据中的测试文件哈希/路径）。
  - `docs/index.html`：12 条（同上，门户内嵌数据）。
  - `docs/health/mutation.json`：6 条（`inputs` 中的 SHA-256）。
  - `docs/health/health-snapshot.json`：6 条（同上）。
- 人工核对样本：命中均为 UUID、SHA-256、`token_id` 等字段名，不是凭据；报告使用 `--redact`，未在终端或文档中输出秘密值。
- **结论：未发现可用的账号、token、密码、私钥或签名 URL；88 条均为通用规则误报。**
- 限制：未逐条做外部吊销/验证；通用规则不区分“字段名像 key”和真实密钥；gitleaks 报告保留在 `/tmp`，未入库。

## 后续

1. 在 CI 中加入 gitleaks/trufflehog（或 GitHub secret scanning），对新增提交持续扫描。
2. 如未来出现真实命中：先轮换/吊销，再评估历史清理与通知；不要直接删除历史提交。
3. 当前工作树扫描由 `scripts/scan_secrets.py` 负责；历史扫描与之互补。
