$domain = $args[0]
$password = $args[2] | ConvertTo-SecureString -asPlainText -Force
$username = $args[1]
$credential = New-Object System.Management.Automation.PSCredential($username,$password)

# Check if computer is already in the domain
$currentDomain = (Get-WmiObject Win32_ComputerSystem).Domain
if ($currentDomain -eq $domain) {
    Write-Host "Computer is already joined to domain $domain"
    exit 0
}

Add-Computer -DomainName $domain -Credential $credential
