# Windows equivalent of `make run`. Usage:  .\run.ps1            (tests + benchmark)
#                                           .\run.ps1 tournament
#                                           .\run.ps1 test | bench | full | serve
param([string]$Target = "run")
$ErrorActionPreference = "Stop"
$env:PYTHONPATH = "src"
$py = "python"
switch ($Target) {
  "test"       { & $py -m pytest -q tests }
  "bench"      { & $py -m mm.cli bench --profile sample --out results }
  "full"       { & $py -m mm.cli bench --profile full --out results_full }
  "tournament" { & $py -m mm.cli tournament --live }
  "serve"      { & $py -m mm.cli serve }
  default      { & $py -m pytest -q tests; if ($LASTEXITCODE -eq 0) { & $py -m mm.cli bench --profile sample --out results } }
}
