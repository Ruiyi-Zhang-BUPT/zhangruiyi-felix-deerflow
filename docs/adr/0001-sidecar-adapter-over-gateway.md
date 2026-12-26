# 侧车适配层接 ACPs 合规网关，不改 DeerFlow 上游

DeerFlow 的部署与验收资产已在 `deerflow-enterprise` 中；直接改其内核会拉长回归链并妨碍回滚。
本项目以独立仓库 `zhangruiyi-felix-deerflow` 实现 `deerflow_acps` 适配层：登记能力、组装 A2A
Message / MCP arguments、调用共享 `ACPsGateway`、导出证据。上游只作只读依赖。

## 后果

- 绕过适配层直接访问 `localhost:12026` 的路径不在本门禁内；验收报告必须写明。
- 将来若进上游，按既有 PR 流程另立变更。
