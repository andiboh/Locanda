@echo off
rem La Locanda senza AI: server e browser sul menu gratuito, dove nessuna funzione chiama servizi a pagamento.
rem Il master e' uno di voi, i personaggi si creano passo passo, volti e scene li disegna la Locanda.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0avvia-locanda.ps1" -Pagina "?ai=no" %*
