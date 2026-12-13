# Batch 10：非 DB 寫入的鎖定依賴驗收。完整 PG 仍需獨立 DB。
$ErrorActionPreference = 'Stop'
function Check($label, [scriptblock]$command) {
    Write-Host "=== $label ==="
    & $command
    if ($LASTEXITCODE -ne 0) { throw "$label failed: $LASTEXITCODE" }
}
Check 'Repository policy' { uv run --no-project --python 3.12 python scripts/check_repository.py --require-locks }
Check 'Locked dependencies & production build' { uv run --no-project --python 3.12 python scripts/setup_dependencies.py --build }
Check 'Contract and schema' { uv run --locked python scripts/check_structure.py }
Check 'Frontend logic' { uv run --locked python scripts/check_frontend.py }
$old = $env:FRESHCHEF_PG_TEST
try {
    $env:FRESHCHEF_PG_TEST = "0"
    Check 'Python tests (PG tests intentionally skipped)' { uv run --locked pytest -q -rs }
} finally { $env:FRESHCHEF_PG_TEST = $old }
Write-Host 'Completed. Review skips; PostgreSQL integration and browser acceptance are separate.'
