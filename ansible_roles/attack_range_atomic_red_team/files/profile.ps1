# Import powershell-yaml if available
if (Get-Module -ListAvailable -Name powershell-yaml) {
    Import-Module powershell-yaml -ErrorAction SilentlyContinue
}

# Import Invoke-AtomicRedTeam and point it at the atomics folder installed by the role
$atomicRedTeamModule = "C:\AtomicRedTeam\invoke-atomicredteam\Invoke-AtomicRedTeam.psd1"
if (Test-Path $atomicRedTeamModule) {
    Import-Module $atomicRedTeamModule -Force -ErrorAction SilentlyContinue
    $PSDefaultParameterValues = @{"Invoke-AtomicTest:PathToAtomicsFolder" = "C:\AtomicRedTeam\atomics"}
}
