@echo off
rem La Bottega dei Volti: server, tunnel di Cloudflare e browser sulla pagina delle sessioni.
rem Da li si apre una sessione e si mostra il suo QR a telefoni e tablet.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0avvia-locanda.ps1" -Pagina "bottega" -Tunnel %*
