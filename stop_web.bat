@echo off
title EOC Assistant - Stop Server
cd /d "%~dp0"
echo Looking for server on port 5000...
powershell -Command "$p=netstat -ano | Select-String ':5000.*LISTENING'; if($p){ $procid=$p.Line.Trim().Split(' ', [StringSplitOptions]::RemoveEmptyEntries)[-1]; taskkill /f /pid $procid 2>$null; write-host ('Server stopped (PID '+$procid+').') } else { write-host 'No server found on port 5000.' }"
pause
