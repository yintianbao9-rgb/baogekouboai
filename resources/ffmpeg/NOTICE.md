# FFmpeg/FFprobe 来源与许可证说明 (R2-C §5)

## 来源

- **下载页面**: <https://www.osxexperts.net/>
- **ffmpeg**: <https://www.osxexperts.net/ffmpeg81arm.zip>
- **ffprobe**: <https://www.osxexperts.net/ffprobe81arm.zip>
- **下载日期**: 2026-07-11

## 验证摘要

| 项 | 值 |
|---|---|
| ffmpeg 架构 | `Mach-O 64-bit executable arm64` |
| ffprobe 架构 | `Mach-O 64-bit executable arm64` |
| ffmpeg `otool -L` 引用 | 仅 Apple 系统 framework (`/System/Library/Frameworks/Foundation.framework`, `VideoToolbox`, `AudioToolbox`, `CoreAudio`, `AVFoundation`, `CoreVideo`, `CoreMedia`, `CoreGraphics`, `OpenGL` 等) + `/usr/lib/libSystem.B.dylib`。**无** `/opt/homebrew` 或第三方 dylib 依赖。 |
| ffprobe `otool -L` 引用 | 同上 |
| 文件大小 | ffmpeg 51.9MB / ffprobe 51.7MB |
| 启动 | `ffmpeg -version` / `ffprobe -version` 正常返回 |
| 输出验证 | `ffmpeg -f lavfi -i color=c=red:s=320x240:d=1 -y out.mp4` 能产出 ISO MP4 媒体 |

## 许可证与合规性

### ffmpeg 许可证 = GPL-3.0+

构建配置包含 `--enable-gpl --enable-libx264 --enable-libx265 ...` 等 GPL 触发开关,因此:
- 该 ffmpeg/ffprobe 二进制是 **GPL-3.0+** 协议下发布。
- 分发本 App 时,只要 App 包含上述二进制,**整个 App 整体** 必须以兼容协议(GPL-3.0+)分发,并提供完整的源码与构建说明。
- 若 App 整体以非 GPL 协议发布,**本二进制不可用于该 App**。需要切换到 LGPL-only 的构建(去掉 `--enable-gpl` 与 GPL 编解码器)或自己 fork 编译一个 LGPL 版本。

### osxexperts.net 的声明

osxexperts.net 页面声明这些构建包含 GPL 触发组件,**仅供个人 / 教育 / GPL 项目使用**。商业分发前请确认:
1. App 整体接受 GPL-3.0+,或
2. 替换成纯 LGPL ffmpeg 构建(去掉 x264/x265/libaom 等 GPL 组件)。

## 已知替代源(仅 x86_64)

如果之后想用纯 LGPL / no-GPL 构建,以下两个地址有 macOS x86_64 静态构建(arm64 Mac 上需要 Rosetta 2):

- evermeet.cx — `<https://evermeet.cx/ffmpeg/>`
- BtbN/FFmpeg-Builds — `<https://github.com/BtbN/FFmpeg-Builds/releases>`(主要为 Linux/Windows,有 macOS x86_64 实验性构建,目前 arm64 **未发布**)

## 在 App 里的位置

打包后位于:

```text
Contents/Resources/ffmpeg/bin/ffmpeg
Contents/Resources/ffmpeg/bin/ffprobe
```

由 `package.json` 的 `extraResources` 段在 `npm run build:desktop` 时从 `.build/ffmpeg/bin/` 复制。
