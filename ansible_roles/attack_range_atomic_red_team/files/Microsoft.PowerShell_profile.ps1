# Import Invoke-AtomicRedTeam and point it at the atomics folder installed by the role
$atomicRedTeamModule = "/root/AtomicRedTeam/invoke-atomicredteam/Invoke-AtomicRedTeam.psd1"
if (Test-Path $atomicRedTeamModule) {
    Import-Module $atomicRedTeamModule -Force -ErrorAction SilentlyContinue
    $PSDefaultParameterValues = @{"Invoke-AtomicTest:PathToAtomicsFolder" = "/root/AtomicRedTeam/atomics"}
}
