# Gera "ElzinidRGB\ElzinidRGB.exe" e o atalho na area de trabalho
Set-Location $PSScriptRoot
# Pede para o app fechar direito: matar no meio de um envio trava a telinha
try { $c = New-Object Net.Sockets.TcpClient('127.0.0.1', 47321); $b = [Text.Encoding]::ASCII.GetBytes('sair'); $c.GetStream().Write($b, 0, 4); Start-Sleep -Milliseconds 300; $c.Close() } catch {}
Wait-Process -Name 'ElzinidRGB' -Timeout 20 -ErrorAction SilentlyContinue
& .\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --windowed --onedir --name "ElzinidRGB" --icon "$PSScriptRoot\elzinidrgb.ico" --paths vendor\turing-smart-screen-python --hidden-import pystray._win32 --collect-submodules winrt --hidden-import bleak.backends.winrt.client --hidden-import bleak.backends.winrt.scanner --collect-data customtkinter --add-data "$PSScriptRoot\elzinidrgb.ico;." --add-data "$PSScriptRoot\meupc;meupc" --workpath build --specpath build --distpath . --log-level ERROR elzinidrgb.pyw
if ($LASTEXITCODE -ne 0) { throw "Falha ao gerar o executavel" }
$exe = Join-Path $PSScriptRoot "ElzinidRGB\ElzinidRGB.exe"
$lnk = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path ([Environment]::GetFolderPath('Desktop')) "ElzinidRGB.lnk"))
$lnk.TargetPath = $exe; $lnk.WorkingDirectory = Split-Path $exe; $lnk.IconLocation = "$exe,0"; $lnk.Description = "ElzinidRGB"; $lnk.Save()
Write-Output "Pronto: $exe"
