$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$pluginOutput = Join-Path $projectRoot "CollimationAssistant.NINAPlugin\bin\Release\net8.0-windows"
$ninaPluginFolder = Join-Path $env:LOCALAPPDATA "NINA\Plugins\Newtonian Collimation Assistant"

Push-Location $projectRoot
try {
    $env:DOTNET_CLI_HOME = Join-Path $projectRoot ".dotnet-home"
    dotnet build .\CollimationAssistant.NINAPlugin\CollimationAssistant.NINAPlugin.csproj -f net8.0-windows -c Release

    New-Item -ItemType Directory -Path $ninaPluginFolder -Force | Out-Null
    Copy-Item -Path (Join-Path $pluginOutput "*") -Destination $ninaPluginFolder -Recurse -Force
    Write-Host "Installed Newtonian Collimation Assistant to:"
    Write-Host $ninaPluginFolder
    Write-Host "Restart NINA to load the updated plugin."
} finally {
    Pop-Location
}
