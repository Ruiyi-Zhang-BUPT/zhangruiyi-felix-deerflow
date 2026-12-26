# DeerFlow 本地重构项目术语表

本上下文是 `zhangruiyi-felix-deerflow` 的领域语言；共享协议词（AIC、ACS、同意凭据、数据分级标签等）见程序根 `../GLOSSARY.md`。
**研究任务**：
由操作者或个人助理发起、交给 DeerFlow 研究智能体完成的深度研究请求。
_Avoid_: 调研单、query

**DeerFlow 研究智能体**：
经 ACPs 合规网关对外暴露的 A2A 智能体；其唯一 A2A 能力为 `deerflow.research`。
_Avoid_: lead_agent、主代理

**来源检索**：
经 MCP 工具 `deerflow.source_search` 提供的检索能力，返回来源摘要列表。
_Avoid_: 搜索接口

**DeerFlow 上游**：
本地部署的 DeerFlow v2.2.0 服务（Helm release `deerflow`，入口 `http://localhost:12026`）。
_Avoid_: 后端、平台

**侧车适配层**：
本仓库的 `deerflow_acps` 包；只组装 ACPs 信封、调用 ACPs 合规网关、导出证据，不自行放行数据。
_Avoid_: 适配器、网关

**降级桩**：
LLM 网关不可用时用于确定性验收的 `StubDeerFlow` 上游替身；证据中必须标 `engine=stub`。
_Avoid_: mock、假服务

**请求上下文**：
研究任务的消息数据部分：`topic` 与可选的合成 `contact_phone` 等字段；分级由检测与声明决定。
_Avoid_: 参数
