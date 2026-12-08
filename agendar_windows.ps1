# Agenda o radar para rodar todo dia às 06:40 no Windows (Agendador de Tarefas).
# Rode uma vez, no PowerShell, dentro da pasta unniglass-radar:
#   powershell -ExecutionPolicy Bypass -File .\agendar_windows.ps1
$pasta  = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = (Get-Command python).Source
$log    = Join-Path $pasta "dados\ultima_execucao.log"
New-Item -ItemType Directory -Force -Path (Join-Path $pasta "dados") | Out-Null

$acao = New-ScheduledTaskAction -Execute "cmd.exe" `
    -Argument "/c `"$python`" rodar.py diario > `"$log`" 2>&1" -WorkingDirectory $pasta
$quando = New-ScheduledTaskTrigger -Daily -At 6:40am
$config = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Hours 3)
Register-ScheduledTask -TaskName "Radar Unniglass" -Action $acao -Trigger $quando -Settings $config -Force
Write-Host "Agendado. CSV diario em $pasta\dados\predios.csv"
