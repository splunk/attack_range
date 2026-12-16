Enable-PSRemoting -Force -SkipNetworkProfileCheck
winrm quickconfig -q
winrm quickconfig -transport:http

# Configure WinRM with optimized settings
powershell.exe -c "winrm set winrm/config '@{MaxTimeoutms=\`"3600000\`"}'"
powershell.exe -c "winrm set winrm/config/winrs '@{MaxMemoryPerShellMB=\`"2048\`"; MaxShellsPerUser=\`"50\`"; MaxProcessesPerShell=\`"25\`"; IdleTimeout=\`"3600000\`"}'"
powershell.exe -c "winrm set winrm/config/service '@{AllowUnencrypted=\`"true\`"; MaxConcurrentOperations=\`"4294967295\`"; MaxConcurrentOperationsPerUser=\`"4294967295\`"; MaxConnections=\`"4294967295\`"}'"
powershell.exe -c "winrm set winrm/config/service/auth '@{Basic=\`"true\`"}'"
powershell.exe -c "winrm set winrm/config/client/auth '@{Basic=\`"true\`"}'"
powershell.exe -c "winrm set winrm/config/listener?Address=*+Transport=HTTP '@{Port=\`"5985\`"}'"
powershell.exe -c "winrm set winrm/config/client '@{TrustedHosts=\`"*\`"}'"

# Configure firewall rules
netsh advfirewall firewall set rule group="Windows Remote Administration" new enable=yes
netsh advfirewall firewall set rule name="Windows Remote Management (HTTP-In)" new enable=yes action=allow remoteip=any
netsh advfirewall firewall add rule name="Port 5985" dir=in action=allow protocol=TCP localport=5985
# Allow SMB from the lab (psexec, nxc smb, lateral movement). Explicit rule because the
# built-in File and Printer Sharing rules only allow LocalSubnet on the Public profile.
netsh advfirewall firewall add rule name="SMB 445" protocol=TCP dir=in localport=445 action=allow
# Allow RPC from the lab so WMI/DCOM execution works (wmiexec, dcomexec, nxc --exec-method wmiexec):
# 135 is the endpoint mapper; the session then moves to a dynamic RPC port.
netsh advfirewall firewall add rule name="RPC Endpoint Mapper 135" protocol=TCP dir=in localport=RPC-EPMap action=allow
netsh advfirewall firewall add rule name="RPC Dynamic Ports" protocol=TCP dir=in localport=RPC action=allow

# Configure WinRM service for auto-start and recovery
reg add HKCU\Software\Microsoft\Windows\CurrentVersion\RunOnce /v StartWinRM /t REG_SZ /f /d "cmd.exe /c 'sc config winrm start= auto & sc start winrm'"
sc.exe config winrm start= auto
sc.exe failure winrm reset= 0 actions= restart/5000/restart/5000/restart/5000

# Restart WinRM service
Restart-Service winrm

# Set LocalAccountTokenFilterPolicy to 1 for better authentication
$token_path = "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System"
$token_prop_name = "LocalAccountTokenFilterPolicy"
$token_key = Get-Item -Path $token_path
$token_value = $token_key.GetValue($token_prop_name, $null)
if ($token_value -ne 1) {
    if ($null -ne $token_value) {
        Remove-ItemProperty -Path $token_path -Name $token_prop_name
    }
    New-ItemProperty -Path $token_path -Name $token_prop_name -Value 1 -PropertyType DWORD > $null
}

