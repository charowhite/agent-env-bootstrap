# Agent Env Bootstrap — Windows 11 本机 Agent 命令环境与全局规则自举技能

一套让 AI Coding Agent 在**任意新 Windows 11 机器**上自动完成本机命令环境勘测、缺失依赖引导补装、`~/.agent-tools` UTF-8 统一命令入口部署、双层环境文档（快速入口 `START_HERE.md` + 详细参考 `ENVIRONMENT.md`）动态生成，以及多客户端《全局行为准则》幂等配置的独立技能包。

---

## 一、快速挂载到本机通用技能目录

克隆本仓库后，使用 Node（或手动创建目录 Junction）将技能挂载到跨 Agent 通用目录 `~/.agents/skills/`：

```powershell
git clone <your-repo-url> "$HOME\.agents\skill-repos\agent-env-bootstrap"
node "$HOME\.agents\skill-repos\agent-env-bootstrap\scripts\mount-skill.mjs" install
```

> 若新机器尚未安装 Node.js，也可直接在 PowerShell 中运行一句原生挂载命令：
> `New-Item -ItemType Junction -Path "$HOME\.agents\skills\agent-env-bootstrap" -Target "$HOME\.agents\skill-repos\agent-env-bootstrap\skills\agent-env-bootstrap"`

---

## 二、解决的五大 Windows 11 Agent 顽疾

1. **控制台与管道编码静默损坏**：Windows 默认代码页常导致 Python 子进程或管道中文/Emoji 乱码甚至在退出码为 `0` 时写坏数据。通过 `agent-*` 入口与客户端作用域 `PYTHONUTF8=1` 统一 UTF-8，且 `agent-exec` 遇到非 UTF-8（如旧 GBK）输出时显式返回退出码 `126` 报警，**绝不污染系统全局注册表环境变量**。
2. **多层 Shell 引号逃逸灾难**：PowerShell 5.1、`pwsh` 7、`cmd.exe`、Git Bash 混用时含空格/双引号/`$`/换行的参数极易变形。提供 `agent-pwsh` 固定无 Profile 的 PowerShell 7，并提供 `agent-exec request.json` 以纯 JSON 数组直传底层可执行文件（显式拦截 `.cmd`/`.bat` 批处理二次解析）。
3. **Python 虚拟环境与 `pip` 错位**：`agent-python` 与 `agent-pip` 共用同一寻址逻辑——从当前目录向上查找 `.venv\Scripts\python.exe`（到 `.git` 根目录即止），其次取活动 `VIRTUAL_ENV`，最后回落本机实测 Python 3.11+（自动剔除 `WindowsApps` 商店空壳）。
4. **双层渐进式环境文档**：按当前机器真实探测路径与实装组件动态生成 `~/.agent-tools/START_HERE.md`（快速命令路由表）与 `~/.agent-tools/ENVIRONMENT.md`（详细契约与快照回退说明），任何新接入 Agent 读 50 行即可选对命令。
5. **多客户端《全局行为准则》幂等同步 + 零删除快照回退**：自动备份原配置（记录前后 SHA-256），以 `<!-- agent-tools:begin/end -->` 与 `<!-- agent-global-rules:begin/end -->` 标记块幂等写入 `~/.gemini/GEMINI.md`、`~/.codex/AGENTS.md`（含 `config.toml`）、`~/.claude/CLAUDE.md`（含 `settings.json`）与 Cursor 规则模板；附带 `restore.py` 支持只读预检与零文件删除回退。

---

## 三、仓库结构

```text
agent-env-bootstrap/
├── .gitattributes                         # * -text 跨机器字节保真
├── .gitignore
├── README.md
├── scripts/
│   └── mount-skill.mjs                    # 一键挂载技能到 ~/.agents/skills/
└── skills/
    └── agent-env-bootstrap/
        ├── SKILL.md                       # Agent 五步执行规程（预检 -> 确认补装 -> 部署 -> 全局规则 -> 12项实测）
        ├── scripts/
        │   ├── preflight.ps1              # 纯 ASCII、兼容原生 PS 5.1 的零前置只读机器勘测器
        │   ├── install_env.py             # 自适应环境安装器、双层文档渲染器与全局规则合并器
        │   ├── verify_env.py              # 12 项真实管道/超时/GBK拦截/.venv/回退预检端到端验收套件
        │   └── runtime/
        │       ├── agent_tools.py         # 部署到 ~/.agent-tools/ 的零三方依赖运行时核心
        │       ├── bootstrap.ps1          # 部署到 ~/.agent-tools/bin/ 的纯 ASCII PWSH 7 编码引导
        │       └── restore.py             # 部署到 ~/.agent-tools/ 的哈希校验零删除快照回退器
        └── references/
            ├── doc-templates.md           # START_HERE.md 与 ENVIRONMENT.md 双层文档结构与弹性裁剪规范
            └── global-rules-spec.md       # 《全局行为准则》四模块条款与多客户端配置合并规范
```

---

## 四、许可证（License）

本仓库采用 **[MIT + NO CLAUDE License (MITNC-1.0)](./LICENSE)**（`SPDX-License-Identifier: LicenseRef-MITNC-1.0`）授权：对除 Anthropic, PBC 及其关联实体、爬虫、训练管线与旗下模型（Claude 等）之外的所有个人与组织授予标准 MIT 宽松许可。
