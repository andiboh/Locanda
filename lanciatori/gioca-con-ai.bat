@echo off
rem La Locanda con AI: server e browser sul menu completo, con il master Claude e i servizi di Google.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0avvia-locanda.ps1" -Pagina "?ai=si" %*
