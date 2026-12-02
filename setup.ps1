$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
if (!(Test-Path -LiteralPath '.venv\Scripts\python.exe')) {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        $fitMirrorInterpreter = $null
        foreach ($fitMirrorVersion in @('3.13', '3.12', '3.11', '3.10')) {
            # Windows PowerShell 5 treats a missing runtime's stderr as an
            # error record. A failed probe must continue to the next version.
            $fitMirrorPreviousPreference = $ErrorActionPreference
            try {
                $ErrorActionPreference = 'Continue'
                & py "-$fitMirrorVersion" -c "import sys; assert sys.maxsize > 2**32" 2>$null
                $fitMirrorProbeExit = $LASTEXITCODE
            } finally {
                $ErrorActionPreference = $fitMirrorPreviousPreference
            }
            if ($fitMirrorProbeExit -eq 0) {
                $fitMirrorInterpreter = "-$fitMirrorVersion"
                break
            }
        }
        if (!$fitMirrorInterpreter) { throw 'Install 64-bit Python 3.13 (or 3.10-3.12) first.' }
        & py $fitMirrorInterpreter -m venv .venv
    } else {
        & python -c "import sys; assert (3,10) <= sys.version_info[:2] <= (3,13) and sys.maxsize > 2**32"
        if ($LASTEXITCODE -ne 0) { throw 'Install 64-bit Python 3.10-3.13 first.' }
        & python -m venv .venv
    }
    if ($LASTEXITCODE -ne 0) { throw 'Install Python 3.10 to 3.13 first.' }
}
& '.\.venv\Scripts\python.exe' -c "import sys; assert (3,10) <= sys.version_info[:2] <= (3,13) and sys.maxsize > 2**32, '64-bit Python 3.10-3.13 required'"
if ($LASTEXITCODE -ne 0) { throw 'Unsupported Python version.' }
& '.\.venv\Scripts\python.exe' -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed. Check network and retry.' }
& '.\.venv\Scripts\python.exe' tools\setup_model.py
if ($LASTEXITCODE -ne 0) { throw 'Model setup failed. Check network and retry.' }
Write-Host 'Setup complete. Run start.cmd.'
