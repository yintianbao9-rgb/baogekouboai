# Claudian 切到 minimaxi 官方 endpoint — Design Spec

**日期**：2026-06-17
**作者**：宝哥
**状态**：待 review
**关联决策**：放弃"路径 C（写 mock CLI）"，改用"路径 B（官方兼容 endpoint）"

---

## 1. 目标

让 Obsidian 的 Claudian 插件（v2.0.1）通过 **minimaxi 官方 Anthropic 兼容 endpoint** 调用 **MiniMax-M3** 模型，跑通 stream-json 协议。

---

## 2. 背景

### 2.1 现状（坏的）
- Claudian 当前用 `https://breakout.wenwen-ai.com` 中转 + `sk-OA1yn...` key + `claude-sonnet-4-5-20250929`
- 最新一次会话（`conv-1781660024362`）跑了 55 分钟，**0 token 返回**
- 根因：中转的 stream-json 协议实现不全

### 2.2 验证（好的）
- 官方 endpoint `https://api.minimaxi.com/anthropic` **完全兼容 Anthropic 协议**
- 实测命令：`/opt/homebrew/bin/claude -p "ping" --output-format stream-json --verbose --model MiniMax-M3`
- 实测结果：`{"type":"result","result":"pong","modelUsage":{"MiniMax-M3":{"inputTokens":27214,"outputTokens":57,"costUSD":0.137552}}}`
- 直连 curl `/v1/messages` 也返回标准 Anthropic 格式 `{"type":"message","role":"assistant","model":"MiniMax-M3",...}`
- 同时 minimaxi 提供 OpenAI 兼容端点 `/v1/chat/completions`（Codex 也能跑通）

### 2.3 不做路径 C 的理由
路径 C（写 stdio 兼容的 mock CLI）会重复造官方已经做好的轮子：
- minimaxi 官方维护 Anthropic 协议兼容性
- 官方更稳、更省、$0.14/次 vs 中转 $0.011/次
- 路径 C 工作量 ≈ 2-3 天开发 + 长期维护负担
- YAGNI

---

## 3. 改动（精确到字段）

### 3.1 文件 1: `/Users/a111/ObsidianVaults/我的知识库/.claudian/claudian-settings.json`

**字段 1**：`sharedEnvironmentVariables`（第 14 行）
```
旧值：ANTHROPIC_API_KEY=sk-OA1yn8qh2TYhobAapew9LGGgEIPteP1lBpN2aMWtUZ0ChVTC
     ANTHROPIC_BASE_URL=https://breakout.wenwen-ai.com
     ANTHROPIC_MODEL=claude-sonnet-4-5-20250929
新值：ANTHROPIC_API_KEY=sk-cp-nMDXMzqRJgrWcP7NvrxXk735aPYCnnv9TXaWg4P1j09RHUZl4r8eumpKu1gRzA4IneVX669EO8MRmEW5Je3OvQs7frr8rnsS4u0BOeGj5nINVU8ETvi2458
     ANTHROPIC_BASE_URL=https://api.minimaxi.com/anthropic
     ANTHROPIC_MODEL=MiniMax-M3
```

**字段 2**：`providerConfigs.claude.environmentVariables`（第 34 行）— 同上替换
**字段 3**：`lastCustomModel`（第 71 行）：`claude-sonnet-4-5-20250929` → `MiniMax-M3`
**字段 4**：`savedProviderModel.claude`（第 57 行）：`claude-sonnet-4-5-20250929` → `MiniMax-M3`
**字段 5**：`environmentHash.claude`（第 35 行）— **不改**。看了 main.js 第 35 行字段值，实际是显示用字符串 `"ANTHROPIC_BASE_URL=...|ANTHROPIC_MODEL=..."`（不是真 hash），plugin 自己管理显示文本。但保险起见，保存后看 UI 上"环境 hash"是否刷新到新值；不刷新也不影响功能。

### 3.2 文件 2: `/Users/a111/ObsidianVaults/我的知识库/.obsidian/plugins/claudian/data.json`

**字段 1**：`providerConfigs.claude.environmentVariables`（第 21 行）— 同上替换
**字段 2**：`tabManagerState.openTabs` — 不动，让历史 tab 保留。失败的会话（`conv-1781660024362`）可手动删除或保留作记录。

### 3.3 文件 3: `~/.zshrc` — **不动**

> 原因：`~/.zshrc` 里的 `ANTHROPIC_BASE_URL=breakout.wenwen-ai.com` 是宝哥**日常 Claude Code CLI** 用的，不应该改。Claudian 内部用 `environmentVariables` 字段会**覆盖** zshrc 的值，spawn 子进程时用自己的 env。所以**只改 Claudian settings 即可，不影响日常 CLI**。

---

## 4. 验证步骤（按顺序）

1. **配置改完保存后不重启** —— `Ctrl+S` 即可，Obsidian 会热重载
2. **关掉 Claudian 面板再打开** —— 触发新会话
3. **新建会话**，发条短消息"测试连接"
4. **预期**：
   - 看到流式响应（不是空白）
   - `usage.inputTokens > 0`、`outputTokens > 0`
   - Obsidian DevTools (Cmd+Option+I) Console 无 error
5. **进阶验证**：
   - 让 Claudian 跑个 `!bash echo hello`（测 tool_use）
   - 让 Claudian 读 vault 里一个文件（测 file_read tool）
   - 让 Claudian `--continue` 一个历史会话（测 session 续传）

---

## 5. 回滚

如果跑不通：

### 5.1 自动回滚
- 已有 `claudian-settings.json.bak-codex-20260610203337`（6/10 版本，breakout）
- 已有 `data.json.bak-codex-20260610203337`（同上）
- 复制回来即可：
  ```bash
  cp /Users/a111/ObsidianVaults/我的知识库/.claudian/claudian-settings.json.bak-codex-20260610203337 \
     /Users/a111/ObsidianVaults/我的知识库/.claudian/claudian-settings.json
  ```

### 5.2 风险评估
- **零代码改动**，只改 settings
- 失败也只是回到 breakout 状态（不是新引入的 bug）
- minimaxi key 失效时回滚
- 唯一可能问题是 minimaxi 端点的 `tool_use` 协议没 100% 对齐官方 —— 真发生再切回 C 路径也不迟

---

## 6. 不在本次范围（明确 YAGNI）

- ❌ 写 mock CLI（路径 C）—— 推迟到真有必要时
- ❌ 改 `~/.zshrc` 全局 env —— 影响日常 CLI
- ❌ 改 `tabManagerState` 历史 tab —— 失败会话可手动删
- ❌ 改 codex provider 配置 —— Codex 已能用，不动
- ❌ 升级 Claudian 插件版本 —— 4 月份 v2.0.1 是 BRAT 装的，新版可能改变协议；如要升级单独开 spec

---

## 7. 实施步骤（精简版）

1. 备份当前 settings：`cp claudian-settings.json claudian-settings.json.bak-$(date +%Y%m%d%H%M%S)`
2. 改 5 个字段（按 3.1/3.2 节）
3. 保存到 Obsidian，关掉再打开 Claudian
4. 发测试消息
5. 跑通 → 完事
6. 不通 → 回滚（5.1），看 console 报错

**预估时间**：5 分钟配置 + 5 分钟验证 = 10 分钟
