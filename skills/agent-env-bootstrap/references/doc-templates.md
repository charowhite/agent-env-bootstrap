# 双层环境引导文档（`START_HERE.md` 与 `ENVIRONMENT.md`）设计规范

本参考文档说明 `install_env.py` 在目标机器 `~/.agent-tools/` 下动态生成的两份核心文档的职责分工与弹性裁剪规则。

---

## 一、为什么要拆成「快速入口 + 详细参考」双层结构？

AI Agent 每次执行本机命令时的上下文窗口非常宝贵：
- **90% 的日常任务**只需要知道：“本机有哪些封装好的稳定命令入口、第一次怎么自检、哪个命令对应哪类任务、常见错误码代表什么”——这由 **`START_HERE.md`（约 55 行）** 承担，全局规则直接指向它。
- **10% 的复杂边缘场景**（多层引号/JSON/长 stdin 需要走 `agent-exec` 结构化请求、查阅 `.venv` 寻址细节、确认 `rg.exe` 来源哈希、或需要执行快照回退）才按 `START_HERE.md` 末尾指针继续按需读取 **`ENVIRONMENT.md`（约 70 行）**。

这种渐进式披露既防止全局规则本身膨胀到上百行，又确保 Agent 在碰到引号/编码难题时有权威的本机契约可查。

---

## 二、`START_HERE.md` 必备六要素（动态注入当前机器实测值）

1. **主机身份与共享根目录**：明确声明 `Windows 11` 与当前用户真实的 `<HOME>\.agent-tools` 绝对路径，以及“项目已有明确工具链、虚拟环境或应用专用依赖优先”。
2. **首次接入单行自检命令**：给出带 `<实测 pwsh.exe 绝对路径>` 与 `<ROOT>\bin\agent-doctor.ps1` 的完整命令，确保即使当前 Agent 会话尚未继承新 `PATH` 也能一次跑通；同时强调“不要每个任务都重复运行”。
3. **任务 → 入口路由表**：
   - `agent-python` / `agent-pip`（绑定同一解释器，`.venv` 优先 → `VIRTUAL_ENV` → 本机实测 Python `3.X`）
   - `agent-pwsh`（无 Profile、非交互 PowerShell 7）
   - `rg`（稳定 ripgrep）
   - `agent-bash` / `agent-wsl` / `agent-doctor --require-docker`（**弹性裁剪**：若本机未安装 Git Bash、WSL 或 Docker，表格内如实标注“本机暂未安装，按需安装后重跑安装器启用”，绝不写出当前机器不存在的假入口误导 Agent！）
   - `agent-exec request.json`（复杂参数、JSON 或 stdin）
4. **未重启会话的完整路径回退示例**：展示 `& '<ROOT>\bin\agent-python.ps1'` 调用方式。
5. **标准错误码字典**：
   - `124`：执行超时（先查状态再决定是否重试，防重复副作用）；
   - `126` 且 `encoding_errors` 非空：输出非 UTF-8 解码失败（检查旧 GBK 数据源或改走文件输出）；
   - `rg` 返回 `1`：无匹配结果（非程序故障）。
6. **文件安全底线与二级指针**：强调 `-LiteralPath`、禁批量删除（一次只删一个明确路径文件），末尾指向 `<ROOT>\ENVIRONMENT.md`。

---

## 三、`ENVIRONMENT.md` 必备五要素

1. **8 个入口的精确语义表**：`agent-python`、`agent-pip`、`agent-pwsh`、`agent-bash`、`agent-wsl`、`agent-exec`、`agent-doctor`（含 `--require-docker` / `--require-wsl`）、`agent-launch`。
2. **作用域边界声明**：说明 UTF-8 与 `AGENT_*` 环境变量仅注入在 Agent 配置与包装入口内，未改动全系统默认设置，未替换系统裸 `python` / `pip` / `py`。
3. **`agent-exec` 请求与响应 JSON 契约**：
   - 输入支持 `@python`、`@pwsh`、`@rg` 或底层 `.exe` 绝对路径（明确拒绝 `.cmd` / `.bat`），支持 `args` 字符串数组、`cwd`、`stdin`、`timeout_seconds`（`(0, 3600]`，默认 `30`）、`output_limit`（`[100, 200000]`，默认 `20000`）。
   - 输出含 `exit_code`、`process_exit_code`、`stdout`、`stderr`、`stdout_truncated`、`stderr_truncated`、`encoding_errors`、`timed_out`。
4. **工具溯源与 WSL / Docker 约定**：说明 `ripgrep-provenance.json`、`wsl.exe` 重定向时的 UTF-16LE 自动解码，以及 Docker 仅探活本地命名管道 `npipe:////./pipe/dockerDesktopLinuxEngine`（绝不误连继承的远程 Docker 主机）。
5. **精确到本次快照时间戳的回退命令**：给出使用实测 Python 路径调用 `restore.py <最新 state.json>` 进行只读预检与 `--apply` 恢复的完整命令。
