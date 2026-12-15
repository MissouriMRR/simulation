<#
Hardware in the loop: the firewall rules that let devices on the network reach the
simulated vehicles' MAVLink ports. Two rules, inbound TCP on Private networks only: one in Windows Defender Firewall
and one in the Hyper-V firewall that guards WSL, where ArduPilot SITL listens.

    hil_firewall.ps1 add       add (or replace) both rules; needs an administrator
    hil_firewall.ps1 remove    remove both rules; needs an administrator
    hil_firewall.ps1 check [DEVICE ...]
        say whether each rule is there (windows=yes|no, wsl=yes|no), and the network category Windows reaches each
        device through (network A=Private|Public|DomainAuthenticated|unknown)
#>
param(
    [Parameter(Mandatory = $true)][ValidateSet("add", "remove", "check")][string]$Action,
    [Parameter(ValueFromRemainingArguments = $true)][string[]]$Devices = @()
)
$ErrorActionPreference = "Stop"

$Rule = "MRRSimulator-HIL-MAVLink"         # core/hardware.py FIREWALL_RULE
$WslRule = "MRRSimulator-HIL-MAVLink-WSL"  # core/hardware.py FIREWALL_RULE_WSL
$WslVm = "{40E0AC32-46A5-438A-A0B2-2B479E8F2E90}"  # WSL's VM creator ID
# Vehicle i's MAVLink port (SERIAL1) for the 100 vehicles the launcher can start (core/ports.py); not 5763+10i,
# the launcher's own health checks
$Ports = 0..99 | ForEach-Object { "$(5762 + 10 * $_)" }
$Display = "MRRSimulator: devices on the network fly simulated vehicles (MAVLink)"

function Test-Administrator {
    $identity = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
    return $identity.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Remove-Rules {
    Remove-NetFirewallRule -Name $Rule -ErrorAction SilentlyContinue
    Remove-NetFirewallHyperVRule -Name $WslRule -ErrorAction SilentlyContinue
}

function Test-Rule([object]$Found) {
    return [bool]($Found | Where-Object { "$($_.Enabled)" -eq "True" })
}

switch ($Action) {
    "add" {
        if (-not (Test-Administrator)) { Write-Error "adding the firewall rules needs an administrator"; exit 1 }
        Remove-Rules
        New-NetFirewallRule -Name $Rule -DisplayName $Display -Direction Inbound -Protocol TCP -LocalPort $Ports `
            -Profile Private -Action Allow | Out-Null
        New-NetFirewallHyperVRule -Name $WslRule -DisplayName $Display -Direction Inbound -VMCreatorId $WslVm `
            -Protocol TCP -LocalPorts $Ports -Profiles Private -Action Allow | Out-Null
    }
    "remove" {
        if (-not (Test-Administrator)) { Write-Error "removing the firewall rules needs an administrator"; exit 1 }
        Remove-Rules
    }
    "check" {
        $windows = Test-Rule (Get-NetFirewallRule -Name $Rule -ErrorAction SilentlyContinue)
        $wsl = Test-Rule (Get-NetFirewallHyperVRule -Name $WslRule -ErrorAction SilentlyContinue)
        "windows=$(if ($windows) { 'yes' } else { 'no' })"
        "wsl=$(if ($wsl) { 'yes' } else { 'no' })"
        foreach ($device in $Devices) {
            $category = "unknown"
            $route = Find-NetRoute -RemoteIPAddress $device -ErrorAction SilentlyContinue | Select-Object -First 1
            if ($route) {
                $profile = Get-NetConnectionProfile -InterfaceIndex $route.InterfaceIndex -ErrorAction SilentlyContinue
                if ($profile) { $category = "$($profile.NetworkCategory)" }
            }
            "network $device=$category"
        }
    }
}
