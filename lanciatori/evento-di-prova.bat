@echo off
rem Apre l'evento di prova "Natale alla Locanda" (esempi/eventi/natale-alla-locanda.json):
rem server, tunnel di Cloudflare e browser a tutto schermo sulla pagina dell'evento.
rem Per un evento vostro copiate questo file e cambiate il nome che viene dopo evento/.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0avvia-locanda.ps1" -Pagina "evento/natale-alla-locanda" -Tunnel -SchermoIntero
