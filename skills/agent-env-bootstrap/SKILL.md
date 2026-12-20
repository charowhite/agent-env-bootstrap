---
name: agent-env-bootstrap
description: >-
  Windows 11 本机 Agent 友好命令环境自举与全局规则初始化技能。自动勘测新机器上的 Python 3.11+、PowerShell 7、ripgrep、Git Bash、WSL 与 Docker，引导用户确认并通过 winget 补装缺失组件；在 ~/.agent-tools 部署统一 UTF-8 命令入口（agent-python/pip/pwsh/bash/wsl/exec/doctor/launch）与零删除回退快照，按实测路径动态生成快速入口 START_HERE.md 与详细参考 ENVIRONMENT.md，并为 Gemini/Antigravity、Codex、Claude Code、Cursor 幂等配置《全局行为准则》与环境入口。当用户要求在新机器配置或完善本机 Agent 运行环境、生成环境引导文档或同步全局 Agent 规则时使用。
---

# Windows 11 本机 Agent 环境自举与全局规则配置（Agent Env Bootstrap）

本技能用于将一台全新或未标准化的 **Windows 11** 主机改造为对所有 AI Coding Agent（Gemini / Antigravity、Codex、Claude Code、Cursor 等）高度友好的标准命令环境，且**不污染系统全局注册表 `PYTHONUTF8`、不劫持裸 `python`/`pip`、不覆盖用户既有配置、不执行任何批量删除**。

详细文档模板规范见 [doc-templates.md](./references/doc-templates.md)；《全局行为准则》与各客户端合并规范见 [global-rules-spec.md](./references/global-rules-spec.md)。

---

## 核心执行五步闭环（严格按序，未经确认不得改动主机环境）

### 第 1 步：运行零前置只读机器预检（`preflight.ps1`）

新机器可能尚未安装 Python 或 PowerShell 7。第一步必须使用 Windows 11 原生自带的 `powershell.exe` 运行纯 ASCII 预检脚本（全程只读，零修改）：

```powershell
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "<本技能目录>\scripts\preflight.ps1"
```

解析输出的 JSON，重点核查四组事实：
1. **核心必需项（`missing_core`）**：
   - `python_3_11_plus`（真实 Python ≥ 3.11，脚本已自动过滤 `WindowsApps\python*.exe` 商店空壳，优先选 3.12）；
   - `powershell_7`（`pwsh.exe` 7.x）；
   - `ripgrep`（`rg.exe`：脚本会自动检索 PATH 及 VS Code / Cursor / Antigravity 内置的 `rg.exe` 复用，找不到才列为缺失）。
2. **可选增强项（`missing_optional`）**：`git_for_windows`（供 `agent-bash`）、`wsl_ubuntu`（供 `agent-wsl`）、`docker_desktop`（供 `agent-doctor --require-docker`）。**可选组件缺失绝不阻塞主环境安装**，文档与 `agent-doctor` 会按实况弹性适配。
3. **本机已检测到的 Agent 客户端（`agents`）**：`~/.gemini`、`~/.codex`、`~/.claude`、`~/.cursor` 哪些已存在、哪些已有全局规则文件。
4. **`winget_available` 与 `install_commands`**：对应缺失项的精确安装命令。

---

### 第 2 步：向用户汇报勘测报告与拟变更清单（必过人工确认闸门）

在执行任何软件安装或写入 `~/.agent-tools` / 全局规则前，**必须先向用户清晰展示**：
1. **已就绪组件与路径**（Python、PowerShell 7、`rg.exe` 来源、Git Bash、WSL 发行版、Docker）；
2. **缺失组件及补装建议**：
   - 若 `missing_core` 非空：列出 `install_commands` 中的精确 `winget` 命令，请用户确认是否授权立即执行安装；
   - 若 `missing_optional` 非空：询问用户是“暂不安装、按现有组件弹性配置”还是“一并确认安装”；
3. **拟配置的目标 Agent 全局规则范围**：默认 `auto`（所有已检测到配置目录的客户端，若新机均未建目录则默认铺设 `gemini,codex,claude`），并说明将幂等注入 **《全局行为准则》+ `<!-- agent-tools:begin/end -->` 命令环境块**（原文件自动备份至 `~/.agent-tools/backups/<时间戳>/`）。

> **经用户确认补装缺失组件时**：逐条执行用户批准的 `winget install ...`（注意 WSL 首次 `wsl --install` 可能需重启系统才能生效；若需重启，先完成其余 Windows 原生组件部署并明确提示重启后补跑一次 `install_env.py` 即可幂等接上 WSL）。补装完成后**重新跑一次 `preflight.ps1`** 确认 `ready_to_install: true`。

---

### 第 3 步：快照备份、部署 `~/.agent-tools` 并动态生成双层文档（`install_env.py`）

使用 `preflight.ps1` 探测出的真实 Python 3.11+ 解释器执行自适应安装器：

```powershell
& "<探测到的 python.exe 完整路径>" -B -X utf8 "<本技能目录>\scripts\install_env.py" --agents auto
```

常用可选参数（按用户在第 2 步的拍板选用）：
- `--agents all` 或 `--agents gemini,codex,claude`：显式指定要写入全局规则的客户端（即使该客户端尚未首次启动建目录也提前铺好）；
- `--env-block-only`：仅注入 `<!-- agent-tools:begin/end -->` 命令环境与禁批量删除块，不注入沟通风格等通用准则（默认**不加此参数**，即默认带上完整《全局行为准则》）；
- `--cursor-project "<项目路径>"`：额外为指定项目生成 `.cursor/rules/agent-environment.mdc`；
- `--no-wsl-default-switch`：即使检测到当前 WSL 默认发行版是 `docker-desktop` 也不自动切换为 Linux 发行版。

`install_env.py` 会原子化完成以下工作：
1. **写前快照**：任何将被修改的既有文件先备份到 `~/.agent-tools/backups/<timestamp>/file-NNN.bak`，记录修改前后 SHA-256 及原用户 `PATH` / WSL 默认值到 `state.json`。
2. **部署运行时与统一入口**：生成 `environment.json`、`agent_tools.py`、`restore.py`、`bin/bootstrap.ps1`、`bin/agent-{python,pip,pwsh,bash,wsl,doctor,exec,launch}.ps1`，并将稳定 `rg.exe` 复制到 `bin/rg.exe`（在 `ripgrep-provenance.json` 记录来源与 SHA-256）。
3. **动态生成双层说明文档**：按当前机器真实路径与实有工具生成 `~/.agent-tools/START_HERE.md`（快速任务选择表与排障码）和 `~/.agent-tools/ENVIRONMENT.md`（详细行为、`agent-exec` 请求格式与本次快照精确回退命令）。
4. **同步全局规则与作用域环境变量**（详见 [global-rules-spec.md](./references/global-rules-spec.md)）：
   - `~/.gemini/GEMINI.md`、`~/.codex/AGENTS.md`、`~/.claude/CLAUDE.md`：幂等注入《全局行为准则》与 `START_HERE.md` 引用块；
   - `~/.codex/config.toml`：在 `[shell_environment_policy.set]` 写入 `PYTHONUTF8=1` 等变量，并用 `tomllib` 做 AST 往返一致性校验；
   - `~/.claude/settings.json`：在 `"env"` 合并上述变量，保留其余全部键；
   - `~/.agent-tools/templates/cursor-agent-environment.mdc`：生成可复用的 Cursor 规则模板。
5. **更新用户 `PATH`**：将 `~/.agent-tools/bin` 前置加入 `HKCU\Environment\Path` 并向 Explorer 广播 `WM_SETTINGCHANGE`。

---

### 第 4 步：执行 12 项端到端实测验收与回退预检（`verify_env.py`）

安装完成后，**必须立即运行实测验收套件**（不得只看安装器退出码为 0 就宣告完成）：

```powershell
& "<探测到的 python.exe 完整路径>" -B -X utf8 "<本技能目录>\scripts\verify_env.py"
```

确认全部 **12 项** 检查均为 `"status": "pass"`：
1. PowerShell 7 入口复杂参数（中文 + Emoji + 空串 + 嵌套引号 + 空格路径 + `$literal&value` + 换行）无损往返；
2. 真实 PowerShell 管道 `'中文🙂' | agent-python` UTF-8 无损往返；
3. `agent-exec` 结构化 JSON 调用保留首尾空白与多行换行；
4. 非零退出码与 `stderr` 原样透传；
5. 超时精确返回退出码 `124` 且 `timed_out: true`；
6. 子进程输出旧 GBK 字节且退出码为 `0` 时，强制转为退出码 `126` 并标记 `encoding_errors: ["stdout"]`（杜绝静默乱码）；
7. 含空格路径的嵌套项目子目录自动向上命中 `.venv\Scripts\python.exe`（在 `.git` 处止步），且 `agent-python` 与 `agent-pip` 解释器严格一致；
8. `agent-launch` 通用启动器正确赋予子进程 UTF-8 模式；
9. `agent-doctor` 只读体检通过，且 `--require-docker` 能随 Docker 实际状态正确切换结果；
10. 注册表 `HKCU` / `HKLM` 未被写入全局 `PYTHONUTF8` / `PYTHONIOENCODING`（严格保持 Agent 作用域隔离）；
11. `START_HERE.md`、`ENVIRONMENT.md` 与已配置的全局规则文件均精确锚定当前主机 `~/.agent-tools` 路径；
12. `restore.py` 对本次生成的 `backups/<timestamp>/state.json` 只读回退预检返回 `"restorable": true`。

---

### 第 5 步：交付摘要汇报

向用户输出简洁明了的交付结果：
1. **安装根目录与双层文档链接**：`~/.agent-tools/START_HERE.md`（快速入口）与 `~/.agent-tools/ENVIRONMENT.md`（详细参考）；
2. **已同步全局规则的客户端列表**及提示：**已打开的 IDE / Agent 终端需重启一次以继承新用户 `PATH` 与新全局配置**（未重启前可直接用完整 `.ps1` 路径调用）；
3. **本次回退快照路径与只读预检命令**：明确告知如需撤销配置，可先跑只读预检，追加 `--apply` 即可无损恢复原配置与 `PATH`（全程零文件删除）。

---

## 安全红线（任何时候不得违反）

- **禁止批量删除文件或目录**：无论安装、清理还是回退，严禁调用 `Remove-Item -Recurse`、`rm -rf`、`rd /s`、`del /s`；临时验收目录仅限系统 `tempfile.TemporaryDirectory` 自管理沙箱，对用户目录实行零批量删除。
- **禁止污染系统全局 Python 编码**：`PYTHONUTF8=1` 只能存在于 `agent-*` 入口与 Agent 专属配置文件中，绝不写入 Windows 系统/用户全局环境变量表（避免破坏宿主机器上依赖本地 ANSI/GBK 代码页的旧软件）。
- **`.ps1` 脚本保持纯 ASCII**：所有生成的 `.ps1` 文件不得包含非 ASCII 字符，防止无 BOM UTF-8 被 Windows PowerShell 5.1 按本地代码页误读静默失败。
