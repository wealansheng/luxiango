param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('miniapp', 'admin', 'backend', 'agents', 'chelaile')]
    [string]$Service
)
$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
$folders = @{ miniapp='app\miniapp'; admin='app\admin'; backend='backend'; agents='agents'; chelaile='chelaile-api-server' }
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
        admin { & npm run dev }
        backend {
            Add-Type -AssemblyName System.IO.Compression
            Add-Type -AssemblyName System.IO.Compression.FileSystem
            # Isolate development builds from JARs still held by an earlier process.
            $backendJar = 'target\dev\luxiango-backend-0.1.0.jar'
            $rebuildBackend = !(Test-Path -LiteralPath $backendJar)
            if (!$rebuildBackend) {
                $jarTime = (Get-Item -LiteralPath $backendJar).LastWriteTimeUtc
                # Rebuild when source or resource files are newer than the executable JAR.
                $backendInputs = @((Get-Item -LiteralPath 'pom.xml')) + @(Get-ChildItem -LiteralPath 'src\main' -File -Recurse)
                $rebuildBackend = @($backendInputs | Where-Object { $_.LastWriteTimeUtc -gt $jarTime }).Count -gt 0
                if (!$rebuildBackend) {
                    # An interrupted build can leave a newer plain JAR that is not executable.
                    $archive = $null
                    try {
                        $archive = [System.IO.Compression.ZipFile]::OpenRead((Get-Item -LiteralPath $backendJar).FullName)
                        $rebuildBackend = $null -eq $archive.GetEntry('BOOT-INF/classes/com/luxiango/LuxiangoApplication.class')
                    } catch { $rebuildBackend = $true }
                    finally { if ($null -ne $archive) { $archive.Dispose() } }
                }
            }
            if ($rebuildBackend) {
                Write-Host 'Backend sources changed; building the current JAR before startup...'
                # Build without starting integration-test servers; keep service logs in this terminal.
                & mvn '-Dbackend.build.directory=target/dev' -DskipTests package
                if ($LASTEXITCODE -ne 0) { throw 'Backend build failed. The previous JAR will not be started.' }
            }
            & java -jar $backendJar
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
