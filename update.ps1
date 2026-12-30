# KI-News-Update: baut die Seite neu und pusht die Aenderungen zu GitHub.
# Laeuft alle 2 Stunden per Windows-Aufgabenplaner (Task "KI-News-Update").
# Log: update.log im selben Ordner.

$ErrorActionPreference = "Continue"
$repo = "C:\Users\muen\Documents\Strata\Workspace\ki-news"
$git  = "C:\Users\muen\Documents\Strata\Workspace\.tools\git\cmd\git.exe"
$log  = Join-Path $repo "update.log"

Set-Location $repo
Add-Content $log ("=== " + (Get-Date -Format "dd.MM.yyyy HH:mm:ss") + " Update gestartet ===")

# 1) Stand einsziehen (der GitHub-Bot koennte zwischenzeitlich committet haben)
& $git pull --rebase origin main 2>&1 | Add-Content $log

# 2) Seite neu bauen (letzte 7 Tage)
& python build.py 2>&1 | Add-Content $log

# 3) Nur committen und pushen, wenn sich die Seite geaendert hat
& $git add index.html 2>&1 | Add-Content $log
& $git diff --staged --quiet
if ($LASTEXITCODE -ne 0) {
    & $git -c user.name="ki-news-local" -c user.email="ki-news-local@local" `
        commit -m ("Automatischer News-Update vom " + (Get-Date -Format "dd.MM.yyyy HH:mm") + " Uhr") 2>&1 | Add-Content $log
    & $git push origin main 2>&1 | Add-Content $log
    Add-Content $log "Aenderungen gepusht."
} else {
    Add-Content $log "Keine Aenderungen - nichts zu tun."
}

# Log laeng halten: letzte 200 Zeilen behalten
$lines = Get-Content $log
if ($lines.Count -gt 200) { $lines | Select-Object -Last 200 | Set-Content $log }
Add-Content $log ("=== Ende ===")