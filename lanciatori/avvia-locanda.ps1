# La Locanda dei Viandanti: avvia tutto con un doppio clic.
#
# Lo lanciano i file .bat di questa cartella. Fa tre cose, una dopo l'altra:
# 1. accende il server (uvicorn) in una finestra sua, se non e' gia' acceso;
# 2. con -Tunnel accende anche il tunnel di Cloudflare e legge il suo indirizzo
#    https (serve da fuori casa, e per il microfono del telefono);
# 3. apre il browser sulla pagina scelta, per esempio un evento speciale.
#
# Parametri:
#   -Pagina "evento/natale-alla-locanda"   la pagina da aprire (vuoto: la pagina iniziale)
#   -Tunnel                               anche l'indirizzo su internet, con Cloudflare
#   -SchermoIntero                        il browser a tutto schermo (Edge), per la TV
#
# Per spegnere tutto: chiudete la finestra del server (e quella del tunnel).

param(
  [string]$Pagina = "",
  [switch]$Tunnel,
  [switch]$SchermoIntero
)

$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$python = Join-Path $root ".venv\Scripts\python.exe"
$locale = "http://localhost:8000"

function Fermati($messaggio) {
  Write-Host ""
  Write-Host $messaggio -ForegroundColor Red
  Read-Host "Premete Invio per chiudere"
  exit 1
}

# Risponde se il server (o il tunnel) e' acceso: qualunque risposta va bene.
function Risponde($indirizzo) {
  try {
    Invoke-WebRequest -UseBasicParsing -Uri $indirizzo -TimeoutSec 3 | Out-Null
    return $true
  } catch {
    return [bool]$_.Exception.Response
  }
}

Write-Host "La Locanda dei Viandanti" -ForegroundColor Yellow

# 1. Il server.
if (Risponde "$locale/accesso") {
  Write-Host "Il server e' gia' acceso."
} else {
  if (-not (Test-Path $python)) {
    Fermati "Non trovo Python in .venv dentro $root. Serve l'ambiente virtuale della Locanda."
  }
  Write-Host "Accendo il server..."
  Start-Process -FilePath $python -WorkingDirectory $root `
    -ArgumentList "-m uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers"
  $secondi = 0
  while (-not (Risponde "$locale/accesso")) {
    Start-Sleep -Seconds 1
    $secondi++
    if ($secondi -ge 60) { Fermati "Il server non risponde: guardate la sua finestra per l'errore." }
  }
  Write-Host "Server acceso."
}

# 2. Il tunnel, se chiesto.
$indirizzo = $locale
if ($Tunnel) {
  $cloudflared = Get-Command cloudflared -ErrorAction SilentlyContinue
  if (-not $cloudflared) {
    Write-Host "Non trovo cloudflared: la Locanda resta solo in casa, sul Wi-Fi." -ForegroundColor Yellow
  } else {
    Write-Host "Accendo il tunnel di Cloudflare..."
    $log = Join-Path $env:TEMP "locanda-tunnel.log"
    Remove-Item $log -ErrorAction SilentlyContinue
    Start-Process -FilePath $cloudflared.Source -WindowStyle Minimized `
      -ArgumentList "tunnel --url $locale --logfile `"$log`""
    # Il tunnel scrive il suo indirizzo nel registro: lo cerchiamo, per un minuto al massimo.
    for ($i = 0; $i -lt 60 -and $indirizzo -eq $locale; $i++) {
      Start-Sleep -Seconds 1
      if (Test-Path $log) {
        $trovato = Select-String -Path $log -Pattern 'https://[a-z0-9-]+\.trycloudflare\.com' -AllMatches |
          ForEach-Object { $_.Matches } | ForEach-Object { $_.Value } |
          Where-Object { $_ -notlike "https://api.*" } | Select-Object -First 1
        if ($trovato) { $indirizzo = $trovato }
      }
    }
    if ($indirizzo -eq $locale) {
      Write-Host "Il tunnel non ha dato un indirizzo: apro la Locanda solo in casa." -ForegroundColor Yellow
    } else {
      # Un indirizzo nuovo ha bisogno di qualche secondo per farsi trovare su internet.
      for ($i = 0; $i -lt 30 -and -not (Risponde "$indirizzo/accesso"); $i++) { Start-Sleep -Seconds 1 }
      Write-Host "Indirizzo su internet: $indirizzo" -ForegroundColor Green
    }
  }
}

# 3. Il browser, sulla pagina scelta.
$url = "$indirizzo/$Pagina"
Write-Host "Apro $url"
$edge = Join-Path ${env:ProgramFiles(x86)} "Microsoft\Edge\Application\msedge.exe"
if ($SchermoIntero -and (Test-Path $edge)) {
  Start-Process -FilePath $edge -ArgumentList "--new-window --start-fullscreen $url"
} else {
  Start-Process $url
}
Start-Sleep -Seconds 5
