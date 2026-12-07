# Called by Start-Career-Demo.cmd. Keep relative paths anchored to this checkout.
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$envDir = Join-Path $PSScriptRoot '.career-venv'
$python = Join-Path $envDir 'Scripts\python.exe'
$stamp = Join-Path $envDir 'requirements.sha256'

function Find-Python {
    # Windows PowerShell 5 treats a probe's redirected stderr as an error record.
    $ErrorActionPreference = 'Continue'
    $installed = Join-Path $env:LOCALAPPDATA 'Programs\Python\Python313\python.exe'
    foreach ($candidate in @('py.exe', 'python.exe', $installed)) {
        $command = Get-Command $candidate -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        if (!$command) { continue }
        $arguments = @()
        if ($candidate -eq 'py.exe') { $arguments += '-3' }
        $encoded = & $command.Source @arguments -I -c 'import json, sys; print(json.dumps(sys.executable)) if sys.version_info >= (3, 11) else sys.exit(1)' 2>$null
        if ($LASTEXITCODE -eq 0 -and $encoded) {
            $path = ConvertFrom-Json -InputObject $encoded
            if (Test-Path -LiteralPath $path) { return $path }
        }
    }
}

function Test-LocalPython([string]$probe) {
    $ErrorActionPreference = 'Continue'
    & $python -I -B -c $probe *> $null
    return $LASTEXITCODE -eq 0
}

try {
    [IO.Directory]::CreateDirectory($envDir) | Out-Null
    # Release the file handle before serving, so another click can reopen the app.
    $lockPath = Join-Path $envDir 'setup.lock'
    $deadline = [DateTime]::UtcNow.AddMinutes(5)
    while ($true) {
        try {
            $lock = [IO.File]::Open($lockPath, 'OpenOrCreate', 'ReadWrite', 'None')
            break
        } catch [IO.IOException] {
            if ([DateTime]::UtcNow -ge $deadline) { throw 'Setup is busy. Let the first window finish, then open Career Ops again.' }
            Start-Sleep -Milliseconds 300
        }
    }
    try {
        $ready = $false
        if (Test-Path -LiteralPath $python) {
            $ready = Test-LocalPython 'import pip, sys; sys.exit(sys.version_info < (3, 11) or sys.prefix == sys.base_prefix)'
        }
        if (!$ready) {
            $base = Find-Python
            if (!$base) {
                if (!(Get-Command winget.exe -ErrorAction SilentlyContinue)) {
                    throw 'Install Python 3.11 or newer from https://www.python.org/downloads/windows/ and double-click Start-Career-Demo.cmd again.'
                }
                Write-Host 'Installing Python 3.13 for your Windows user with WinGet...'
                & winget.exe install --id Python.Python.3.13 --exact --source winget --scope user
                $base = Find-Python
                if (!$base) { throw 'Python setup did not finish. Install Python 3.11+ from https://www.python.org/downloads/windows/ and reopen Career Ops.' }
            }
            Write-Host 'Preparing the Career Ops Python environment...'
            & $base -I -m venv $envDir
            if ($LASTEXITCODE -ne 0) { throw 'Could not prepare the local Python environment. Check folder write access and free disk space.' }
        }

        $sha = [Security.Cryptography.SHA256]::Create()
        try {
            $hash = [Convert]::ToBase64String($sha.ComputeHash([IO.File]::ReadAllBytes((Join-Path $PSScriptRoot 'requirements.txt'))))
        } finally { $sha.Dispose() }
        $saved = if (Test-Path -LiteralPath $stamp) { Get-Content -LiteralPath $stamp -Raw }
        $repair = $false
        if ($ready -and $saved -eq $hash) {
            $repair = !(Test-LocalPython 'import fitz; assert callable(fitz.open)')
        }
        if (!$ready -or $saved -ne $hash -or $repair) {
            Write-Host 'Installing Career Ops dependencies...'
            $options = @()
            if ($repair) { $options += '--force-reinstall' }
            & $python -I -m pip --disable-pip-version-check install @options -r requirements.txt
            if ($LASTEXITCODE -ne 0) { throw 'Dependency setup failed. Check internet access and double-click the launcher to retry.' }
            & $python -I -B -c 'import fitz; assert callable(fitz.open)'
            if ($LASTEXITCODE -ne 0) { throw 'The PDF library could not be loaded. Check the Python installation and retry.' }
            [IO.File]::WriteAllText($stamp, $hash)
        }
    } finally {
        $lock.Dispose()
    }
    & $python -E -s -B demo.py --port 8766 --open
    exit $LASTEXITCODE
} catch {
    Write-Host ("Career Ops: " + $_.Exception.Message)
    exit 1
}
