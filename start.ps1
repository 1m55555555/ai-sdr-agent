$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$env:SDR_LLM_BASE="http://127.0.0.1:11434/v1"
$env:SDR_MODEL="qwen2.5:3b"
$env:SDR_LLM_KEY="ollama"
python -m uvicorn app.main:app --host 127.0.0.1 --port 8765
