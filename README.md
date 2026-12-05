# download-paper-cx

面向学校数字图书馆的 Codex skill：按 DOI 或题名检索论文，获取合法可访问全文，或在授权范围内申请邮箱文献传递。

适合“先试一篇，成功后批量”“验证码交叉识别”“日限后保存队列继续”等任务。它是一组可移植指令及离线校验器，不是独立下载器，也不内置学校登录会话或 MCP 服务。

## 安装

将本仓库内容放进你的 Codex skills 目录下的 `download-paper-cx/` 文件夹。不要额外嵌套一层同名文件夹。安装后的入口为 `download-paper-cx/SKILL.md`。

本目录是公开版，`config.json` 不包含个人信息。配置可按需设置：

| 字段 | 默认值 | 含义 |
|---|---|---|
| `default_email` | `null` | 邮箱默认值，空时从当前请求取得；不是提交授权 |
| `timezone` | `Asia/Shanghai` | 当日次数的日期口径 |
| `library_root` / `ledger_path` | `null` | 可选本地文献库与台账位置 |
| `default_output_root` | `null` | 空时由当前工作目录选择任务输出位置 |
| `max_submissions_per_paper_per_day` | `3` | 实际提交上限，同日续办不清零 |
| `parallel_preparation_limit` | `4` | 同时检索、准备表单的工作数 |
| `submission_concurrency` | `1` | 逐篇提交，及时响应全局日限 |
| `pilot_first_for_batch` | `true` | 批量前先以真实受理验证流程 |

运行离线校验需要 Python 3.9+ 的标准库；若 Windows 缺少 IANA 时区数据库，安装 `tzdata` 后重试。浏览器与多 Agent 能力由你的运行环境提供，工具名称和参数须现场发现。配置中的个人路径仅供本地使用，不要提交回公开仓库。

## 用法

```text
使用 $download-paper-cx，为附件中的论文申请文献传递，发送到我指定的邮箱。
先试点一篇，收到明确成功回执后再批量。
允许多 Agent 分工：一名操作浏览器、一名查看当前验证码、一名核对队列。
每篇当天最多提交3次，结果不明先查回执；遇到总日限就保存队列停止。
```

用户只请求调查流程时不会提交申请；默认邮箱也不替代任务授权。只请求下载、没有提供获授权的邮箱时，先推进可核对的检索，再补齐必要信息。

## 分工与并发

主 Agent 负责范围和最终台账；浏览器操作者独占会话；验证码观察者只看当前图像；记录员离线核对回执。准备表单与记录工作可以并行，提交逐篇执行。没有多 Agent 能力或授权时退化为单 Agent，不强求工具。

每次提交核验当前验证码版本；模糊或有分歧时正常换图，换图不占提交次数。最后一次交叉核对。期刊限额暂停同刊，全局日限停止全部新提交，不通过更换邮箱、账号或 IP 绕过。

成功受理不代表邮箱已送达，更不代表收到并验收 PDF。未验收 PDF 时，下载状态和缺失占位保持原样。

## 内容

- [SKILL.md](SKILL.md)：任务入口与核心约束。
- [MCP 与工具选择](references/mcp-tools.md)：工具发现、Playwright 与桌面后备。
- [并发与分工](references/parallel-workflow.md)：角色、交接消息、停止逻辑和委派提示。
- [页面流程](references/site-flow.md)：实际页面线索与回执判别。
- [记录与合并](references/records.md)：队列覆盖、次数和原台账保护。
- [离线校验器](scripts/validate_records.py)：只读配置和标准化记录，不触发真实申请。

校验示例：

```text
python scripts/validate_records.py
python scripts/validate_records.py --records /path/to/records.json
```

公开分享本仓库时不要带上已填写的配置、运行目录、回执截图、验证码、真实论文申请记录、学校 Cookie、签名链接或浏览器 storage。`.gitignore` 仅辅助过滤常见文件，不代替发布前检查。

本包未附带授权许可证；需要向他人授予使用、修改和再分发许可时，由仓库所有者选择并添加合适的 LICENSE。
