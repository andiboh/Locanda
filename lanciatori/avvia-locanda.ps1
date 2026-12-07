# La Locanda dei Viandanti: avvia tutto con un doppio clic.
#
# Lo lanciano i file .bat di questa cartella. Fa tre cose, una dopo l'altra:
# 1. accende il server (uvicorn) in una finestra sua, se non e' gia' acceso;
# 2. con -Tunnel accende anche il tunnel di Cloudflare: quello fisso
#    (LOCANDA_TUNNEL_TOKEN e LOCANDA_INDIRIZZO_PUBBLICO nel .env) o, senza, uno
#    provvisorio con un indirizzo nuovo a ogni avvio (serve da fuori casa, e per il
#    microfono del telefono);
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

# Reads one value from the .env file (lines like NAME=value). Empty if missing.
function Read-EnvValue($name) {
  $envFile = Join-Path $root ".env"
  if (-not (Test-Path $envFile)) { return "" }
  foreach ($line in Get-Content $envFile) {
    if ($line -match "^\s*$name\s*=\s*(.*)$") {
      return $Matches[1].Trim().Trim('"').Trim("'")
    }
  }
  return ""
}

# Waits until a line in the log matches the pattern, for a minute at most.
# Returns the first match, or nothing.
function Wait-LogLine($log, $pattern) {
  for ($i = 0; $i -lt 60; $i++) {
    Start-Sleep -Seconds 1
    if (Test-Path $log) {
      $found = Select-String -Path $log -Pattern $pattern -AllMatches |
        ForEach-Object { $_.Matches } | ForEach-Object { $_.Value } |
        Where-Object { $_ -notlike "https://api.*" } | Select-Object -First 1
      if ($found) { return $found }
    }
  }
  return $null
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
  $token = Read-EnvValue "LOCANDA_TUNNEL_TOKEN"
  $publicUrl = (Read-EnvValue "LOCANDA_INDIRIZZO_PUBBLICO").TrimEnd("/")
  $log = Join-Path $env:TEMP "locanda-tunnel.log"
  Remove-Item $log -ErrorAction SilentlyContinue
  if (-not $cloudflared) {
    Write-Host "Non trovo cloudflared: la Locanda resta solo in casa, sul Wi-Fi." -ForegroundColor Yellow
  } elseif ($token -and $publicUrl) {
    # The named tunnel: its address never changes, it is set once on Cloudflare.
    Write-Host "Accendo il tunnel fisso di Cloudflare ($publicUrl)..."
    # The token travels in an environment variable that cloudflared reads by itself,
    # not on the command line, so it does not show up in the list of running programs.
    $env:TUNNEL_TOKEN = $token
    Start-Process -FilePath $cloudflared.Source -WindowStyle Minimized `
      -ArgumentList "tunnel --logfile `"$log`" run"
    Remove-Item Env:TUNNEL_TOKEN
    # Any answer from the address is not enough: with the tunnel off, Cloudflare
    # answers with its own error page. We wait for cloudflared to say it is connected.
    if (Wait-LogLine $log "Registered tunnel connection") {
      $indirizzo = $publicUrl
      Write-Host "Indirizzo su internet: $indirizzo" -ForegroundColor Green
    } else {
      Write-Host "Il tunnel fisso non si collega (controllate il token nel .env): apro la Locanda solo in casa." -ForegroundColor Yellow
      Write-Host "I dettagli sono in $log"
    }
  } else {
    # The quick tunnel: free, no account, but a new address at every start.
    Write-Host "Accendo il tunnel provvisorio di Cloudflare..."
    Start-Process -FilePath $cloudflared.Source -WindowStyle Minimized `
      -ArgumentList "tunnel --url $locale --logfile `"$log`""
    # The tunnel writes its address in the log: we look for it.
    $found = Wait-LogLine $log 'https://[a-z0-9-]+\.trycloudflare\.com'
    if (-not $found) {
      Write-Host "Il tunnel non ha dato un indirizzo: apro la Locanda solo in casa." -ForegroundColor Yellow
    } else {
      $indirizzo = $found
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
