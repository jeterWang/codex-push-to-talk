# Codex Push-to-Talk

Windows 上给 `Codex` 桌面 app 用的最小版按住说话工具。

当前默认接的是 **腾讯云一句话识别**：

- 按住热键开始录音
- 松开后调用转写
- 自动把文字发到副屏 `Codex`
- 尽量把焦点切回原来的游戏/窗口

## 文件

- `codex_ptt.py`
  录音并调用腾讯云 ASR 转写
- `codex_ptt.ahk`
  监听全局热键，并把转写结果发给 `Codex`
- `.env.example`
  环境变量模板

## 先决条件

1. Windows
2. 已安装 `AutoHotkey v2`
3. 已安装 `uv`
4. 你本机的 `Codex` 桌面 app 正在运行
5. 腾讯云语音识别服务已开通
6. 已拿到 `SecretId` 和 `SecretKey`

## 初始化

1. 复制 `.env.example` 为 `.env`
2. 填好 `TENCENT_SECRET_ID` 和 `TENCENT_SECRET_KEY`
3. 在当前目录执行：

```powershell
uv sync
```

## 启动

双击运行 [codex_ptt.ahk](/C:/Users/76090/Documents/Codex/2026-06-02/codex-codex/codex_ptt.ahk)。

默认热键是右 `Ctrl` 长按。

如果和游戏冲突，改 [codex_ptt.ahk](/C:/Users/76090/Documents/Codex/2026-06-02/codex-codex/codex_ptt.ahk) 顶部这一行：

```ahk
global HOTKEY_BASE := "RControl"
```

例如可以改成：

```ahk
global HOTKEY_BASE := "CapsLock"
```

## 备注

- 默认使用腾讯云 `SentenceRecognition`
- 为了适配一句话识别接口，默认最长录音时长是 `55 秒`
- 识别引擎默认是 `16k_zh`
- 运行过程文件会写到 `runtime/`
- 目前是“转写完就直接发送”，还没有加发送前预览
- 如果你后面想加 TTS、提示音、历史面板，这个结构可以继续接着长
