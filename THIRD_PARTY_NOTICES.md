# 第三方组件与参考资料

业务状态机、反馈规则、页面交互、存储与导出代码为本项目实现；没有复制或克隆示例 Body_Tracking 项目。源码由 AI 协助编写，不将 AI 生成内容冒充未经辅助的个人独立完成记录。

| 组件 | 用途 | 上游许可 |
|---|---|---|
| Google MediaPipe 0.10.32 | 姿态检测及关键点估计 | Apache 2.0 |
| MediaPipe Pose Landmarker Lite float16 v1 | 预训练模型 | 随 MediaPipe 官方模型资料核对 |
| OpenCV contrib 4.11.0.86 | JPEG 解码和色彩转换 | Apache 2.0 及其第三方声明 |
| NumPy 2.2.6 | 图像数组 | BSD 3-Clause |
| Flask 3.1.2 | 本地 HTTP 服务 | BSD 3-Clause |
| Waitress 3.0.2 | 本地 WSGI 服务 | ZPL 2.1 |
| imageio-ffmpeg 0.6.0 | 仅用于制作演示录像 | BSD 2-Clause 包装器及其 FFmpeg 许可 |
| ReportLab | 仅用于生成报告 PDF | BSD 系列许可 |

依赖的完整许可证以实际安装发行包中的 LICENSE/NOTICE 为准。模型文件没有修改；其下载地址和 SHA256 存在 `models/model_manifest.json`，下载器会校验既有模型，校验失败则拒绝安装。

参考链接：

1. 课程指定 MediaPipe 首页：https://chuoling.github.io/mediapipe/
2. MediaPipe Pose 概念与 33 关键点定义：https://chuoling.github.io/mediapipe/solutions/pose.html
3. 官方 Python Pose Landmarker 文档：https://ai.google.dev/edge/mediapipe/solutions/vision/pose_landmarker/python
4. 官方模型：https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task
5. 官方接入测试图片：https://storage.googleapis.com/mediapipe-assets/pose.jpg
6. Flask 官方文档：https://flask.palletsprojects.com/

代码使用 MediaPipe Tasks API；旧版课程网页中的 `mp.solutions.pose` 示例不能直接视为当前环境的运行方式。本项目使用官方模型推理输出，不训练新的神经网络，不声称对模型结构做出创新。
