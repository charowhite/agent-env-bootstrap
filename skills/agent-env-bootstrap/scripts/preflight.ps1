# preflight.ps1 - Read-only Windows 11 agent environment discovery (100% ASCII, PS 5.1+ compatible)
param(
    [string]$TargetHome = $HOME
)

$ErrorActionPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)

function Find-WhereCandidates([string]$Name) {
    $whereExe = Join-Path $env:SystemRoot 'System32\where.exe'
    if (-not (Test-Path -LiteralPath $whereExe)) { return @() }
    $out = & $whereExe $Name 2>$null
    if ($LASTEXITCODE -ne 0 -or -not $out) { return @() }
    return @($out | ForEach-Object { $_.Trim() } | Where-Object { $_ -ne '' })
}

function Test-RealPython([string]$ExePath) {
    if (-not $ExePath -or -not (Test-Path -LiteralPath $ExePath -PathType Leaf)) { return $null }
    if ($ExePath -match '\\Microsoft\\WindowsApps\\python') { return $null }
    $verOut = & $ExePath -B -X utf8 -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}')" 2>$null
    if ($LASTEXITCODE -ne 0 -or -not $verOut) { return $null }
    $verStr = ($verOut | Select-Object -First 1).Trim()
    $parts = $verStr.Split('.')
    if ($parts.Count -lt 2) { return $null }
    $maj = [int]$parts[0]
    $min = [int]$parts[1]
    if ($maj -lt 3 -or ($maj -eq 3 -and $min -lt 11)) { return $null }
    return [ordered]@{
        path    = $ExePath
        version = $verStr
        minor   = $min
    }
}

function Discover-Python {
    $candidates = New-Object System.Collections.Generic.List[string]
    $pyLauncher = Join-Path $env:SystemRoot 'py.exe'
    if (-not (Test-Path -LiteralPath $pyLauncher)) {
        $pyLauncher = (Find-WhereCandidates 'py.exe' | Select-Object -First 1)
    }
    if ($pyLauncher -and (Test-Path -LiteralPath $pyLauncher)) {
        $pyList = & $pyLauncher -0p 2>$null
        foreach ($line in @($pyList)) {
            if ($line -match '([A-Za-z]:\\.+python\.exe)\s*$') {
                $candidates.Add($Matches[1].Trim())
            }
        }
    }
    $localProgs = Join-Path $TargetHome 'AppData\Local\Programs\Python'
    foreach ($ver in @('Python312', 'Python313', 'Python311', 'Python314')) {
        $candidates.Add((Join-Path $localProgs "$ver\python.exe"))
        $candidates.Add("C:\Program Files\$ver\python.exe")
        $candidates.Add("C:\$ver\python.exe")
    }
    $candidates.Add((Join-Path $TargetHome 'scoop\apps\python\current\python.exe'))
    foreach ($w in (Find-WhereCandidates 'python.exe')) { $candidates.Add($w) }

    $valid = @()
    $seen = @{}
    foreach ($c in $candidates) {
        if (-not $c) { continue }
        $key = $c.ToLowerInvariant()
        if ($seen.ContainsKey($key)) { continue }
        $seen[$key] = $true
        $res = Test-RealPython $c
        if ($res) { $valid += $res }
    }
    if ($valid.Count -eq 0) { return $null }
    # Prefer 3.12 first (most mature wheel support), then highest minor >= 11
    $preferred = $valid | Where-Object { $_.minor -eq 12 } | Select-Object -First 1
    if ($preferred) { return $preferred }
    return ($valid | Sort-Object -Property minor -Descending | Select-Object -First 1)
}

function Discover-Pwsh {
    $candidates = @(
        (Join-Path $TargetHome 'AppData\Local\Microsoft\WindowsApps\pwsh.exe'),
        'C:\Program Files\PowerShell\7\pwsh.exe',
        (Join-Path $TargetHome 'scoop\apps\pwsh\current\pwsh.exe')
    ) + (Find-WhereCandidates 'pwsh.exe')

    $seen = @{}
    foreach ($c in $candidates) {
        if (-not $c) { continue }
        $key = $c.ToLowerInvariant()
        if ($seen.ContainsKey($key)) { continue }
        $seen[$key] = $true
        if (-not (Test-Path -LiteralPath $c -PathType Leaf)) { continue }
        $ver = & $c -NoLogo -NoProfile -NonInteractive -Command '$PSVersionTable.PSVersion.ToString()' 2>$null
        if ($LASTEXITCODE -eq 0 -and $ver -and ($ver.Trim() -like '7.*')) {
            return [ordered]@{ path = $c; version = $ver.Trim() }
        }
    }
    return $null
}

function Discover-Ripgrep {
    $localApp = Join-Path $TargetHome 'AppData\Local\Programs'
    $candidates = @(
        (Join-Path $TargetHome '.agent-tools\bin\rg.exe')
    ) + (Find-WhereCandidates 'rg.exe') + @(
        (Join-Path $localApp 'Antigravity\resources\app\node_modules\@vscode\ripgrep\bin\rg.exe'),
        (Join-Path $localApp 'cursor\resources\app\node_modules\@vscode\ripgrep\bin\rg.exe'),
        (Join-Path $localApp 'Microsoft VS Code\resources\app\node_modules\@vscode\ripgrep\bin\rg.exe'),
        'C:\Program Files\Microsoft VS Code\resources\app\node_modules\@vscode\ripgrep\bin\rg.exe',
        (Join-Path $TargetHome 'scoop\apps\ripgrep\current\rg.exe')
    )

    $seen = @{}
    foreach ($c in $candidates) {
        if (-not $c) { continue }
        $key = $c.ToLowerInvariant()
        if ($seen.ContainsKey($key)) { continue }
        $seen[$key] = $true
        if (-not (Test-Path -LiteralPath $c -PathType Leaf)) { continue }
        $ver = & $c --version 2>$null
        if ($LASTEXITCODE -eq 0 -and $ver) {
            return [ordered]@{
                path    = $c
                version = ($ver | Select-Object -First 1).Trim()
            }
        }
    }
    return $null
}

function Discover-Git {
    $gitCandidates = @(
        'C:\Program Files\Git\cmd\git.exe',
        'C:\Program Files (x86)\Git\cmd\git.exe',
        (Join-Path $TargetHome 'scoop\apps\git\current\cmd\git.exe')
    ) + (Find-WhereCandidates 'git.exe')

    $gitExe = $null
    $gitVer = $null
    foreach ($c in $gitCandidates) {
        if ($c -and (Test-Path -LiteralPath $c -PathType Leaf)) {
            $v = & $c --version 2>$null
            if ($LASTEXITCODE -eq 0 -and $v) {
                $gitExe = $c
                $gitVer = ($v | Select-Object -First 1).Trim()
                break
            }
        }
    }

    $bashCandidates = @(
        'C:\Program Files\Git\bin\bash.exe',
        'C:\Program Files (x86)\Git\bin\bash.exe',
        (Join-Path $TargetHome 'scoop\apps\git\current\bin\bash.exe')
    )
    if ($gitExe) {
        $gitRoot = Split-Path -Parent (Split-Path -Parent $gitExe)
        $bashCandidates = @((Join-Path $gitRoot 'bin\bash.exe')) + $bashCandidates
    }
    $bashExe = $null
    foreach ($b in $bashCandidates) {
        if ($b -and (Test-Path -LiteralPath $b -PathType Leaf)) {
            $bashExe = $b
            break
        }
    }

    return [ordered]@{
        git_exe  = $gitExe
        version  = $gitVer
        git_bash = $bashExe
    }
}

function Discover-Wsl {
    $wslExe = Join-Path $env:SystemRoot 'System32\wsl.exe'
    if (-not (Test-Path -LiteralPath $wslExe -PathType Leaf)) {
        return [ordered]@{ available = $false; wsl_exe = $null; distros = @(); recommended_distro = $null; current_default = $null }
    }

    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $wslExe
    $psi.Arguments = '--list --quiet'
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.UseShellExecute = $false
    $psi.CreateNoWindow = $true

    $distros = @()
    try {
        $proc = [System.Diagnostics.Process]::Start($psi)
        $ms = New-Object System.IO.MemoryStream
        $proc.StandardOutput.BaseStream.CopyTo($ms)
        $exited = $proc.WaitForExit(4000)
        if ($proc.ExitCode -eq 0 -and $ms.Length -gt 0) {
            $txt = [System.Text.Encoding]::Unicode.GetString($ms.ToArray())
            $distros = @($txt -split "`r?`n" | ForEach-Object { ($_ -replace "`0", '').Trim() } | Where-Object { $_ -ne '' })
        }
    } catch {}

    $currentDefault = $null
    $lxssPath = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Lxss'
    if (Test-Path -LiteralPath $lxssPath) {
        $defGuid = (Get-ItemProperty -LiteralPath $lxssPath -Name 'DefaultDistribution' -ErrorAction SilentlyContinue).DefaultDistribution
        if ($defGuid) {
            $subKey = Join-Path $lxssPath $defGuid
            if (Test-Path -LiteralPath $subKey) {
                $currentDefault = (Get-ItemProperty -LiteralPath $subKey -Name 'DistributionName' -ErrorAction SilentlyContinue).DistributionName
            }
        }
    }

    $linuxDistros = @($distros | Where-Object { $_ -notlike 'docker-desktop*' })
    $rec = $null
    if ($linuxDistros -contains 'Ubuntu-24.04') { $rec = 'Ubuntu-24.04' }
    elseif ($linuxDistros.Count -gt 0) {
        $ub = $linuxDistros | Where-Object { $_ -like 'Ubuntu*' } | Select-Object -First 1
        $rec = if ($ub) { $ub } else { $linuxDistros[0] }
    }

    return [ordered]@{
        available          = ($linuxDistros.Count -gt 0)
        wsl_exe            = $wslExe
        distros            = $distros
        linux_distros      = $linuxDistros
        recommended_distro = $rec
        current_default    = $currentDefault
    }
}

function Discover-Docker {
    $candidates = @(
        'C:\Program Files\Docker\Docker\resources\bin\docker.exe'
    ) + (Find-WhereCandidates 'docker.exe')
    foreach ($c in $candidates) {
        if ($c -and (Test-Path -LiteralPath $c -PathType Leaf)) {
            return [ordered]@{ available = $true; path = $c }
        }
    }
    return [ordered]@{ available = $false; path = $null }
}

function Discover-Agents {
    $defs = @(
        [ordered]@{ id = 'gemini'; name = 'Gemini / Antigravity'; dir = (Join-Path $TargetHome '.gemini'); rule_file = (Join-Path $TargetHome '.gemini\GEMINI.md') },
        [ordered]@{ id = 'codex';  name = 'OpenAI Codex';         dir = (Join-Path $TargetHome '.codex');  rule_file = (Join-Path $TargetHome '.codex\AGENTS.md'); config_file = (Join-Path $TargetHome '.codex\config.toml') },
        [ordered]@{ id = 'claude'; name = 'Claude Code';          dir = (Join-Path $TargetHome '.claude'); rule_file = (Join-Path $TargetHome '.claude\CLAUDE.md'); config_file = (Join-Path $TargetHome '.claude\settings.json') },
        [ordered]@{ id = 'cursor'; name = 'Cursor';               dir = (Join-Path $TargetHome '.cursor'); rule_file = $null }
    )
    $out = @()
    foreach ($d in $defs) {
        $dirExists = Test-Path -LiteralPath $d.dir -PathType Container
        $ruleExists = if ($d.rule_file) { Test-Path -LiteralPath $d.rule_file -PathType Leaf } else { $false }
        $out += [ordered]@{
            id          = $d.id
            name        = $d.name
            detected    = $dirExists
            dir         = $d.dir
            rule_file   = $d.rule_file
            rule_exists = $ruleExists
        }
    }
    return $out
}

$py = Discover-Python
$pwsh = Discover-Pwsh
$rg = Discover-Ripgrep
$git = Discover-Git
$wsl = Discover-Wsl
$docker = Discover-Docker
$winget = (Find-WhereCandidates 'winget.exe' | Select-Object -First 1)
$agents = Discover-Agents

$missingCore = @()
$installCmds = [ordered]@{}

if (-not $py) {
    $missingCore += 'python_3_11_plus'
    $installCmds['python_3_11_plus'] = 'winget install --id Python.Python.3.12 -e --source winget --accept-package-agreements --accept-source-agreements'
}
if (-not $pwsh) {
    $missingCore += 'powershell_7'
    $installCmds['powershell_7'] = 'winget install --id Microsoft.PowerShell -e --source winget --accept-package-agreements --accept-source-agreements'
}
if (-not $rg) {
    $missingCore += 'ripgrep'
    $installCmds['ripgrep'] = 'winget install --id BurntSushi.ripgrep.MSVC -e --source winget --accept-package-agreements --accept-source-agreements'
}

$missingOptional = @()
if (-not $git.git_bash) {
    $missingOptional += 'git_for_windows'
    $installCmds['git_for_windows'] = 'winget install --id Git.Git -e --source winget --accept-package-agreements --accept-source-agreements'
}
if (-not $wsl.available) {
    $missingOptional += 'wsl_ubuntu'
    $installCmds['wsl_ubuntu'] = 'wsl --install -d Ubuntu-24.04'
}
if (-not $docker.available) {
    $missingOptional += 'docker_desktop'
    $installCmds['docker_desktop'] = 'winget install --id Docker.DockerDesktop -e --source winget --accept-package-agreements --accept-source-agreements'
}

$report = [ordered]@{
    os                = [System.Environment]::OSVersion.VersionString
    ps_host_version   = $PSVersionTable.PSVersion.ToString()
    target_home       = $TargetHome
    tools_root        = (Join-Path $TargetHome '.agent-tools')
    winget_available  = [bool]$winget
    winget_path       = $winget
    ready_to_install  = ($missingCore.Count -eq 0)
    missing_core      = $missingCore
    missing_optional  = $missingOptional
    install_commands  = $installCmds
    detected          = [ordered]@{
        python = $py
        pwsh   = $pwsh
        rg     = $rg
        git    = $git
        wsl    = $wsl
        docker = $docker
    }
    agents            = $agents
}

$report | ConvertTo-Json -Depth 6
