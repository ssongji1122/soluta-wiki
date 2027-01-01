param([Parameter(Position=0)][ValidateSet('check','prepare','documents','semantic','update','start')][string]$Mode='start')
$ErrorActionPreference='Stop'
function Find-Python {
    foreach ($name in @('py','python','python3')) {
        $exe = Get-Command $name -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        if (!$exe -or $exe.Source -match 'WindowsApps\\python3?\.exe$') { continue }
        $opts = @()
        if ($name -eq 'py') { $opts = @('-3') }
        & $exe.Source @opts -I -c 'import sys;sys.exit(sys.version_info < (3,11))'
        if ($LASTEXITCODE -eq 0) { return @{Exe=$exe.Source; Options=$opts} }
    }
}
$runtime=Find-Python
if (!$runtime) {
    if ($Mode -eq 'check') { throw 'Python 3.11 이상이 필요합니다.' }
    if (!(Get-Command winget -ErrorAction SilentlyContinue)) { throw 'Microsoft 앱 설치 관리자를 먼저 설치하세요.' }
    if ((Read-Host '이 PC에 winget install --id Python.Python.3.13 -e --source winget 을 실행할까요? [y/N]') -ne 'y') { exit 1 }
    winget install --id Python.Python.3.13 -e --source winget
    if ($LASTEXITCODE -ne 0) { exit 1 }
    $env:Path=[Environment]::GetEnvironmentVariable('Path','Machine')+';'+[Environment]::GetEnvironmentVariable('Path','User')+';'+$env:Path
    $runtime=Find-Python
    if (!$runtime) { throw '새 터미널에서 다시 시작하세요.' }
}
$arguments=@($runtime.Options)+@('-I',(Join-Path $PSScriptRoot 'bootstrap.py'))
if ($Mode -ne 'start') { $arguments += '--'+$Mode }
& $runtime.Exe @arguments
exit $LASTEXITCODE
