param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('miniapp', 'admin', 'backend', 'agents')]
    [string]$Service
)
$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
$folders = @{ miniapp='app\miniapp'; admin='app\admin'; backend='backend'; agents='agents' }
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
    }
    if ($LASTEXITCODE -ne 0) { throw "$Service exited with code $LASTEXITCODE" }
} finally { Pop-Location }

# SIG # Begin signature block
# MIIFtgYJKoZIhvcNAQcCoIIFpzCCBaMCAQExDzANBglghkgBZQMEAgEFADB5Bgor
# BgEEAYI3AgEEoGswaTA0BgorBgEEAYI3AgEeMCYCAwEAAAQQH8w7YFlLCE63JNLG
# KX7zUQIBAAIBAAIBAAIBAAIBADAxMA0GCWCGSAFlAwQCAQUABCDcq+7369RjrChR
# pqV7I2JjOKqVxafzj8iYGF8K7Cx9rqCCAyAwggMcMIICBKADAgECAhBd29kVWuk7
# kUSO9kMLgdkOMA0GCSqGSIb3DQEBCwUAMCYxJDAiBgNVBAMMG0x1eGlhbmdvIExv
# Y2FsIENvZGUgU2lnbmluZzAeFw0yNjEyMTgwODU3MTlaFw0yODEyMTgwOTA3MTla
# MCYxJDAiBgNVBAMMG0x1eGlhbmdvIExvY2FsIENvZGUgU2lnbmluZzCCASIwDQYJ
# KoZIhvcNAQEBBQADggEPADCCAQoCggEBALOuSXhjYXjMClpTMETEIzeHrikh8T0b
# 8DMcvONKX0LUcd/ek37//d1OgU5/NULbjiX/25pCSr6NTkpLi7lZqkcILeECKbOp
# KF9WBicg5lmNk3UUSASgjvBS4EPtFKYZ+667AutV0qGHXfL+c7v1zQ3joN9oJUZ2
# SxnpMRuDmUOWGEPluJ5W2uYiJcxL+61759RBKhf1Vt0Lqk77fT4ABbFKRBIgM1gF
# WJb4rKsjiFjadeqkmZRRSosUP4pB1/5/ifihH9/KKlLUNgd3Z6A8HBBVHau69+F/
# /xzF3XLc4iZgKZ2gL9mEMhNDASxoa3RIuN6VlbN2sFZIKcAWjGFvIS0CAwEAAaNG
# MEQwDgYDVR0PAQH/BAQDAgeAMBMGA1UdJQQMMAoGCCsGAQUFBwMDMB0GA1UdDgQW
# BBRwNNqm2PrE6fjGuFUcaAWvygp7LDANBgkqhkiG9w0BAQsFAAOCAQEAMsdF6Xuc
# 2evXJls7FCSZ3iQ2Ks2cGWMmlZGhUNR8Qb38bvTYoKseGv+GUggLkGXl4L+wewdE
# OA8LWlQqHNP8fA9p3Bb0NUAMwXafWiv5cBLnK9q5HqfWPP91JEz05AWInAfnph2w
# RjvjBtcyli3d7qtaYZubnLs0RbP22iEpNNqG3uayWDQ1vGwMZztDcvADr0FMp9J+
# wV2wsqhJFYMY44FBoNUrbgaCBpR166/DRa36ov1FLugyJFXP7POepOe/ibSvs9RA
# 8RYTdsMNVgeJbdCGriONBOpQkiMVe1d1JFQZ1aarnhiz2xwvCQXPh/4qq2ElGJ5f
# 8FtYi7FtRicXxzGCAewwggHoAgEBMDowJjEkMCIGA1UEAwwbTHV4aWFuZ28gTG9j
# YWwgQ29kZSBTaWduaW5nAhBd29kVWuk7kUSO9kMLgdkOMA0GCWCGSAFlAwQCAQUA
# oIGEMBgGCisGAQQBgjcCAQwxCjAIoAKAAKECgAAwGQYJKoZIhvcNAQkDMQwGCisG
# AQQBgjcCAQQwHAYKKwYBBAGCNwIBCzEOMAwGCisGAQQBgjcCARUwLwYJKoZIhvcN
# AQkEMSIEIOzf4Yll++ckH2YUtpkPqaDSOunW8+z7GzPWOxjlgcQuMA0GCSqGSIb3
# DQEBAQUABIIBAGz9EbEZRvHOV0Vuu8OnDYuX9m8IGgwArrNUmiZUUn7uZd5l+YzQ
# /F51IlvU5/5vT6zeqvlBCpvguD3CG1Dtwah2csYMR7S+r1+ev8oH5VQxqAXDNgI7
# bvMuhNcgAueqjtUk9ZMo20Hii5kTY35VJWH1QDuA7fvzWIKww6mj/YQGXsdRrA14
# JJtFANO1qz4OtFcezRNDCrTX3RYM3lGbtNT6wphv2z14XF1aqh9e1R66R678hiap
# dM12YlGDcm2+mubm2wy/llq5736PiVt4K3+u3g9zAfVPqxuEVrmSblOwYYHedUOB
# Z9WhBzotd5udUu+uSxj8zEGF2NXEmlFyUKs=
# SIG # End signature block
