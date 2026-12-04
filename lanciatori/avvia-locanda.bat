@echo off
rem La Locanda dei Viandanti: doppio clic e parte tutto (server, e il browser sulla pagina iniziale).
rem Per avere anche l'indirizzo su internet aggiungete -Tunnel alla fine della riga qui sotto.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0avvia-locanda.ps1" %*
