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

# SIG # Begin signature block
# MIIFtgYJKoZIhvcNAQcCoIIFpzCCBaMCAQExDzANBglghkgBZQMEAgEFADB5Bgor
# BgEEAYI3AgEEoGswaTA0BgorBgEEAYI3AgEeMCYCAwEAAAQQH8w7YFlLCE63JNLG
# KX7zUQIBAAIBAAIBAAIBAAIBADAxMA0GCWCGSAFlAwQCAQUABCATH/Q5ZLq2Jj4A
# wclAwQlKphUzWG/Ubvo9tmCpNai40aCCAyAwggMcMIICBKADAgECAhBGc0xlBY8x
# hEfRimbaHfKgMA0GCSqGSIb3DQEBCwUAMCYxJDAiBgNVBAMMG0x1eGlhbmdvIExv
# Y2FsIENvZGUgU2lnbmluZzAeFw0yNjEyMTcwMjA0MTBaFw0yODEyMTcwMjE0MTBa
# MCYxJDAiBgNVBAMMG0x1eGlhbmdvIExvY2FsIENvZGUgU2lnbmluZzCCASIwDQYJ
# KoZIhvcNAQEBBQADggEPADCCAQoCggEBALC38LG7anAaYpruS1QcNeX228Eq9oNn
# QHQTHIwrHtE0b8gSZ9NRRNMxw3j/eaaklCrLl1/MSuCXjiP9Wwtsy4KKc9qH753s
# 3RLOP/rHK/B8iHUvogugv1k1CuPgZH0sw2pgFzKtA7QU0qtOu1QiN5tzwbT0C9wg
# sP0HZMNzijbbmqK8W/GyLUi8+DT4cN+NOmB+5EGjQSm6F6vTJ4/xZYFr6Wi2FTGw
# 0hPedOIMdtFO3lTDcbF93rwMY70425Vozr9821qhtYMFt4uPWdRVB5YOPOLc7MtM
# 7hSkyQKBGIcSzCsaGuYPwLjPCxOyF7kMX35ks0K9D7tog1b8JMiHt10CAwEAAaNG
# MEQwDgYDVR0PAQH/BAQDAgeAMBMGA1UdJQQMMAoGCCsGAQUFBwMDMB0GA1UdDgQW
# BBTyJsObRQJStfM/K0Uk2KuZdnq3dTANBgkqhkiG9w0BAQsFAAOCAQEAYaaKnnou
# R+K1zdhbf9RdIzSBz6mMlhxoSISZZLSEnT5uhT9UHoQf8xfphLFS63OZ/QeeI2ht
# fwktBiPaxfxhf49fOUgnhyW4lsZ5C6Am87OhHkXzeb/2boj947na0XfpcTgiuqRW
# ptAl0aSsBVf6+yICSsHmCRykHlCxKi5SdoKFEaxWysz/1yFe2c8cgSQ2r0+QxZwT
# iiROsAecc+pRzWIehWNJ8fpL0NuyE3DYI6CdVGTZoOB5ckMuqflfMGdQDfmzyd60
# pBGCejs9W9uKUK1JHRTd7vP+uS0yr6c3UInPYY2PIGMajaDv+WHCGHb8LqNajV1f
# U8Dps2fL9oJwujGCAewwggHoAgEBMDowJjEkMCIGA1UEAwwbTHV4aWFuZ28gTG9j
# YWwgQ29kZSBTaWduaW5nAhBGc0xlBY8xhEfRimbaHfKgMA0GCWCGSAFlAwQCAQUA
# oIGEMBgGCisGAQQBgjcCAQwxCjAIoAKAAKECgAAwGQYJKoZIhvcNAQkDMQwGCisG
# AQQBgjcCAQQwHAYKKwYBBAGCNwIBCzEOMAwGCisGAQQBgjcCARUwLwYJKoZIhvcN
# AQkEMSIEIPIu6Z3URCTOKPrjHa0R06aVWtJ+tQLBOFWtgg5VtMcDMA0GCSqGSIb3
# DQEBAQUABIIBAHr2WBXo35bBHi7u7sFiO9WR87cpVfCyCpoUPVZDoaoPFCpmV/MK
# C2hUVjyDrKin6XqbahsCI/k609mR90QcjNPrNl+dR1w6kP8t4AE28CgpXlxJ9M2K
# w0eb0qn2nCtiW6a0m3WA8glaLbbd0taj1cpwzslmFkvZuvArQ+SamBekBVOgu34A
# B1ML3yA5rnFCTDKyNtzHuz9FrJ7lnAS1luA++5CGr5RqZotgvxKY1oLYpMqQFCsO
# fIIjapOOlQq/hQG5q+RoC53fX605vDzRzlLyPyYZg/xcYI6+oVbfSTInfPe0sCAA
# xvuCGvn49feNUd4J19mgoHMRjTKDKk/Rs4s=
# SIG # End signature block
