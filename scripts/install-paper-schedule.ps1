param(
    [Parameter(Mandatory)][string]$Model,
    [Parameter(Mandatory)][ValidatePattern('^[A-Za-z0-9.,]+$')][string]$Symbols,
    [Parameter(Mandatory)][ValidateRange(1,2147483647)][int]$Quantity,
    [ValidateRange(1,60)][int]$IntervalMinutes = 5,
    [ValidateSet('iex','sip')][string]$Feed = 'iex',
    [ValidateSet('openai','vader')][string]$Sentiment = 'openai',
    [switch]$Submit
)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$modelPath = (Resolve-Path -LiteralPath $Model).Path
$python = (Get-Command python -CommandType Application | Select-Object -First 1).Source
$runner = Join-Path $root 'scheduled_paper.py'
$runtime = Join-Path $root 'runtime'
$taskName = 'Agentic-AI-Trading-Bot-Paper'
if (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue) {
    throw "Task already exists. Unregister $taskName before replacing its configuration."
}

& $python $runner --model $modelPath --symbols $Symbols --quantity $Quantity --feed $Feed --directory $runtime --sentiment $Sentiment --check
if ($LASTEXITCODE -ne 0) { throw 'Account and data preflight failed. The task was not registered.' }

$arguments = '"{0}" --model "{1}" --symbols {2} --quantity {3} --feed {4} --directory "{5}" --sentiment {6}' -f $runner,$modelPath,$Symbols,$Quantity,$Feed,$runtime,$Sentiment
if ($Submit) { $arguments += ' --submit' }
$action = New-ScheduledTaskAction -Execute $python -Argument $arguments -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes $IntervalMinutes) -RepetitionDuration (New-TimeSpan -Days 3650)
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 4)
$principal = New-ScheduledTaskPrincipal -UserId ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Settings $settings -Principal $principal
Get-ScheduledTask -TaskName $taskName
