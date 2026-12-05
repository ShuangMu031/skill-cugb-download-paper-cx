# 记录格式与合并

已有文献库沿用原编号、分类、版本与字段。下面是可移植的本轮交换格式，不强制重构原台账。

## 文件与状态

建议本轮独立目录：

```text
run/
  queue.json              不含 Cookie 的队列快照
  raw/                    操作者逐批真实导出
  captcha/                当前及历史图像，仅私下保存
  results/                记录员标准化结果
  records.json            供校验器读取的队列与最终记录
  summary.json            互斥状态统计、尝试数、已开/未开
```

开始前保存原台账和文件集快照。运行中不把原始导出写成成功记录；记录员核对后再标准化。各 Agent 用不同文件或原子写入自己的结果，主 Agent 才能合并原台账。

| 状态 | 含义 |
|---|---|
| `not_opened` / `captcha_ready` | 尚未打开 / 已准备，不代表提交 |
| `submitted` | 当前真实成功回执且邮箱匹配 |
| `already_consulted` | 网站明确已咨询 |
| `prior_submitted_user_reported` | 用户确认历史已申请，证据注明来自用户 |
| `failed_captcha` | 已用完当日次数且每次都明确验证码失败 |
| `journal_daily_limit_reached` | 本篇实际提交返回期刊限额 |
| `pending_journal_daily_limit` | 因其他论文的期刊限额暂停 |
| `daily_limit_reached` | 本篇实际提交返回全局限额 |
| `pending_daily_limit` | 因其他论文的全局限额暂停 |
| `uncertain` | 无法核实提交结果，先查回执 |
| `skipped_no_delivery` / `not_found` | 无目标传递入口 / 有限检索未命中 |
| `prepare_error` / `metadata_conflict` | 准备异常 / 身份或版本冲突 |

一次实际提交的 `attempts[].status` 与篇目当前状态不同：比如先失败一次再因总日限暂停，篇目状态是 `pending_daily_limit`，原失败尝试仍保留。限额暂停不占用未提交论文的次数。

`form_opened_today` 显式填写，不能从状态猜测：

- 已打开表单后因同刊日限停下，可能是 `true` 且 0 次。
- 尚未打开、直接被同刊暂停，是 `false` 且 0 次。
- 实际提交过必为 `true`。

## 交换格式

`records.json` 顶层：

```json
{
  "schema_version": 1,
  "run_date": "2026-01-01",
  "timezone": "Asia/Shanghai",
  "pilot_id": "DEMO-001",
  "queue": [
    {
      "id": "DEMO-001",
      "year": 2026,
      "title": "Demonstration paper",
      "authors": "Demo Author",
      "doi": null,
      "version": "journal",
      "venue": "Demonstration Journal",
      "email": "reader@example.org"
    }
  ],
  "records": [
    {
      "id": "DEMO-001",
      "year": 2026,
      "title": "Demonstration paper",
      "authors": "Demo Author",
      "doi": null,
      "version": "journal",
      "venue": "Demonstration Journal",
      "email": "reader@example.org",
      "status": "not_opened",
      "form_opened_today": false,
      "submission_count": 0,
      "attempts": [],
      "pdf_received": false,
      "site_confirmation": null,
      "evidence": "Fictional format example; no application was sent."
    }
  ]
}
```

这是虚构的未提交示例，不用于冒充真实回执。无 DOI 时保留 `null`，用题名、作者、年份、来源和版本等实际证据核对，不编造 DOI；作者未知则先补元数据或留待核对，不以题名相同直接去重。有 DOI 也应保留实际作者信息。

实际尝试最少包含：

```text
attempt                 当日在该论文中的连续序号
submitted_at            实际点击提交时间，带时区
observed_at             读取回执时间，带时区
status                  该次真实结果
site_confirmation       当前页面实际文字
captcha.image_revision  本次使用的图像版本
captcha.captured_at     当前图像捕获时间
```

记录实际输入可用于私下排错，但不公开验证码或回执数据。成功记录另外保存 `submitted_at`、`confirmation_email`、`site_confirmation`，并保留可回溯原始导出的证据。未知、矛盾或邮箱不符不填成成功。

派生暂停保存 `quota_source_id`，指向本轮同一队列中有真实额度回执的论文。同刊暂停的 `venue` 使用核对后的规范刊名，记录来源论文 ID 和实际限额文字；本篇自己的 `site_confirmation` 仍保留此前真实回执或 `null`，不能复制限额文字冒充本篇回执。跨轮限制来源需先导入并核对来源记录再引用。

## 离线校验

```text
python scripts/validate_records.py --records /path/to/records.json
python scripts/validate_records.py --records /path/to/records.json --allow-partial
```

默认要求 `queue` 和 `records` 全覆盖；运行中的分批记录才使用 `--allow-partial`。校验器只读文件，检查身份、重复、日期、次数、成功文字与邮箱、限额来源和状态关系；还检查声明的提交时间是否串行、是否在期刊/全局日限后新发提交，以及批量试点的顺序。多篇队列存在实际提交且启用试点时须给出 `pilot_id`；其他论文的提交时间不能早于试点成功回执的读取时间。

校验使用本轮最终生效的配置；用户覆盖默认值时将生效配置保存在本轮目录并用 `--profile` 指定。它不能证明网页确实显示过这些内容，也不能验证 PDF、浏览器会话或截图新鲜度；仍需核对原始证据。

同一天续办时，先合并当天旧尝试再验证，不能仅向校验器提供新的一次尝试以重置上限。原台账中的历史不明状态不能自动变为未申请。

## 合并与验收

1. 合并前重新读取原台账，保存备份和所读文件摘要。对新增结果核对 DOI、版本、邮箱及真实证据。
2. 主 Agent 仅更新本轮申请字段，历史申请和下载字段保持原样。写入前确认台账摘要未变化；变化则重新读取和合并，不能覆盖他人进展。
3. 用临时文件加原子替换保存；以事件 ID 去重，相同导出重放不能增加次数，旧失败不能覆盖后来的成功。
4. 统计所有队列 ID 恰好一次，并分别报告实际提交论文数、提交总次数、已开表单数、未开数。状态统计和“是否打开”是两个维度。
5. 未验收 PDF 时，原有 PDF/占位文件集、分类、下载状态和历史字段不变。原台账保存结构由实际库决定，不运行未经核对的旧下载模块。
6. 对外报告“申请受理”，不要宣称已送达邮箱或已下载。最终交付逐篇结果、续办队列、原始限额回执位置及完整性检查结果。
