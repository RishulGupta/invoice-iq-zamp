[CmdletBinding()]
param(
    [Parameter(Mandatory)]
    [string]$Destination
)

$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$target = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Destination)
if (Test-Path -LiteralPath $target) {
    throw 'Choose a new destination folder so the export cannot overwrite existing files.'
}

$files = git -C $repo -c core.quotepath=false ls-files --cached --others --exclude-standard
if ($LASTEXITCODE -ne 0) {
    throw 'Could not list the source files.'
}
$excluded = '(^|/)(\.git|\.vercel|\.agents|\.codex|\.aws|_reference_repos|cookies\.txt|test_output\.html)(/|$)|(^|/)\.env(?!\.example$)(\.|$)|\.(pem|key|log)$'
New-Item -ItemType Directory -Path $target | Out-Null
foreach ($file in ($files | Sort-Object -Unique)) {
    $source = Join-Path $repo $file
    if ($file -match $excluded -or !(Test-Path -LiteralPath $source -PathType Leaf)) {
        continue
    }

    $output = Join-Path $target $file
    New-Item -ItemType Directory -Path (Split-Path $output) -Force | Out-Null
    Copy-Item -LiteralPath $source -Destination $output
}
Write-Output $target
