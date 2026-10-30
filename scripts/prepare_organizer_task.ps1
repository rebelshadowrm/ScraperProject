param(
    [Parameter(Mandatory=$true)][string]$Inventory,
    [string]$Python = '',
    [string]$State = 'Delivery/organizers/organizers.sqlite3',
    [string]$Output = 'Delivery/organizers/task.disabled.xml'
)
$ErrorActionPreference = 'Stop'
$projectDirectory = Split-Path -Parent $PSScriptRoot
if ((Get-TimeZone).Id -ne 'Central Standard Time') { throw 'Prepare the host timezone before generating the 03:30 local-time definition.' }
$pythonExecutable = if ($Python) { (Resolve-Path -LiteralPath $Python).Path } else { Join-Path $projectDirectory '.venv/Scripts/python.exe' }
$inventoryPath = (Resolve-Path -LiteralPath $Inventory).Path
$statePath = [IO.Path]::GetFullPath($(if ([IO.Path]::IsPathRooted($State)) { $State } else { Join-Path $projectDirectory $State }))
$outputPath = [IO.Path]::GetFullPath($(if ([IO.Path]::IsPathRooted($Output)) { $Output } else { Join-Path $projectDirectory $Output }))
if (!(Test-Path -LiteralPath $pythonExecutable)) { throw 'Prepare the project virtual environment before creating the task definition.' }
if ($inventoryPath.Contains('"') -or $statePath.Contains('"')) { throw 'Invalid task argument path.' }
$scriptPath = Join-Path $projectDirectory 'scripts/organizer_refresh.py'
$arguments = '"{0}" refresh --inventory "{1}" --state "{2}" --limit 10 --request-budget 12 --seconds 90' -f $scriptPath,$inventoryPath,$statePath
$action = New-ScheduledTaskAction -Execute $pythonExecutable -Argument $arguments -WorkingDirectory $projectDirectory
$trigger = New-ScheduledTaskTrigger -Daily -At '03:30'
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 3)
$settings.Enabled = $false
# Password logon supports the task's network access. This exports a disabled
# definition only; registration credentials belong in Windows' secure UI later.
$principal = New-ScheduledTaskPrincipal -UserId ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Password -RunLevel Limited
$definition = New-ScheduledTask -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Description 'Disabled bounded organizer acquisition only. Website delivery has independent configuration and receipts.'
New-Item -ItemType Directory -Path (Split-Path -Parent $outputPath) -Force | Out-Null
$definition | Export-ScheduledTask | Set-Content -LiteralPath $outputPath -Encoding UTF8
Write-Output "Disabled task definition written to $outputPath. Nothing registered or enabled."
