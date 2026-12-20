param([int]$Port = 4010)
$ErrorActionPreference = 'Stop'
python -X utf8 "$PSScriptRoot/mock_api.py" --port $Port
exit $LASTEXITCODE
