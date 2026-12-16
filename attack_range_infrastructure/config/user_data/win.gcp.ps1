<powershell>
# GCP runs windows-startup-script-ps1 on every boot. The marker keeps this to the first boot.
$marker = "C:\ProgramData\attack-range\bootstrap.done"
if (Test-Path $marker) { exit 0 }

# GCP Windows images ship with the built-in Administrator disabled. Enable it with the range password.
$admin = [adsi]("WinNT://./Administrator, user")
$admin.PSBase.Invoke("SetPassword", "$PASSWORD$")
Enable-LocalUser -Name Administrator

# Stop WinRM service first
net stop winrm

# Configure WinRM from scratch
winrm quickconfig -q
winrm set winrm/config '@{MaxTimeoutms="1800000"}'
winrm set winrm/config/winrs '@{MaxMemoryPerShellMB="1024"}'
winrm set winrm/config/service '@{AllowUnencrypted="true"}'
winrm set winrm/config/service/auth '@{Basic="true"}'
winrm set winrm/config/client/auth '@{Basic="true"}'
winrm set winrm/config/listener?Address=*+Transport=HTTP '@{Port="5985"}'

# Configure firewall rules
netsh advfirewall firewall add rule name="WinRM 5985" protocol=TCP dir=in localport=5985 action=allow
netsh advfirewall firewall add rule name="WinRM 5986" protocol=TCP dir=in localport=5986 action=allow

# Enable PSRemoting and skip network profile check
Enable-PSRemoting -SkipNetworkProfileCheck -Force

# Configure WinRM service
sc.exe config winrm start=auto
net start winrm

# Enable RDP
Set-ItemProperty -Path 'HKLM:\System\CurrentControlSet\Control\Terminal Server' -name "fDenyTSConnections" -value 0

# Extend C drive
$drive_letter = "C"
$size = (Get-PartitionSupportedSize -DriveLetter $drive_letter)
Resize-Partition -DriveLetter $drive_letter -Size $size.SizeMax

New-Item -ItemType Directory -Force -Path (Split-Path $marker) | Out-Null
New-Item -ItemType File -Force -Path $marker | Out-Null
</powershell>
