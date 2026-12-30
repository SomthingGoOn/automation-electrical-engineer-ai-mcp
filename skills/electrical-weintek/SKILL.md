---
name: electrical-weintek
description: 用威纶通 MCP 读取 EasyBuilder Pro 工程，检查窗口、控件、地址及编译证据。
---

# 威纶通原生工程与画面核对

先用 environment 确认工作区和编辑器。查已有工程时，inspect_native_hmi 传工作区内的 path 列窗口，再传 window 查控件或传 address 查直接引用。宏、间接地址和本机 LB/LW 到 PLC 的映射分别取证。记录设备、地址、数据类型、量纲及按钮动作。

**点位和报警改版。** 先按工站、机构、轴号和点号确定目标与排除项，核对选轴索引、公共窗口及实际 PLC 绑定。同名 X 轴按机构区分。只改名称时保留坐标、速度、Go 命令、反馈和其他点位。重新打开并比对整张点位表，列出实际差异及相邻未改项。精简报警时按单轴核对触发源和事件，保留范围外的报警。

**编译接口。** 先按[接口优先与缺口处理](../electrical-engineer-mcp/SKILL.md#接口优先与缺口处理)确认编译工具是否抢焦点、发送按键或自动保存。优先使用绑定到目标工程的后台接口。若保存会重写工程，先在副本验证差异，确保交付源码与实际编译输入一致。

新建 1024×600 画面先读 visual_design_catalog 和适用设计指南，经 export_machine_profile、build_visual_hmi 后用 visual_page_preview 核对总览和密集页。800×480 本地变量工作流用 prepare_native_hmi 核对预览和可写点，把同版 plan_path 和 plan_sha256 传给 build_native_hmi 及 audit_native_hmi。使用新输出目录。

需要编译时核实目标副本，确认 `compile_project` 符合接口要求后再调用。核对原厂成功标志、错误数、源文件、输出路径和本轮新生成的 .cxob 或 .exob 文件。源文件或构建输入变化后重新验证。声称“没有新增提示”时逐条对比同版基线。打包后复核源文件、编译输入及产物校验值。有对应计划和编译凭据时给 verify_native_build 传 evidence_path、path、plan_path、plan_sha256。报告原生回读、编译和运行验证各自的证据。
