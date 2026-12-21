param(
    [string]$TaskName = 'ScraperProject-Softball-0300',
    [string]$Config = '',
    [switch]$Register
)
$ErrorActionPreference = 'Stop'
$projectRoot = [IO.Path]::GetFullPath((Split-Path -Parent $PSScriptRoot))
if ((Get-TimeZone).Id -ne 'Central Standard Time') {
    throw 'Set this host to Central Standard Time before preparing the 03:00 local task.'
}
$pythonPath = Join-Path $projectRoot '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $pythonPath -PathType Leaf)) { throw 'Project Python environment is missing.' }
if (-not $Config) { $Config = Join-Path $projectRoot 'delivery.local.json' }
$configPath = [IO.Path]::GetFullPath($Config)
if (-not (Test-Path -LiteralPath $configPath -PathType Leaf)) { throw 'Prepare the local delivery configuration first.' }
$entrypoint = Join-Path $projectRoot 'scripts/daily_acquisition.py'
$taskArguments = '-u "{0}" --sport softball --mode refresh --config "{1}"' -f $entrypoint, $configPath
$action = New-ScheduledTaskAction -Execute $pythonPath -Argument $taskArguments -WorkingDirectory $projectRoot
$trigger = New-ScheduledTaskTrigger -Daily -At '03:00'
$trigger.StartBoundary = (Get-Date -Hour 3 -Minute 0 -Second 0).ToString('s')
$principal = New-ScheduledTaskPrincipal -UserId ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType S4U -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 8)
$settings.Enabled = $false
$task = New-ScheduledTask -Action $action -Trigger $trigger -Principal $principal -Settings $settings `
    -Description 'National softball acquisition and independent output receipts. Disabled until coverage and recurring receiver acceptance.'
$outputDirectory = Join-Path $projectRoot 'Delivery/scheduler'
New-Item -ItemType Directory -Force -Path $outputDirectory | Out-Null
$definitionPath = Join-Path $outputDirectory 'softball-0300.xml'
$task | Export-ScheduledTask | Set-Content -LiteralPath $definitionPath -Encoding Unicode
if ($Register) {
    if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
        throw 'Task already exists; inspect it before replacing its action or principal.'
    }
    Register-ScheduledTask -TaskName $TaskName -InputObject $task | Out-Null
}
Write-Output ('Prepared disabled 03:00 task: ' + $definitionPath)
