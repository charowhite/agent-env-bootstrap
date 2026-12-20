if ($PSVersionTable.PSVersion.Major -lt 7) {
    throw 'Use PowerShell 7 (pwsh -NoProfile -File <script>) for agent-tools.'
}
$taskToolsRoot = Split-Path -Parent $PSScriptRoot
$taskConfig = Get-Content -LiteralPath (Join-Path $taskToolsRoot 'environment.json') -Raw -Encoding utf8 | ConvertFrom-Json
$taskUtf8 = [System.Text.UTF8Encoding]::new($false)
[Console]::InputEncoding = $taskUtf8
[Console]::OutputEncoding = $taskUtf8
$OutputEncoding = $taskUtf8
$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8'
$env:AGENT_TOOLS_HOME = $taskToolsRoot
