$ErrorActionPreference = 'Stop'
$dest = Join-Path $HOME '.agents/skills'
New-Item -ItemType Directory -Force -Path $dest | Out-Null
Get-ChildItem (Join-Path $PSScriptRoot '.agents/skills') -Directory | ForEach-Object {
  $target = Join-Path $dest $_.Name
  if (Test-Path $target) { Write-Warning "Skipped existing $target" }
  else { Copy-Item -LiteralPath $_.FullName -Destination $target -Recurse }
}
Write-Host 'Review AGENTS.md and merge desired rules into your existing Codex instructions manually.'
