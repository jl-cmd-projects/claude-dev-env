[CmdletBinding(DefaultParameterSetName = 'Install')]
param(
    [Parameter(ParameterSetName = 'Install')]
    [string]$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..\..')).Path,

    [Parameter(ParameterSetName = 'Install')]
    [Parameter(ParameterSetName = 'Status')]
    [Parameter(ParameterSetName = 'Pause')]
    [Parameter(ParameterSetName = 'Resume')]
    [string]$DataDir = (Join-Path $HOME 'cde-nightly-training'),

    [Parameter(ParameterSetName = 'Install')]
    [string]$StartTime = '02:00',

    [Parameter(ParameterSetName = 'Install')]
    [int]$PairsPerVerdict = 200,

    [Parameter(ParameterSetName = 'Install')]
    [int]$MaxVerdicts = 2,

    [Parameter(ParameterSetName = 'Install')]
    [decimal]$MaxSpendPerAccountUsd = 2.00,

    [Parameter(ParameterSetName = 'Install')]
    [string]$DockerImage = '',

    [Parameter(ParameterSetName = 'Status', Mandatory = $true)]
    [switch]$Status,

    [Parameter(ParameterSetName = 'Remove', Mandatory = $true)]
    [switch]$Remove,

    [Parameter(ParameterSetName = 'Pause', Mandatory = $true)]
    [switch]$Pause,

    [Parameter(ParameterSetName = 'Pause')]
    [string]$Reason = 'paused by user',

    [Parameter(ParameterSetName = 'Resume', Mandatory = $true)]
    [switch]$Resume,

    [Parameter(ParameterSetName = 'Install')]
    [Parameter(ParameterSetName = 'Remove')]
    [switch]$NoElevate
)

$ErrorActionPreference = 'Stop'
$TaskName = 'ClaudeDevEnv-NightlySetupTraining'
$StateDir = Join-Path $DataDir 'nightly-state'
$PauseFile = Join-Path $StateDir 'PAUSE'

function Test-IsAdministrator {
    $Identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $Principal = [Security.Principal.WindowsPrincipal]::new($Identity)
    return $Principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Format-NativeArg {
    param(
        [AllowEmptyString()]
        [string]$Value
    )
    if ($null -eq $Value -or $Value.Length -eq 0) {
        return '""'
    }
    if ($Value -notmatch '[\s"]') {
        return $Value
    }
    $Escaped = [regex]::Replace($Value, '(\\*)"', '$1$1\"')
    $Escaped = [regex]::Replace($Escaped, '(\\+)$', '$1$1')
    return '"' + $Escaped + '"'
}

function Invoke-ElevatedSelf {
    param(
        [hashtable]$BoundParams
    )
    $ShellCmd = Get-Command pwsh -ErrorAction SilentlyContinue
    if (-not $ShellCmd) {
        $ShellCmd = Get-Command powershell.exe -ErrorAction Stop
    }
    $ArgTokens = @(
        '-NoProfile'
        '-ExecutionPolicy'
        'Bypass'
        '-File'
        (Format-NativeArg $PSCommandPath)
    )
    foreach ($Entry in $BoundParams.GetEnumerator()) {
        $Key = $Entry.Key
        $Val = $Entry.Value
        if ($Key -eq 'NoElevate') {
            continue
        }
        if ($Val -is [switch]) {
            if ($Val.IsPresent) {
                $ArgTokens += "-$Key"
            }
        } elseif ($Val -is [decimal]) {
            $ArgTokens += "-$Key"
            $ArgTokens += $Val.ToString([System.Globalization.CultureInfo]::InvariantCulture)
        } else {
            $ArgTokens += "-$Key"
            $ArgTokens += (Format-NativeArg ([string]$Val))
        }
    }
    $ArgTokens += '-NoElevate'
    $Proc = Start-Process -FilePath $ShellCmd.Source -ArgumentList $ArgTokens -Verb RunAs -Wait -PassThru
    exit $Proc.ExitCode
}

if ($Pause) {
    New-Item -ItemType Directory -Force -Path $StateDir | Out-Null
    $Payload = [ordered]@{
        paused_at = (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')
        reason    = if ([string]::IsNullOrWhiteSpace($Reason)) { 'paused by user' } else { $Reason.Trim() }
    } | ConvertTo-Json -Depth 3
    [System.IO.File]::WriteAllText($PauseFile, $Payload + "`n", [System.Text.UTF8Encoding]::new($false))
    Write-Output "Paused nightly training in $PauseFile ($Reason)."
    exit 0
}

if ($Resume) {
    if (Test-Path -LiteralPath $PauseFile) {
        Remove-Item -LiteralPath $PauseFile -Force
        Write-Output "Resumed nightly training (removed $PauseFile)."
    } else {
        Write-Output "Nightly training is not paused."
    }
    exit 0
}

if ($Status) {
    $IsPaused = Test-Path -LiteralPath $PauseFile
    $PauseReason = ''
    if ($IsPaused) {
        try {
            $PauseJson = Get-Content -LiteralPath $PauseFile -Raw | ConvertFrom-Json
            $PauseReason = [string]$PauseJson.reason
        } catch {
            $PauseReason = (Get-Content -LiteralPath $PauseFile -Raw).Trim()
        }
    }
    $Task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    if (-not $Task) {
        [PSCustomObject]@{
            TaskName    = $TaskName
            Registered  = $false
            Paused      = $IsPaused
            PauseReason = $PauseReason
            StateDir    = $StateDir
        } | Format-List
        exit 0
    }
    $Info = Get-ScheduledTaskInfo -TaskName $TaskName
    [PSCustomObject]@{
        TaskName       = $TaskName
        Registered     = $true
        State          = $Task.State
        PrincipalType  = $Task.Principal.LogonType
        LastRunTime    = $Info.LastRunTime
        LastTaskResult = $Info.LastTaskResult
        NextRunTime    = $Info.NextRunTime
        Paused         = $IsPaused
        PauseReason    = $PauseReason
        StateDir       = $StateDir
    } | Format-List
    exit 0
}

if (-not (Test-IsAdministrator) -and -not $NoElevate) {
    Invoke-ElevatedSelf -BoundParams $PSBoundParameters
}

if ($Remove) {
    $Task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    if (-not $Task) {
        Write-Output "Task '$TaskName' is not registered."
        exit 0
    }
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
    Write-Output "Removed scheduled task '$TaskName'."
    exit 0
}

$ConhostPath = Join-Path -Path $env:SystemRoot -ChildPath 'System32\conhost.exe'
$PythonPath = (Get-Command python -ErrorAction SilentlyContinue).Source
if (-not $PythonPath) {
    $PythonPath = (Get-Command python3 -ErrorAction Stop).Source
}

$NightlyScript = Join-Path $RepoRoot '.claude\hillclimb\nightly-training\nightly_loop.py'
$BrokerScript = Join-Path $RepoRoot 'packages\claude-dev-env\scripts\account_broker.py'
$TrainTasksDir = Join-Path $DataDir 'sealed-tasks\train_tasks'
$TrainVaultDir = Join-Path $DataDir 'sealed-tasks\grader_vault\train'

New-Item -ItemType Directory -Force -Path $StateDir | Out-Null

$SpendCapText = $MaxSpendPerAccountUsd.ToString('0.00', [System.Globalization.CultureInfo]::InvariantCulture)
$ArgParts = [System.Collections.Generic.List[string]]::new()
foreach ($Token in @(
    '--headless',
    $PythonPath,
    $NightlyScript,
    '--repo-root', $RepoRoot,
    '--train-tasks-dir', $TrainTasksDir,
    '--train-vault-dir', $TrainVaultDir,
    '--state-dir', $StateDir,
    '--pairs-per-verdict', [string]$PairsPerVerdict,
    '--max-verdicts', [string]$MaxVerdicts,
    '--max-spend-per-account-usd', $SpendCapText
)) {
    $ArgParts.Add((Format-NativeArg $Token))
}
if (-not [string]::IsNullOrWhiteSpace($DockerImage)) {
    $ArgParts.Add('--docker-image')
    $ArgParts.Add((Format-NativeArg $DockerImage))
}
$ArgParts.Add('--account-broker')
$ArgParts.Add((Format-NativeArg $BrokerScript))
$ArgList = $ArgParts -join ' '

$Action = New-ScheduledTaskAction -Execute $ConhostPath -Argument $ArgList -WorkingDirectory $RepoRoot

$AtTime = [DateTime]::ParseExact($StartTime, 'HH:mm', [System.Globalization.CultureInfo]::InvariantCulture)
$Trigger = New-ScheduledTaskTrigger -Once -At $AtTime -RepetitionInterval (New-TimeSpan -Hours 24)
$Trigger.Repetition.Duration = ''
$Trigger.Repetition.StopAtDurationEnd = $false

$Settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Hours 8)

$Principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType S4U
try {
    Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Settings $Settings -Principal $Principal -Force -ErrorAction Stop | Out-Null
    $PrincipalKind = 'S4U'
} catch {
    $Principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive
    Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Settings $Settings -Principal $Principal -Force | Out-Null
    $PrincipalKind = 'Interactive'
}

Write-Output "Registered '$TaskName' ($PrincipalKind principal, daily at $StartTime, cap `$$MaxSpendPerAccountUsd/account, state in $StateDir)."
Write-Output "Teardown: pwsh -File `"$PSCommandPath`" -Remove"
