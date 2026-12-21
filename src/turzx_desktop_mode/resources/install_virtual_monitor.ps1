# installs, reconfigures or removes the virtual display driver with a mode matching the screen.
# must run as administrator; log in %TEMP%\turzx_desktop_mode_vdd.log
param(
    [int]$Width = 1920,
    [int]$Height = 462,
    [int]$RefreshRate = 60,
    [switch]$Uninstall
)
$ErrorActionPreference = 'Stop'
Start-Transcript -Path (Join-Path $env:TEMP 'turzx_desktop_mode_vdd.log') -Force | Out-Null
$code = 0
try {
    $pkgRoot = "$env:LOCALAPPDATA\Microsoft\WinGet\Packages"
    $pkg = Get-ChildItem $pkgRoot -Directory -Filter 'VirtualDrivers.Virtual-Display-Driver*' -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $pkg -and -not $Uninstall) {
        winget install -e --id VirtualDrivers.Virtual-Display-Driver --accept-package-agreements --accept-source-agreements --disable-interactivity
        $pkg = Get-ChildItem $pkgRoot -Directory -Filter 'VirtualDrivers.Virtual-Display-Driver*' | Select-Object -First 1
    }
    if (-not $pkg) { throw 'Virtual Display Driver package not found (winget VirtualDrivers.Virtual-Display-Driver).' }
    $devcon = Join-Path $pkg.FullName 'Dependencies\devcon.exe'
    $drv = Join-Path $pkg.FullName 'SignedDrivers\x86\VDD'   # holds the amd64 driver
    $hwid = 'Root\MttVDD'

    if ($Uninstall) {
        & $devcon remove $hwid
        Write-Host 'Virtual monitor removed.'
        exit 0
    }

    # only the screen's mode (the first one is the default) plus a 1080p fallback
    $cfgDir = 'C:\VirtualDisplayDriver'
    New-Item -ItemType Directory -Force $cfgDir | Out-Null
    $cfgFile = Join-Path $cfgDir 'vdd_settings.xml'
    $src = if (Test-Path $cfgFile) { $cfgFile } else { Join-Path $drv 'vdd_settings.xml' }
    [xml]$xml = Get-Content $src -Raw
    $res = $xml.vdd_settings.resolutions
    foreach ($r in @($res.SelectNodes('resolution'))) { [void]$res.RemoveChild($r) }
    foreach ($wh in @(@($Width, $Height), @(1920, 1080))) {
        $n = $xml.CreateElement('resolution')
        foreach ($kv in @(@('width', $wh[0]), @('height', $wh[1]), @('refresh_rate', $RefreshRate))) {
            $e = $xml.CreateElement($kv[0]); $e.InnerText = "$($kv[1])"; [void]$n.AppendChild($e)
        }
        [void]$res.AppendChild($n)
    }
    $xml.vdd_settings.monitors.count = '1'
    $xml.Save($cfgFile)
    Write-Host "Settings written to $cfgFile ($Width x $Height @ $RefreshRate Hz)"

    # trust the driver's signing certificate, then install or restart the device
    $sig = Get-AuthenticodeSignature (Join-Path $drv 'mttvdd.cat')
    if ($sig.SignerCertificate) {
        foreach ($store in 'Root', 'TrustedPublisher') {
            $s = New-Object System.Security.Cryptography.X509Certificates.X509Store($store, 'LocalMachine')
            $s.Open('ReadWrite'); $s.Add($sig.SignerCertificate); $s.Close()
        }
    }
    $installed = (& $devcon hwids $hwid | Select-String -SimpleMatch $hwid) -ne $null
    if ($installed) {
        & $devcon restart $hwid
    } else {
        & $devcon install (Join-Path $drv 'MttVDD.inf') $hwid
    }
    if ($LASTEXITCODE -ne 0) { throw "devcon failed with code $LASTEXITCODE" }
    Write-Host 'Done.'
} catch {
    Write-Host "ERROR: $_"
    $code = 1
} finally {
    Stop-Transcript | Out-Null
}
exit $code
