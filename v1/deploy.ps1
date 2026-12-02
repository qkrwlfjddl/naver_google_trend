<#
.SYNOPSIS
  검색 트렌드 사이트를 내 GCP 프로젝트의 Cloud Run 에 빌드 · 배포한다.
.DESCRIPTION
  키(NAVER_CLIENT_ID · NAVER_CLIENT_SECRET · SERPAPI_KEY)는 .streamlit/secrets.toml 에서 읽어
  서비스 환경변수로 넣는다 (올리는 소스와 이미지에는 안 들어간다 · 화면 출력에서는 **** 로 가린다).
  -Public 을 안 주면 공개하지 않는다 (SerpApi 는 조회마다 요금이 들어서 기본은 비공개).
.EXAMPLE
  .\deploy.ps1 -Project my-project -WhatIf     # 실행될 명령만 보기
  .\deploy.ps1 -Project my-project             # 빌드 + 배포 (비공개)
  .\deploy.ps1 -Project my-project -Public     # 누구나 열 수 있게 배포
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Project,   # GCP 프로젝트 ID
    [string]$Region = 'asia-northeast3',              # 서울
    [string]$Service = 'search-trends',               # Cloud Run 서비스 이름
    [string]$ServiceAccount = '',                     # 비우면 프로젝트 기본 서비스 계정
    [switch]$WhatIf,
    [switch]$Public
)
$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch {}

$KEYS = @('NAVER_CLIENT_ID', 'NAVER_CLIENT_SECRET', 'SERPAPI_KEY')

function Read-Secrets([string]$Path) {
    # secrets.toml 의 맨 위 KEY = "값" 줄만 읽는다 ([section] 아래 줄은 무시)
    $out = @{}
    if (-not (Test-Path $Path)) { return $out }
    $section = ''
    foreach ($line in Get-Content $Path -Encoding utf8) {
        if ($line -match '^\s*\[(.+)\]\s*$') { $section = $Matches[1]; continue }
        if ($section -eq '' -and $line -match '^\s*([A-Z_]+)\s*=\s*"([^"]*)"') { $out[$Matches[1]] = $Matches[2] }
    }
    return $out
}

function Invoke-Step([string]$Label, [string[]]$Cmd, [string[]]$Mask = @()) {
    Write-Host "`n▶ $Label" -ForegroundColor Cyan
    $shown = $Cmd -join ' '
    foreach ($m in $Mask) { if ($m) { $shown = $shown.Replace($m, '****') } }
    Write-Host "  $shown" -ForegroundColor DarkGray
    if ($WhatIf) { Write-Host '  (WhatIf: 실행 생략)' -ForegroundColor Yellow; return }
    & $Cmd[0] @($Cmd[1..($Cmd.Length - 1)])
    if ($LASTEXITCODE -ne 0) { throw "실패($LASTEXITCODE): $Label" }
}

Push-Location $PSScriptRoot
try {
    $sec = Read-Secrets (Join-Path $PSScriptRoot '.streamlit\secrets.toml')
    $missing = $KEYS | Where-Object { -not $sec[$_] }
    if ($missing) { Write-Host "⚠ secrets.toml 에 없음: $($missing -join ', ') (없는 키는 넣지 않는다)" -ForegroundColor Yellow }
    $have = $KEYS | Where-Object { $sec[$_] }
    $envs = ($have | ForEach-Object { "$_=$($sec[$_])" }) -join '@'

    # --source . : Cloud Build 가 Dockerfile 로 이미지를 만들어 바로 배포한다 (.gcloudignore 에 적힌 파일은 안 올린다)
    $deploy = @('gcloud', 'run', 'deploy', $Service, '--source', '.', '--region', $Region, '--project', $Project,
                '--memory', '1Gi', '--cpu', '1', '--max-instances', '3')
    if ($ServiceAccount) { $deploy += @('--service-account', $ServiceAccount) }
    if ($envs) { $deploy += "--update-env-vars=^@^$envs" }
    $deploy += $(if ($Public) { '--allow-unauthenticated' } else { '--no-allow-unauthenticated' })
    Invoke-Step '빌드 + Cloud Run 배포' $deploy ($have | ForEach-Object { $sec[$_] })
} finally { Pop-Location }
