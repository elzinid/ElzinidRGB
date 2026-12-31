@echo off
powershell -NoProfile -Command "$s=[Security.Principal.WindowsIdentity]::GetCurrent().User.Value; try { $p=Start-Process powershell -Verb RunAs -WindowStyle Hidden -Wait -PassThru -ArgumentList ('-NoProfile -ExecutionPolicy Bypass -File \"%~dp0instalar.ps1\" -Sid ' + $s + ''); if ($p.ExitCode -eq 4) { 'Falta o PawnIO: instale pelo site https://pawnio.eu e tente de novo.' } elseif ($p.ExitCode) { 'Nao deu certo. Codigo ' + $p.ExitCode } else { 'Pronto.' } } catch { 'Nao deu certo: a permissao foi recusada.' }"
pause
