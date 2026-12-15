# Standalone regression checks. Java and Maven are mocked; no service is started.
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem
$repoRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$sourcePath = Join-Path $repoRoot 'scripts\dev.ps1'
$bytes = [System.IO.File]::ReadAllBytes($sourcePath)
if (@($bytes | Where-Object { $_ -gt 127 }).Count) {
    throw 'Keep dev.ps1 ASCII so legacy Windows PowerShell cannot swallow assignments after comments.'
}
foreach ($codePage in @(65001, 936)) {
    $tokens = $null; $parseErrors = $null
    $source = [System.Text.Encoding]::GetEncoding($codePage).GetString($bytes)
    $null = [System.Management.Automation.Language.Parser]::ParseInput($source, [ref]$tokens, [ref]$parseErrors)
    if ($parseErrors.Count) { throw "Script parse failed with code page $codePage" }
}

$testRoot = Join-Path ([System.IO.Path]::GetTempPath()) ('luxiango-dev-test-' + [Guid]::NewGuid().ToString('N'))
$fixtureScript = Join-Path $testRoot 'scripts\dev.ps1'
$fixtureJar = Join-Path $testRoot 'backend\target\dev\luxiango-backend-0.1.0.jar'
$fixtureSource = Join-Path $testRoot 'backend\src\main\Application.java'
$testStats = @{ JavaCalls = 0; MavenCalls = 0 }

function Write-FixtureJar([bool]$Executable) {
    if (Test-Path -LiteralPath $fixtureJar) { Remove-Item -LiteralPath $fixtureJar -Force }
    $zip = [System.IO.Compression.ZipFile]::Open($fixtureJar, [System.IO.Compression.ZipArchiveMode]::Create)
    try {
        $name = if ($Executable) { 'BOOT-INF/classes/com/luxiango/LuxiangoApplication.class' } else { 'plain.txt' }
        $null = $zip.CreateEntry($name)
    } finally { $zip.Dispose() }
}
function java {
    $testStats.JavaCalls++
    if ($args.Count -ne 2 -or $args[0] -ne '-jar' -or $args[1] -ne 'target\dev\luxiango-backend-0.1.0.jar') {
        throw 'Unexpected Java startup arguments'
    }
    $global:LASTEXITCODE = 0
}
function mvn {
    $testStats.MavenCalls++
    if (($args -join ' ') -ne '-Dbackend.build.directory=target/dev -DskipTests package') {
        throw 'Unexpected build arguments'
    }
    Write-FixtureJar $true
    $global:LASTEXITCODE = 0
}

try {
    $null = [System.IO.Directory]::CreateDirectory((Split-Path -Parent $fixtureScript))
    $null = [System.IO.Directory]::CreateDirectory((Split-Path -Parent $fixtureJar))
    $null = [System.IO.Directory]::CreateDirectory((Split-Path -Parent $fixtureSource))
    [System.IO.File]::WriteAllBytes($fixtureScript, $bytes)
    [System.IO.File]::WriteAllText($fixtureSource, 'fixture')
    $pom = Join-Path $testRoot 'backend\pom.xml'
    [System.IO.File]::WriteAllText($pom, '<project/>')
    $old = [DateTime]::UtcNow.AddHours(-2)
    (Get-Item -LiteralPath $fixtureSource).LastWriteTimeUtc = $old
    (Get-Item -LiteralPath $pom).LastWriteTimeUtc = $old
    Write-FixtureJar $true

    & $fixtureScript backend
    if ($testStats.JavaCalls -ne 1 -or $testStats.MavenCalls -ne 0) { throw 'Fresh JAR selection failed' }

    (Get-Item -LiteralPath $fixtureJar).LastWriteTimeUtc = $old.AddMinutes(-1)
    & $fixtureScript backend
    if ($testStats.JavaCalls -ne 2 -or $testStats.MavenCalls -ne 1) { throw 'Stale JAR rebuild failed' }

    Write-FixtureJar $false
    & $fixtureScript backend
    if ($testStats.JavaCalls -ne 3 -or $testStats.MavenCalls -ne 2) { throw 'Incomplete JAR rebuild failed' }
    Write-Output 'PASS: UTF-8/CP936 parsing, full startup paths, fresh/stale/incomplete JAR handling. No services started.'
} finally {
    $fullRoot = [System.IO.Path]::GetFullPath($testRoot)
    $tempPrefix = [System.IO.Path]::GetFullPath([System.IO.Path]::GetTempPath())
    if (!$fullRoot.StartsWith($tempPrefix, [StringComparison]::OrdinalIgnoreCase) -or (Split-Path -Leaf $fullRoot) -notlike 'luxiango-dev-test-*') {
        throw 'Refusing to remove an unexpected test directory'
    }
    if (Test-Path -LiteralPath $fullRoot) { Remove-Item -LiteralPath $fullRoot -Recurse -Force }
    $global:LASTEXITCODE = 0
}
