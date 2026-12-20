$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
function Invoke-Checked {
    param([string]$Tool, [string[]]$Parameters)
    & $Tool @Parameters
    if ($LASTEXITCODE -ne 0) { throw "$Tool failed" }
}
Get-Command git,gh | Out-Null
gh auth status
if ($LASTEXITCODE -ne 0) { Invoke-Checked gh @('auth','login','--web','--hostname','github.com','--git-protocol','https','--scopes','workflow') }
Invoke-Checked gh @('auth','setup-git')
if (Test-Path .git) { throw 'Existing repository. Check git status and remotes first.' }
$login = gh api user --jq '.login'
if (!$login) { throw 'GitHub account required' }
if ((Read-Host "Publish $login/marketplace-api publicly? Type YES") -ne 'YES') { exit }
Invoke-Checked git @('init','-b','main')
Invoke-Checked git @('add','--','app/*.py','tests/*.py','.env.example','.dockerignore','.gitignore','README.md','Dockerfile','compose.yaml','requirements.txt','setup_env.py','publish.ps1','.github/workflows/test.yml')
Invoke-Checked git @('-c',"user.name=$login",'-c',"user.email=$login@users.noreply.github.com",'commit','-m','Implement marketplace REST API')
Invoke-Checked gh @('repo','create',"$login/marketplace-api",'--public','--source=.','--remote=origin','--push')
Write-Host "https://github.com/$login/marketplace-api"
