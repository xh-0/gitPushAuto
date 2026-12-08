# Git 提交助手

**改完代码，生成一句说明，点一下写进 GitHub Desktop**

Windows 上的本地小工具。它读取当前仓库的改动，按[推送规范](推送规范.md)生成提交说明，写入 GitHub Desktop 的 Summary 和 Description。也可以在这里直接提交，或提交并推送。

[能做什么](#能做什么) · [怎么用](#怎么用) · [提交说明](#提交说明) · [常见问题](#常见问题) · [工作原理](#工作原理)

> 写入 GitHub Desktop 之前，先打开对应仓库，并停在 **Changes** 页。工具认的是英文界面里的 Summary 和 Description。

打包好的程序在 [`dist/GitPushAuto.exe`](dist/GitPushAuto.exe)。它不依赖本机的 Python，可以单独拷走。

## 能做什么

- **跟随 GitHub Desktop**：默认读取当前选中的仓库和分支。也可以切到「手动选择」，自己指定目录。
- **按规范写标题**：生成 `refactor: 调整设备列表布局` 这种一行标题。类型和描述遵循仓库里的[推送规范](推送规范.md)，生成时不带括号里的范围。
- **写进 GitHub Desktop**：标题进 Summary，正文进 Description。确认后仍由你点 Commit。
- **直接提交**：勾选文件后可以只提交，或提交并推送。没有上游分支时，会执行 `git push -u origin HEAD`。
- **不碰不该提交的文件**：`.env`、私钥等敏感文件默认不勾选，也不能从这里提交。
- **可选 AI**：不配置接口时，用本地规则生成。配置 OpenAI 兼容接口后，优先让模型写说明，失败再退回本地规则。

## 支持情况

✅ 可用　🟡 有条件　❌ 不做

| 状态 | 功能 | 说明 |
| :---: | --- | --- |
| ✅ | 跟随 Desktop | 读取当前仓库和分支。窗口最小化时先打开它 |
| ✅ | 读取改动 | 未暂存、已暂存和未跟踪文件，含重命名 |
| ✅ | 生成说明 | 本地规则，符合 `type(scope): 描述` |
| ✅ | 写入 GitHub Desktop | 写入 Summary 和 Description。需要 Desktop 已打开，且停在 Changes |
| ✅ | 提交 | `git add` 选中文件后 `git commit`，钩子照常执行 |
| ✅ | 推送 | 已有上游则 `git push`，否则 `git push -u origin HEAD` |
| ✅ | 记住仓库 | 最近打开的仓库保存在本机，下次打开还在 |
| 🟡 | AI 生成 | 在「设置 → AI 设置」里填写接口地址、模型和 API Key 后启用 |
| 🟡 | 从源码运行 | 需要本机安装 Python 3 和 Git |
| ❌ | 强行推送 | 不会执行 `push --force` |
| ❌ | 跳过钩子 | 不会加 `--no-verify` |
| ❌ | 修改 Git 配置 | 不改 `git config`，作者信息用你自己的配置 |
| ❌ | 中文版 GitHub Desktop | 当前按英文界面的控件名称查找输入框 |

## 怎么用

**准备**

- Windows
- 已安装 [Git for Windows](https://git-scm.com/download/win)
- 已安装 [GitHub Desktop](https://desktop.github.com/)，并且提交框是英文（Summary / Description）
- 一个本地 Git 仓库

从源码运行或重新打包时，还需要 [Python 3](https://www.python.org/downloads/)。只双击 exe 则不需要。

1. **打开工具**

   双击 `dist\GitPushAuto.exe`。

   还没打包时，在仓库目录双击 `启动.bat`。它会自建虚拟环境、安装依赖并启动窗口。

2. **选仓库**

   默认是「跟随 Desktop」：打开工具后，它读取 GitHub Desktop 当前的仓库和分支。换项目后点「同步」，或直接点「生成说明」，会再读一次。

   它会在 `E:\` 和以前打开过的目录里按仓库名查找。同名文件夹不止一个时，先对当前分支；对不上再请你点一次，并记住这次选择。

   要自己指定目录，切到「手动选择」，再用「浏览」。

3. **生成说明**

   勾选要提交的文件，点「生成说明」。标题和正文都可以改。

   只改了 `src/pages/device/list.vue` 的布局时，本地规则会生成：

   ```text
   refactor: 调整设备列表布局

   调整了设备列表的页面结构。补充了卡片、缩略图和主内容。
   ```

4. **写入 GitHub Desktop**

   先在 GitHub Desktop 里打开同一个仓库的 Changes 页，再点「填入 GitHub Desktop」。写入时不要移动鼠标。写完后核对两个输入框，再点 Desktop 里的 Commit。

   不想经过 Desktop 时，用「提交」或「提交并推送」。

**快捷键**

| 按键 | 作用 |
| --- | --- |
| `F5` | 跟随模式下重新读取 Desktop；手动模式下刷新改动 |
| `Ctrl+G` | 生成说明 |
| `Ctrl+D` | 填入 GitHub Desktop |
| `Ctrl+Enter` | 提交并推送 |

**重新打包**

安装 Python 3 后，双击 `打包.bat`。完成后使用新的 `dist\GitPushAuto.exe`。

## 提交说明

标题只有一行：

```text
<type>(<scope>): <subject>
```

`type` 和 `scope` 用小写。`scope` 是模块名，不是文件路径；看不出模块就去掉括号。描述用中文祈使句，现在时，结尾不加句号，尽量不超过 50 个字。

| type | 什么时候用 | 示例 |
| --- | --- | --- |
| feat | 新功能 | `feat(login): 添加登录页` |
| fix | 修复缺陷 | `fix(api): 修复接口超时` |
| refactor | 重构，也包括页面布局调整 | `refactor(device): 调整设备列表布局` |
| perf | 确实在做性能优化 | `perf(cache): 提高缓存命中率` |
| docs / style / test / build / ci / chore / revert | 文档、纯格式、测试、构建、流水线、杂项、回退 | 见[推送规范](推送规范.md) |

界面和文案调整用 `refactor` 或 `feat`。只有性能变化才用 `perf`。升级依赖用 `build`，不要写成 `chore`。

不兼容变更勾选「不兼容变更」，标题会变成 `feat(api)!: ...`，正文里留 `BREAKING CHANGE:`。

完整约定、正例和反例在[推送规范](推送规范.md)。规范与 [Conventional Commits](https://www.conventionalcommits.org/zh-hans/v1.0.0/) 和 Angular 提交约定对齐。

本地规则看文件路径和 diff：新页面用 `feat`，布局调整用 `refactor`，只改文档、依赖、流水线或图片时用对应类型。分支名以 `feat/`、`fix/` 开头时，会作为类型参考。

要用模型生成时，打开「设置 → AI 设置」：

- 勾选「生成说明时优先使用 AI」
- 接口地址填 OpenAI 兼容地址，例如 `https://api.deepseek.com`
- 填写模型和 API Key

密钥只写在本机 `%APPDATA%\GitPushAuto\config.json`，不会进仓库。接口失败时，自动改用本地规则。

## 常见问题

**跟随不到当前仓库？**

先把 GitHub Desktop 从任务栏里打开，不要保持最小化。工具按仓库名在 `E:\` 和曾经打开过的目录里查找，并用当前分支区分同名文件夹。还是对不上时，切到「手动选择」浏览一次。

**必须开着 GitHub Desktop 吗？**

只有「填入 GitHub Desktop」需要它开着，并且当前页是 Changes。只生成说明，或用工具自己的「提交」「提交并推送」，不需要 Desktop。

**写入后 Desktop 里是空的？**

先确认窗口在前台、页签是 Changes，界面是英文。写入时不要移动鼠标。失败时点「复制」，手动粘贴到 Summary。

**一次改了很多模块，标题很笼统？**

本地规则会省略 `scope`，并提示这是多处改动。按模块分开勾选，再各生成一次，标题会更具体。跨模块的大改动也更适合拆成多次提交。

**会把 `.env` 提交上去吗？**

不会。`.env`、`.pem`、`.key` 等文件显示为「敏感」，不能勾选提交。

**推送需要登录怎么办？**

工具使用你已经配好的 Git 凭据。GitHub Desktop 或 Git Credential Manager 里登录过，一般可以直接推送。推送失败时，窗口里会显示 Git 的报错。

**和 Desktop 自带的 Copilot 生成有什么区别？**

Desktop 里的 Copilot 按钮按它自己的英文习惯写说明。这个工具按仓库里的中文推送规范写，并且可以在写入前改字。

## 工作原理

窗口通过 `git status`、`git diff` 和 `git log` 读取仓库，不修改 Git 配置。「跟随 Desktop」读取 GitHub Desktop 工具栏上的当前仓库名和分支，再按同名目录定位到本地仓库。

生成说明有两条路。未配置 AI 时，按文件角色和 diff 选择类型：页面路径变成 `scope`，例如 `src/pages/device/list.vue` 得到 `device` 和「设备列表」。配置了 AI 后，把文件列表和截断后的 diff 发给 OpenAI 兼容的 `chat/completions`，要求只返回规定的 JSON，再在本地拼成标题。

「填入 GitHub Desktop」会找到标题为 GitHub Desktop 的窗口，在「Create commit」区域定位 Summary 和 Description，把文字粘贴进去，让 Desktop 自己的输入框收到这次修改。提交和推送则对勾选的路径执行 `git commit` 和 `git push`，不使用 `--force`，也不跳过钩子。

```text
仓库改动 → 本地规则或 AI → 标题 + 正文
                              ├─ 粘贴到 GitHub Desktop
                              └─ git commit / git push
```
