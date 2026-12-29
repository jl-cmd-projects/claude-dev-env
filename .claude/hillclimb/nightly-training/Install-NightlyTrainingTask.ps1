[CmdletBinding(DefaultParameterSetName = 'Install')]
param(
    [Parameter(ParameterSetName = 'Install')]
    [string]$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..\..')).Path,

    [Parameter(ParameterSetName = 'Install')]
    [string]$DataDir = (Join-Path $HOME 'cde-nightly-training'),

    [Parameter(ParameterSetName = 'Install')]
    [string]$StartTime = '02:00',

    [Parameter(ParameterSetName = 'Install')]
    [int]$PairsPerVerdict = 200,

    [Parameter(ParameterSetName = 'Install')]
    [int]$MaxVerdicts = 2,

    [Parameter(ParameterSetName = 'Install')]
    [string]$DockerImage = 'cde-sealed-task:latest',

    [Parameter(ParameterSetName = 'Status', Mandatory = $true)]
    [switch]$Status,

    [Parameter(ParameterSetName = 'Remove', Mandatory = $true)]
    [switch]$Remove
)

$ErrorActionPreference = 'Stop'
$TaskName = 'ClaudeDevEnv-NightlySetupTraining'

if ($Status) {
    $Task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    if (-not $Task) {
        Write-Output "Task '$TaskName' is not registered."
        exit 0
    }
    $Info = Get-ScheduledTaskInfo -TaskName $TaskName
    [PSCustomObject]@{
        TaskName       = $TaskName
        State          = $Task.State
        PrincipalType  = $Task.Principal.LogonType
        LastRunTime    = $Info.LastRunTime
        LastTaskResult = $Info.LastTaskResult
        NextRunTime    = $Info.NextRunTime
    } | Format-List
    exit 0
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
$StateDir = Join-Path $DataDir 'nightly-state'

New-Item -ItemType Directory -Force -Path $StateDir | Out-Null

$ArgList = @(
    "--headless"
    """$PythonPath"""
    """$NightlyScript"""
    "--repo-root ""$RepoRoot"""
    "--train-tasks-dir ""$TrainTasksDir"""
    "--train-vault-dir ""$TrainVaultDir"""
    "--state-dir ""$StateDir"""
    "--pairs-per-verdict $PairsPerVerdict"
    "--max-verdicts $MaxVerdicts"
    "--docker-image ""$DockerImage"""
    "--account-broker ""$BrokerScript"""
) -join ' '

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

Write-Output "Registered '$TaskName' ($PrincipalKind principal, daily at $StartTime, state in $StateDir)."
Write-Output "Teardown: Unregister-ScheduledTask -TaskName '$TaskName' -Confirm:`$false"
