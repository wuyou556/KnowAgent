# tool模块：

## graph: 
validate_tool_calls -> run_tools -> agent

## 异常处理：
- 工具存在检查，权限检查，工具执行次数限制 在 graph 中 validate_tool_calls 节点，校验不通过存state rejected_tool_messages字段，跳过执行
- 参数校验，异常处理在executor中实现


