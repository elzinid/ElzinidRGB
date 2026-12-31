# Instala (ou, com -Remover, tira) o leitor de temperatura do processador. Precisa de administrador.
param([string]$Sid, [switch]$Remover)
$ErrorActionPreference = 'Stop'
$tarefa = 'ElzinidRGB Temperatura'
$destino = 'C:\Program Files\ElzinidRGB Sensor'
$certos = @{ 'TemperaturaCPU.exe' = '716C75547A1A9B6640FA0867C5F4E028969683FE548A865AF8DD3DB331E457D3'; 'AMDFamily17.bin' = 'DAE74615761B78BDF064DFB3E136252DDCC6FC727D88F14738D0E5800D427A91' }
$agenda = New-Object -ComObject Schedule.Service
$agenda.Connect()
$raiz = $agenda.GetFolder('\')
if ($Remover) {
    Stop-Process -Name TemperaturaCPU -Force -ErrorAction SilentlyContinue
    try { $raiz.DeleteTask($tarefa, 0) } catch {}
    Start-Sleep 1
    foreach ($n in $certos.Keys) { Remove-Item (Join-Path $destino $n) -Force -ErrorAction SilentlyContinue }
    Remove-Item $destino -ErrorAction SilentlyContinue
    exit 0
}
if (-not (Test-Path 'C:\Program Files\PawnIO\PawnIOLib.dll')) { exit 4 }    # falta o driver
if ($Sid -notmatch '^S-1-5-21-[0-9-]+$') { exit 2 }
Stop-Process -Name TemperaturaCPU -Force -ErrorAction SilentlyContinue
Start-Sleep -Milliseconds 500
New-Item -ItemType Directory -Force $destino | Out-Null
foreach ($n in $certos.Keys) {
    $f = Join-Path $destino $n
    Copy-Item (Join-Path $PSScriptRoot $n) $f -Force
    # confere a copia, que so administrador pode mudar
    if ((Get-FileHash $f).Hash -ne $certos[$n]) { Remove-Item $f -Force; exit 3 }
}
# Sem gatilho: so roda quando o app pede, e o leitor se fecha sozinho
$t = $agenda.NewTask(0)
$t.RegistrationInfo.Description = 'Le a temperatura do processador para a aba Inicio do ElzinidRGB. So roda com a aba aberta.'
$t.Principal.UserId = $Sid
$t.Principal.LogonType = 3
$t.Principal.RunLevel = 1
$t.Settings.DisallowStartIfOnBatteries = $false
$t.Settings.StopIfGoingOnBatteries = $false
$t.Settings.ExecutionTimeLimit = 'PT0S'
$t.Settings.MultipleInstances = 2
$a = $t.Actions.Create(0)
$a.Path = Join-Path $destino 'TemperaturaCPU.exe'
$raiz.RegisterTaskDefinition($tarefa, $t, 6, $null, $null, 3, "D:(A;;FA;;;BA)(A;;FA;;;SY)(A;;GRGX;;;$Sid)") | Out-Null
exit 0
