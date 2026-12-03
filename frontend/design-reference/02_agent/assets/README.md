# KnowAgent AI Agent 对话页静态资源

- `assistant-mascot.png`：猫头鹰学习助手插画，供 Agent 头像或空白对话页使用。保留暖色背景光晕，建议 `object-fit: contain`，不要拉伸。
- `paper-grain.svg`：低对比度纸张颗粒纹理，作为背景伪元素使用，透明度建议约 0.025–0.05。
- `chat-paper-corners.svg`：暖色纸页弧线装饰，适合放在页面底部或右下角背景，需 `pointer-events: none`。

这些资源只负责插画和背景装饰。消息、工具状态、Markdown、代码块、引用卡片、输入框均应由真实前端组件实现。不要把整张参考截图作为背景，也不要把 UI 控件裁成图片。图标优先使用项目现有图标库。
