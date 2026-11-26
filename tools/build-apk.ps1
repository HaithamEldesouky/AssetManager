<#
.SYNOPSIS
    Build the Mobile Notifier's signed release APK into dist\.

.DESCRIPTION
    Turns android\ into dist\AssetNotifier-mobile-<versionName>.apk, signed, and
    prints its SHA-256. The Mobile Notifier is a sideloaded APK and the one thing
    we ship that the Windows installer cannot carry (ADR-0025), so this script is
    its whole release step: there is no package.ps1 run for it.

    Checks first, and names what it did not find rather than letting Gradle fail
    forty lines in: JDK 17, the Android SDK with a platform and build-tools in
    it, and the four signing variables. Then runs the unit tests and builds the
    release variant with the Gradle wrapper, in one run so a failing test stops
    the build, asks the SDK's apksigner whether the result verifies, and only
    then copies it to dist\.

    The signing key never enters the repository, a file in it, or a command
    line that lands in a history. It is read from the environment by
    android\app\build.gradle.kts and by nothing else:

        AM_KEYSTORE_PATH       the .jks or .keystore file, an absolute path
        AM_KEYSTORE_PASSWORD   the keystore's password
        AM_KEY_ALIAS           the key inside it
        AM_KEY_PASSWORD        that key's password

    The keystore itself lives in the team's password manager with an offline USB
    copy. Android refuses to update an app with an APK signed by a different key,
    so a lost keystore means every phone uninstalls and installs again.

    The version is the versionName line in android\app\build.gradle.kts. It is
    the Mobile Notifier's own and is not one of the four APP_VERSION sources: it
    does not move with the server (ADR-0025).

.EXAMPLE
    $env:AM_KEYSTORE_PATH     = "E:\keys\assetnotifier.jks"
    $env:AM_KEYSTORE_PASSWORD = Read-Host "Keystore password"
    $env:AM_KEY_ALIAS         = "assetnotifier"
    $env:AM_KEY_PASSWORD      = $env:AM_KEYSTORE_PASSWORD
    .\tools\build-apk.ps1
#>
[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"

function Info ($m) { Write-Host "  $m" }
function Step ($m) { Write-Host "`n[*] $m" -ForegroundColor Cyan }
function Fail ($m) { Write-Host "`n[X] $m" -ForegroundColor Red; exit 1 }

$root       = Split-Path -Parent $PSScriptRoot
$androidDir = Join-Path $root "android"
$gradleFile = Join-Path $androidDir "app\build.gradle.kts"
$apkBuilt   = Join-Path $androidDir "app\build\outputs\apk\release\app-release.apk"

# ---- The version ------------------------------------------------------------
Step "Reading versionName"
if (-not (Test-Path $gradleFile)) { Fail "No $gradleFile - is this the repo root?" }
$m = [regex]::Match((Get-Content -Raw $gradleFile), '(?m)^\s*versionName\s*=\s*"(\d+\.\d+\.\d+)"')
if (-not $m.Success) { Fail "No versionName = ""x.y.z"" in $gradleFile" }
$version = $m.Groups[1].Value
Info "versionName  $version"

# ---- JDK 17 -----------------------------------------------------------------
Step "Checking JDK 17"
$java = $null
if ($env:JAVA_HOME) {
    $java = Join-Path $env:JAVA_HOME "bin\java.exe"
    if (-not (Test-Path $java)) {
        Fail "JAVA_HOME is $($env:JAVA_HOME) but there is no bin\java.exe in it."
    }
} else {
    $cmd = Get-Command java.exe -ErrorAction SilentlyContinue
    if (-not $cmd) {
        Fail "No JDK: JAVA_HOME is not set and java.exe is not on PATH. Install JDK 17 (Eclipse Temurin) and set JAVA_HOME."
    }
    $java = $cmd.Source
    # apksigner.bat and Gradle both look for JAVA_HOME first.
    $env:JAVA_HOME = Split-Path -Parent (Split-Path -Parent $java)
}
# `java -version` writes to stderr, which -ErrorAction Stop would turn into an error.
$ErrorActionPreference = "Continue"
$javaOut = (& $java -version 2>&1 | ForEach-Object { "$_" }) -join "`n"
$ErrorActionPreference = "Stop"
$jm = [regex]::Match($javaOut, 'version "(\d+)')
if (-not $jm.Success) { Fail "Could not read the Java version from $java : $javaOut" }
if ($jm.Groups[1].Value -ne "17") {
    Fail "Need JDK 17, found Java $($jm.Groups[1].Value) at $java. Point JAVA_HOME at a JDK 17."
}
Info "java         $java"

# ---- Android SDK ------------------------------------------------------------
Step "Checking the Android SDK"
$sdk = $env:ANDROID_HOME
if (-not $sdk) { $sdk = $env:ANDROID_SDK_ROOT }
if (-not $sdk) {
    Fail "No Android SDK: neither ANDROID_HOME nor ANDROID_SDK_ROOT is set. Install the SDK and set ANDROID_HOME."
}
if (-not (Test-Path $sdk)) { Fail "ANDROID_HOME points at $sdk, which does not exist." }
$platforms = Join-Path $sdk "platforms"
if (-not (Test-Path (Join-Path $platforms "android-36"))) {
    Fail "The SDK at $sdk has no platforms\android-36. Install it with sdkmanager ""platforms;android-36""."
}
$btRoot = Join-Path $sdk "build-tools"
$bt = $null
if (Test-Path $btRoot) {
    $bt = Get-ChildItem $btRoot -Directory |
        Where-Object { Test-Path (Join-Path $_.FullName "apksigner.bat") } |
        Sort-Object { [version]($_.Name -replace '[^\d.].*$', '') } -Descending |
        Select-Object -First 1
}
if (-not $bt) {
    Fail "The SDK at $sdk has no build-tools with apksigner. Install them with sdkmanager ""build-tools;36.1.0""."
}
$apksigner = Join-Path $bt.FullName "apksigner.bat"
Info "sdk          $sdk"
Info "build-tools  $($bt.Name)"
# Gradle reads ANDROID_HOME; a machine that only set the older name still builds.
$env:ANDROID_HOME = $sdk

# ---- Signing ----------------------------------------------------------------
Step "Checking the signing variables"
$missing = @("AM_KEYSTORE_PATH", "AM_KEYSTORE_PASSWORD", "AM_KEY_ALIAS", "AM_KEY_PASSWORD") |
    Where-Object { -not [Environment]::GetEnvironmentVariable($_) }
if ($missing) {
    Fail ("Not set: " + ($missing -join ", ") + ". The signing key comes from the environment only (ADR-0025).")
}
if (-not (Test-Path $env:AM_KEYSTORE_PATH -PathType Leaf)) {
    Fail "AM_KEYSTORE_PATH is $($env:AM_KEYSTORE_PATH), which is not a file."
}
Info "keystore     $($env:AM_KEYSTORE_PATH)"

# ---- Build ------------------------------------------------------------------
Step "Running the unit tests and building the release variant"
if (Test-Path $apkBuilt) { Remove-Item $apkBuilt -Force }
Push-Location $androidDir
try {
    # Gradle writes progress to stderr; Continue so that is not an error, and the
    # exit code is the verdict.
    $ErrorActionPreference = "Continue"
    & (Join-Path $androidDir "gradlew.bat") --no-daemon --console=plain ":app:testReleaseUnitTest" ":app:assembleRelease" 2>&1 |
        ForEach-Object { Write-Host "  $_" }
    $rc = $LASTEXITCODE
    $ErrorActionPreference = "Stop"
} finally { Pop-Location }
if ($rc -ne 0) { Fail "Gradle failed (exit $rc)." }
if (-not (Test-Path $apkBuilt)) { Fail "Gradle succeeded but there is no $apkBuilt." }

# ---- Verify -----------------------------------------------------------------
Step "Verifying the signature"
$ErrorActionPreference = "Continue"
$verify = & $apksigner verify --verbose $apkBuilt 2>&1 | ForEach-Object { "$_" }
$rc = $LASTEXITCODE
$ErrorActionPreference = "Stop"
$verify | ForEach-Object { Info $_ }
if ($rc -ne 0) { Fail "apksigner does not accept $apkBuilt." }

# ---- dist\ ------------------------------------------------------------------
Step "Writing dist\"
$distDir = Join-Path $root "dist"
if (-not (Test-Path $distDir)) { New-Item -ItemType Directory -Path $distDir | Out-Null }
$apk = Join-Path $distDir "AssetNotifier-mobile-$version.apk"
Copy-Item $apkBuilt $apk -Force
$hash = (Get-FileHash -Algorithm SHA256 $apk).Hash.ToLower()
Info "apk     $apk"
Info "SHA-256 $hash"
Write-Host "`nDone." -ForegroundColor Green
