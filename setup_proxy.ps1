# setup_proxy.ps1 - Windows Cloudflare WARP
# Same flow as Wispbyte: disconnect, registration delete, registration new, connect.
# windows-latest keeps the runner NIC, so WARP runs in local proxy mode.
# On success, IS_PROXY and PROXY_SERVER are written for app.py.

$ErrorActionPreference = "Stop"
if (Get-Variable -Name PSNativeCommandUseErrorActionPreference -ErrorAction SilentlyContinue) {
    $PSNativeCommandUseErrorActionPreference = $false
}

function Write-EnvLine([string]$line) {
    if ($env:GITHUB_ENV) {
        [System.IO.File]::AppendAllText($env:GITHUB_ENV, $line + "`n", (New-Object System.Text.UTF8Encoding($false)))
    } else {
        Write-Host "[ENV] $line"
    }
}

$ProxyPort = 40000
$MsiUrl = "https://1111-releases.cloudflareclient.com/windows/Cloudflare_WARP_Release-x64.msi"
$MsiPath = Join-Path $env:TEMP "Cloudflare_WARP_Release-x64.msi"

function Get-WarpCliPath {
    $candidates = @(
        (Join-Path $env:ProgramFiles "Cloudflare\Cloudflare WARP\warp-cli.exe")
    )
    if (${env:ProgramFiles(x86)}) {
        $candidates += (Join-Path ${env:ProgramFiles(x86)} "Cloudflare\Cloudflare WARP\warp-cli.exe")
    }
    foreach ($path in $candidates) {
        if (Test-Path -LiteralPath $path) { return $path }
    }
    $cmd = Get-Command warp-cli -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    return $null
}

function Invoke-WarpCli {
    param([Parameter(Mandatory = $true)][string[]]$WarpArgs)

    $outFile = Join-Path $env:TEMP "warp-cli-out.txt"
    $errFile = Join-Path $env:TEMP "warp-cli-err.txt"
    Remove-Item -LiteralPath $outFile, $errFile -Force -ErrorAction SilentlyContinue

    Write-Host "[INFO] warp-cli --accept-tos $($WarpArgs -join ' ')"
    $argList = @("--accept-tos") + $WarpArgs
    $proc = Start-Process -FilePath $script:WarpCli -ArgumentList $argList -Wait -PassThru -WindowStyle Hidden -RedirectStandardOutput $outFile -RedirectStandardError $errFile

    $text = ""
    if (Test-Path -LiteralPath $outFile) {
        $text += [string](Get-Content -LiteralPath $outFile -Raw -ErrorAction SilentlyContinue)
    }
    if (Test-Path -LiteralPath $errFile) {
        $text += [string](Get-Content -LiteralPath $errFile -Raw -ErrorAction SilentlyContinue)
    }
    if ($text.Trim()) { Write-Host $text.Trim() }
    return [pscustomobject]@{ Code = $proc.ExitCode; Output = $text }
}

function Start-WarpService {
    $service = Get-Service -Name "CloudflareWARP" -ErrorAction SilentlyContinue
    if (-not $service) {
        $service = Get-Service | Where-Object { $_.DisplayName -like "*Cloudflare*WARP*" } | Select-Object -First 1
    }
    if (-not $service) {
        Write-Host "[WARN] Cloudflare WARP service was not found, trying warp-cli anyway"
        return
    }
    if ($service.Status -ne "Running") {
        Write-Host "[INFO] Starting service $($service.Name)"
        Start-Service -Name $service.Name
    }
}

function Wait-WarpReady {
    for ($i = 1; $i -le 30; $i++) {
        $result = Invoke-WarpCli -WarpArgs @("status")
        if ($result.Output -match "Status update|Status:|Connected|Disconnected|Connecting") {
            if ($result.Output -notmatch "Unable to connect|did not become ready|connection refused") {
                return $true
            }
        }
        Write-Host "[INFO] Waiting for WARP service ($i/30)..."
        Start-Sleep -Seconds 2
    }
    return $false
}

function Set-WarpProxyMode {
    $mode = Invoke-WarpCli -WarpArgs @("mode", "proxy")
    if ($mode.Code -ne 0) {
        Write-Host "[WARN] warp-cli mode proxy failed, trying set-mode"
        $mode = Invoke-WarpCli -WarpArgs @("set-mode", "proxy")
    }
    if ($mode.Code -ne 0) { return $false }

    $port = Invoke-WarpCli -WarpArgs @("proxy", "port", "$ProxyPort")
    if ($port.Code -ne 0) {
        $port = Invoke-WarpCli -WarpArgs @("set-proxy-port", "$ProxyPort")
    }
    if ($port.Code -ne 0) {
        Write-Host "[WARN] Could not set proxy port, using default $ProxyPort"
    }
    return $true
}

function Connect-WarpFresh {
    Invoke-WarpCli -WarpArgs @("disconnect") | Out-Null
    Start-Sleep -Seconds 2
    Invoke-WarpCli -WarpArgs @("registration", "delete") | Out-Null
    Start-Sleep -Seconds 2

    $created = Invoke-WarpCli -WarpArgs @("registration", "new")
    if ($created.Code -ne 0 -and $created.Output -notmatch "Success|success|Registered|registered|Already") {
        return $false
    }
    if (-not (Set-WarpProxyMode)) { return $false }

    $connected = Invoke-WarpCli -WarpArgs @("connect")
    if ($connected.Code -ne 0 -and $connected.Output -notmatch "Success|success|Connected|Already") {
        return $false
    }
    return $true
}

function Test-WarpProxy {
    foreach ($scheme in @("socks5h", "socks5")) {
        $proxy = "${scheme}://127.0.0.1:$ProxyPort"
        $out = (& curl.exe -x $proxy -s --max-time 20 "https://api.ipify.org" | Out-String).Trim()
        if ($LASTEXITCODE -eq 0 -and $out -match '^[0-9a-fA-F:.]+$') {
            return $out
        }
    }
    return $null
}

try {
    $oldIp = (& curl.exe -s --max-time 10 "https://api.ipify.org" | Out-String).Trim()
    if ($LASTEXITCODE -eq 0 -and $oldIp) {
        Write-Host "[INFO] Current IP: $oldIp"
    } else {
        Write-Host "[INFO] Current IP: unknown"
    }
} catch {
    Write-Host "[INFO] Current IP: unknown"
}

$script:WarpCli = Get-WarpCliPath

if (-not $script:WarpCli) {
    Write-Host "[INFO] Downloading Cloudflare WARP"
    try {
        Invoke-WebRequest -Uri $MsiUrl -OutFile $MsiPath -UseBasicParsing -TimeoutSec 180
    } catch {
        Write-Host "[ERROR] WARP download failed: $($_.Exception.Message)"
        exit 1
    }
    Write-Host "[INFO] Installing WARP"
    $msiArgs = "/i `"$MsiPath`" /qn /norestart"
    $install = Start-Process -FilePath "msiexec.exe" -ArgumentList $msiArgs -Wait -PassThru -WindowStyle Hidden
    if ($install.ExitCode -ne 0 -and $install.ExitCode -ne 3010) {
        Write-Host "[ERROR] WARP install failed, msiexec exit $($install.ExitCode)"
        exit 1
    }
    $script:WarpCli = Get-WarpCliPath
}

if (-not $script:WarpCli) {
    Write-Host "[ERROR] warp-cli.exe was not found"
    exit 1
}
Write-Host "[INFO] warp-cli: $($script:WarpCli)"

Start-WarpService
if (-not (Wait-WarpReady)) {
    Write-Host "[ERROR] WARP service is not ready"
    exit 1
}

foreach ($attempt in 1..2) {
    Write-Host "[INFO] Registering and connecting WARP ($attempt/2)..."
    if (-not (Connect-WarpFresh)) {
        Write-Host "[WARN] WARP registration or connect command failed"
    }
    for ($i = 1; $i -le 10; $i++) {
        $status = Invoke-WarpCli -WarpArgs @("status")
        $ip = Test-WarpProxy
        if ($ip) {
            Write-Host "[INFO] WARP connected, exit IP: $ip"
            Write-EnvLine "IS_PROXY=true"
            Write-EnvLine "PROXY_SERVER=socks5://127.0.0.1:$ProxyPort"
            exit 0
        }
        if ($status.Output -match "Connected") {
            Write-Host "[INFO] Status is Connected, waiting for proxy port ($i/10)..."
        } else {
            Write-Host "[INFO] Waiting for WARP ($i/10)..."
        }
        Start-Sleep -Seconds 3
    }
}

Write-Host "[ERROR] WARP proxy is not usable"
Invoke-WarpCli -WarpArgs @("status") | Out-Null
exit 1
