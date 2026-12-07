@echo off
rem La Locanda su internet: server, tunnel di Cloudflare e browser sulla pagina iniziale.
rem Con LOCANDA_TUNNEL_TOKEN e LOCANDA_INDIRIZZO_PUBBLICO nel .env usa l'indirizzo fisso
rem (per esempio https://locanda.example.com); senza, un indirizzo provvisorio nuovo a ogni avvio.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0avvia-locanda.ps1" -Tunnel %*
