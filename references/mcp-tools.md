# MCP 与工具选择

本 skill 不附带 MCP 服务端，也不要求安装全部工具。以下名称来自一次实际运行环境的工具清单，更新时间为 2026-12-05；新环境必须重新发现并读取参数说明，不能将其视为固定 API。

## 选择顺序

1. 有适用且能力完整的学校连接器时优先使用连接器。
2. 已有 Playwright MCP 且能接入学校会话时，由唯一操作者使用它。
3. 使用其他浏览器或桌面工具时，先读取其说明和所需 skill；遵守该工具的交接、截图与验证码规则。若只能单活动页操作，降为串行，不强求独立 context。
4. 连接工具不可用、登录失效或验证码需要人工时，保存队列并交接。不要为执行此 skill 擅自安装 MCP、导出浏览器配置或建立 SSH/VNC 连接。

## 实际可用工具对照

| 目的 | 本次环境中的工具 | 注意事项 |
|---|---|---|
| 发现工具及参数 | `tool_search.tool_search_tool` | 搜索 `playwright browser_snapshot` 等关键词；先看返回的说明 |
| 读页面结构 | `mcp__playwright.browser_snapshot` | 用当前快照定位，旧元素引用可能失效 |
| 当前图像截图 | `mcp__playwright.browser_take_screenshot` | 优先截唯一验证码元素，文件名含 ID 与图像版本 |
| 常规浏览器交互 | 当前服务实际暴露的导航、点击、填表工具 | 逐个读当前 schema，不猜参数 |
| 受控 Playwright 代码 | `mcp__playwright.browser_run_code_unsafe` | 仅当工具明确可用、允许且常规工具不能满足时使用；此工具可执行服务端代码，不能由本 skill 获得额外权限 |
| 浏览器/桌面后备 | `mcp__cua_repl.js` 或环境中的 computer-use 工具 | 只使用其文档允许的 API；不以另一工具绕过其限制 |
| 读本地截图 | `functions.view_image` 或当前图像查看工具 | 观察者读取操作者保存的图像，不接管浏览器 |
| 委派与协调 | `collaboration.spawn_agent`、`send_message`、`followup_task` | 这是运行时协作工具，不是另一个 MCP；须可用且委派已授权 |
| 本地校验、文件处理 | `functions.exec_command`、`functions.apply_patch` 或对应文件工具 | 不用于绕开浏览器工具约束或直接构造提交 HTTP 请求 |

不同部署的工具前缀会变化。工具未暴露就换用实际可用的等价能力，不写虚假的调用结果。已有会话可能被 profile lock 独占；不要让多个 Agent 分别启动同一浏览器配置。

## Playwright 代码模式的限度

若环境允许代码模式：

- 以实际已观察 URL 的查询字段替换 DOI，不复用签名传递地址。
- 在操作者内部用有限工作池准备表单；只用当前工具支持的页面、context 和截图 API。
- 可以用独立 context 避免不同表单共用验证码状态，但只有在服务允许且既有学校会话可正常使用时采用；禁止为绕过限额建立新身份。
- 不把 Cookie、授权头、浏览器 storage 或临时签名写入记录、公开仓库或交给观察者。
- 跨工具调用的内存是否持久以工具实测为准；`globalThis`、页面 `window` 或自定义 Page 字段都不是可靠台账。导航可能清空 DOM 内存，序列化记录须及时落盘。

当前环境中的代码工具接受 `code` 或 `filename`；这是参数形式示例，不是要求执行：

```json
{
  "code": "async (page) => { return { url: page.url(), title: await page.title() }; }"
}
```

不要把历史截图、硬编码页面 ID、示例选择器或 Cookie 复制成通用自动化脚本。
