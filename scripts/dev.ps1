param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('miniapp', 'backend', 'agents', 'chelaile')]
    [string]$Service
)
$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
$folders = @{ miniapp='app\miniapp'; backend='backend'; agents='agents'; chelaile='chelaile-api-server' }
$serviceRoot = Join-Path $repoRoot $folders[$Service]
$envPath = Join-Path $serviceRoot '.env'

# Parse local KEY=value files without evaluating shell commands or expanding secrets.
if (Test-Path -LiteralPath $envPath) {
    foreach ($line in Get-Content -LiteralPath $envPath -Encoding UTF8) {
        $entry = $line.Trim()
        if (!$entry -or $entry.StartsWith('#')) { continue }
        if ($entry -notmatch '^([A-Za-z_][A-Za-z0-9_]*)=(.*)$') { throw "Invalid environment entry in $envPath" }
        $name = $Matches[1]
        $value = $Matches[2].Trim()
        if ($value.Length -ge 2 -and (($value.StartsWith('"') -and $value.EndsWith('"')) -or ($value.StartsWith("'") -and $value.EndsWith("'")))) {
            $value = $value.Substring(1, $value.Length - 2)
        }
        [Environment]::SetEnvironmentVariable($name, $value, 'Process')
    }
}

Push-Location -LiteralPath $serviceRoot
try {
    switch ($Service) {
        miniapp { & npm run dev:h5 }
        backend {
            if (!(Test-Path -LiteralPath 'target\luxiango-backend-0.1.0.jar')) { throw 'Run mvn package in backend first.' }
            & java -jar target\luxiango-backend-0.1.0.jar
        }
        agents {
            $pythonPath = Join-Path $serviceRoot '.venv\Scripts\python.exe'
            if (!(Test-Path -LiteralPath $pythonPath)) { throw 'Run uv sync --locked in agents first.' }
            & $pythonPath -m uvicorn luxiango_agents.main:app --host 127.0.0.1 --port 8000
        }
        chelaile { & node dist\api\server.js }
    }
    if ($LASTEXITCODE -ne 0) { throw "$Service exited with code $LASTEXITCODE" }
} finally { Pop-Location }
