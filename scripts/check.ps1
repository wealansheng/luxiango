$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot

function Invoke-Check([string]$Folder, [scriptblock]$Command) {
    Push-Location -LiteralPath (Join-Path $repoRoot $Folder)
    try {
        & $Command
        if ($LASTEXITCODE -ne 0) { throw "Check failed in $Folder with code $LASTEXITCODE" }
    } finally { Pop-Location }
}

Invoke-Check '.' { & .\scripts\tests\dev.test.ps1 }
Invoke-Check 'agents' { & .\.venv\Scripts\python.exe -m unittest discover -s tests -v }
Invoke-Check 'backend' { & mvn -B -q package }
Invoke-Check 'chelaile-api-server' { & node --test tests\runtime.test.mjs }
Invoke-Check 'app\miniapp' { & npm test }
Invoke-Check 'app\miniapp' { & npm run typecheck }
Invoke-Check 'app\miniapp' { & npm run build:h5 }
Invoke-Check 'app\miniapp' { & npm run build:mp-weixin }
Invoke-Check 'app\admin' { & npm test }
Invoke-Check 'app\admin' { & npm run typecheck }
Invoke-Check 'app\admin' { & npm run build }
