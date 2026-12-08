# Abre o Radar no celular, de qualquer lugar (4G), com HTTPS (o GPS do celular funciona).
# Roda o app neste computador e cria um túnel gratuito da Cloudflare ("quick tunnel", sem conta).
#
# Uso, no PowerShell, dentro da pasta unniglass-radar:
#   powershell -ExecutionPolicy Bypass -File .\celular_windows.ps1
#
# - O computador precisa ficar ligado e com esta janela aberta enquanto a equipe estiver na rua.
# - O link https://....trycloudflare.com muda a cada vez que o script é aberto.
#   (Link fixo: crie um túnel com nome numa conta gratuita da Cloudflare. Veja o README.)
# - O app fica protegido por senha (RADAR_SENHA). Passe a senha só para a equipe.

$ErrorActionPreference = "Stop"
$pasta = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $pasta
New-Item -ItemType Directory -Force -Path (Join-Path $pasta "dados") | Out-Null

# 1. Python e dependências
$python = (Get-Command python -ErrorAction SilentlyContinue).Source
if (-not $python) { Write-Host "Instale o Python 3.11+ (python.org), marcando 'Add python.exe to PATH'."; exit 1 }
& $python -m pip install -q -r requirements.txt

# 2. Senha do app (guardada em dados\senha.txt; apague o arquivo para trocar)
$arqSenha = Join-Path $pasta "dados\senha.txt"
if (-not (Test-Path $arqSenha)) {
    $nova = Read-Host "Escolha uma senha para o app (a equipe vai digitar no celular)"
    if ([string]::IsNullOrWhiteSpace($nova)) { Write-Host "Senha obrigatória para abrir na internet."; exit 1 }
    Set-Content -Path $arqSenha -Value $nova -NoNewline -Encoding UTF8
}
$env:RADAR_SENHA = (Get-Content $arqSenha -Raw).Trim()

# 3. cloudflared (programa oficial da Cloudflare, baixado do GitHub dela)
$cf = Join-Path $pasta "dados\cloudflared.exe"
if (-not (Test-Path $cf)) {
    Write-Host "Baixando cloudflared..."
    Invoke-WebRequest -UseBasicParsing -OutFile $cf `
        -Uri "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe"
}

# 4. App (só neste computador) + túnel
$app = Start-Process -FilePath $python -ArgumentList "rodar.py", "app", "--host", "127.0.0.1", "--porta", "8000" `
    -WorkingDirectory $pasta -PassThru -WindowStyle Minimized
Start-Sleep -Seconds 3
Write-Host ""
Write-Host "Procure abaixo a linha com https://....trycloudflare.com e abra esse link no celular."
Write-Host "Dica: no celular, 'Adicionar à tela inicial' para virar um ícone de app."
Write-Host "Para encerrar: Ctrl+C nesta janela."
Write-Host ""
try {
    & $cf tunnel --no-autoupdate --url http://127.0.0.1:8000
} finally {
    Stop-Process -Id $app.Id -ErrorAction SilentlyContinue
}
