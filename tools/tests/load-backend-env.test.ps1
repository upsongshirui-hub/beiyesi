$ErrorActionPreference = 'Stop'
$taskEnvLoader = Join-Path $PSScriptRoot '../load_backend_env.ps1'
$taskEnvFile = [System.IO.Path]::GetTempFileName()
$taskEnvPrefix = 'JINKE_ENV_TEST_' + [System.Guid]::NewGuid().ToString('N').ToUpperInvariant() + '_'
$taskEnvKeys = @('EXISTING', 'PLAIN', 'LITERAL', 'QUOTED', 'SINGLE', 'SPACES', 'EMPTY', 'ATOMIC', 'BROKEN')
function Assert-EnvTest {
    param([bool]$Condition, [string]$Message)
    if (-not $Condition) { throw $Message }
}
function Read-TestValue {
    param([string]$Suffix)
    return [System.Environment]::GetEnvironmentVariable($taskEnvPrefix + $Suffix, 'Process')
}
try {
    [System.Environment]::SetEnvironmentVariable($taskEnvPrefix + 'EXISTING', 'process-wins', 'Process')
    $taskEnvFixture = @(
        '# whole-line comment', '',
        ($taskEnvPrefix + 'EXISTING=file-loses'),
        ($taskEnvPrefix + 'PLAIN=first'),
        ('  ' + $taskEnvPrefix + 'PLAIN = last=value#literal  '),
        ($taskEnvPrefix + 'LITERAL=$(1 + 2)'),
        ($taskEnvPrefix + 'QUOTED="$(throw not-executed)"'),
        ($taskEnvPrefix + "SINGLE='" + '$env:USERNAME' + "'"),
        ($taskEnvPrefix + 'SPACES="  keep spaces  "'),
        ($taskEnvPrefix + 'EMPTY=')
    )
    [System.IO.File]::WriteAllLines($taskEnvFile, $taskEnvFixture)
    $taskEnvOutput = @(& $taskEnvLoader -Path $taskEnvFile)
    Assert-EnvTest ($taskEnvOutput.Count -eq 0) 'Loader must not print environment data.'
    Assert-EnvTest ((Read-TestValue 'EXISTING') -ceq 'process-wins') 'Process environment must take precedence.'
    Assert-EnvTest ((Read-TestValue 'PLAIN') -ceq 'last=value#literal') 'Unquoted values and duplicate keys must be literal.'
    Assert-EnvTest ((Read-TestValue 'LITERAL') -ceq '$(1 + 2)') 'Expressions must remain literal.'
    Assert-EnvTest ((Read-TestValue 'QUOTED') -ceq '$(throw not-executed)') 'Double quotes must not cause evaluation.'
    Assert-EnvTest ((Read-TestValue 'SINGLE') -ceq '$env:USERNAME') 'Single quotes must not cause variable expansion.'
    Assert-EnvTest ((Read-TestValue 'SPACES') -ceq '  keep spaces  ') 'Quoted whitespace must be preserved.'
    Assert-EnvTest ([string]::IsNullOrEmpty((Read-TestValue 'EMPTY'))) 'An empty value must stay empty.'

    foreach ($taskEnvInvalid in @('BROKEN="do-not-disclose-test-value', 'bad-key=do-not-disclose-test-value', 'export BROKEN=do-not-disclose-test-value', 'BROKEN="ok" trailing-do-not-disclose-test-value')) {
        [System.IO.File]::WriteAllLines($taskEnvFile, @(($taskEnvPrefix + 'ATOMIC=must-not-apply'), ($taskEnvPrefix + $taskEnvInvalid)))
        $taskEnvCaught = $null
        try { & $taskEnvLoader -Path $taskEnvFile } catch { $taskEnvCaught = $_ }
        Assert-EnvTest ($null -ne $taskEnvCaught) 'Malformed entries must fail.'
        $taskEnvErrorText = $taskEnvCaught | Out-String
        Assert-EnvTest ($taskEnvErrorText.Contains('line 2')) 'Errors must identify the line number.'
        Assert-EnvTest (-not $taskEnvErrorText.Contains('do-not-disclose-test-value')) 'Errors must not disclose input values.'
        Assert-EnvTest ($null -eq (Read-TestValue 'ATOMIC')) 'Invalid files must not partially change the environment.'
    }
    $taskEnvOutput = @(& $taskEnvLoader -Path ($taskEnvFile + '.missing'))
    Assert-EnvTest ($taskEnvOutput.Count -eq 0) 'A missing optional environment file should be silent.'
    Write-Output 'PASS: literal parsing, quotes, precedence, atomic validation and sanitized errors.'
} finally {
    foreach ($taskEnvKey in $taskEnvKeys) {
        [System.Environment]::SetEnvironmentVariable($taskEnvPrefix + $taskEnvKey, $null, 'Process')
    }
    Remove-Item -LiteralPath $taskEnvFile -Force
}
