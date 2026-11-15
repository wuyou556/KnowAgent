# 静态资源说明

- `assistant-mascot.png`：从本次参考图裁切的 Q 版学习助手头像，用于 AI 消息头像或空状态插画；建议 `object-fit: contain`。
- `paper-grain.svg`：轻量纸张颗粒纹理，作为页面背景伪元素叠加，保持低透明度。
- `chat-paper-corners.svg`：暖橙色纸页弧线装饰，适合放在页面底部或右下角，位于内容层下方并设置 `pointer-events: none`。

图标、按钮、会话列表和交互控件应由前端组件实现，不要将 UI 控件裁切成图片。
