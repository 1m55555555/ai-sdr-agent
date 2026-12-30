$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$db = if (Test-Path "private/demo.sqlite") { "private/demo.sqlite" } else { "demo/demo.sqlite" }
if (!(Test-Path $db)) { throw "缺少演示库，请执行 start.ps1 使用空库或准备 demo/demo.sqlite。" }
$env:SDR_DB = $db
& ./start.ps1
