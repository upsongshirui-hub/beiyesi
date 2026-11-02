param([Parameter(Mandatory = $true)][string]$Path)

# Treat the file as data. Never dot-source it or evaluate/interpolate its values.
# Validate the entire file before changing the process environment.
if (-not (Test-Path -LiteralPath $Path)) { return }
if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
    throw 'Unable to read the backend environment file.'
}
try {
    $taskEnvLines = [System.IO.File]::ReadAllLines((Resolve-Path -LiteralPath $Path).Path)
} catch {
    throw 'Unable to read the backend environment file.'
}
$taskEnvValues = [System.Collections.Generic.Dictionary[string, string]]::new([System.StringComparer]::OrdinalIgnoreCase)
$taskEnvLineNumber = 0
foreach ($taskEnvLine in $taskEnvLines) {
    $taskEnvLineNumber++
    $taskEnvText = $taskEnvLine.Trim()
    if ($taskEnvText.Length -eq 0 -or $taskEnvText.StartsWith('#')) { continue }
    if ($taskEnvText -notmatch '^([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$') {
        throw ("Invalid environment file entry at line {0}. Expected KEY=VALUE." -f $taskEnvLineNumber)
    }
    $taskEnvKey = $Matches[1]
    $taskEnvValue = $Matches[2].Trim()
    if ($taskEnvValue.Contains('"') -or $taskEnvValue.Contains("'")) {
        if ($taskEnvValue -cmatch '^"[^"]*"$' -or $taskEnvValue -cmatch "^'[^']*'$") {
            $taskEnvValue = $taskEnvValue.Substring(1, $taskEnvValue.Length - 2)
        } else {
            throw ("Invalid environment file quoting at line {0}. Quote the complete value without embedded matching quotes." -f $taskEnvLineNumber)
        }
    }
    $taskEnvValues[$taskEnvKey] = $taskEnvValue
}
foreach ($taskEnvEntry in $taskEnvValues.GetEnumerator()) {
    if ($null -eq [System.Environment]::GetEnvironmentVariable($taskEnvEntry.Key, 'Process')) {
        [System.Environment]::SetEnvironmentVariable($taskEnvEntry.Key, $taskEnvEntry.Value, 'Process')
    }
}
