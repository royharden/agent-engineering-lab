param(
    [Parameter(Mandatory=$true)][string]$EvidenceDirectory,
    [ValidatePattern('^r03-rv2-eval(-r[0-9]+)?$')][string]$Instance = 'r03-rv2-eval',
    [string]$PortsScript = 'C:\Users\Roy Harden\OneDrive\PJ-OD\skills\skills-bts\agent-ports\scripts\ports.py'
)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path $PSScriptRoot -Parent
$name = "m9-$Instance"
$image = 'm9-r03-rv2-eval:public-dev-v1'
$target = [IO.Path]::GetFullPath($EvidenceDirectory)
if (Test-Path -LiteralPath $target) { throw 'Choose a fresh evidence directory; existing evidence is preserved.' }
python $PortsScript claim --project M9 --instance $Instance --kind test --role RV2 --owner 0038_Codex_gpt-61-sol_RV2 --container $name --services batch --note 'SQLite batch; reserved port never published'
if ($LASTEXITCODE -ne 0) { throw 'Agent ports claim failed.' }
python $PortsScript check "M9/$Instance"
if ($LASTEXITCODE -ne 0) { throw 'Agent ports check failed or is unknown.' }
docker build --label agentports.project=m9 --label agentports.instance=r03-rv2-eval --label agentports.owner=0038 -f "$projectRoot\Dockerfile.m9-eval" -t $image $projectRoot
if ($LASTEXITCODE -ne 0) { throw 'Docker image build failed.' }
New-Item -ItemType Directory -Path $target | Out-Null
# No --rm, no published ports, no network, no credentials or host home mounts.
docker run --name $name --network none --read-only --tmpfs /tmp:rw,size=128m --cap-drop ALL --security-opt no-new-privileges --label agentports.project=m9 --label "agentports.instance=$Instance" --label agentports.owner=0038 --mount "type=bind,source=$target,target=/evidence" $image
$runExit = $LASTEXITCODE
docker inspect $name --format '{{json .State}}' | Set-Content -LiteralPath (Join-Path $target 'container-state.json') -Encoding utf8
docker image inspect $image --format '{{json .Id}}' | Set-Content -LiteralPath (Join-Path $target 'image-id.json') -Encoding utf8
python $PortsScript observe "M9/$Instance"
if ($runExit -ne 0) { throw "Docker eval failed with exit $runExit; container and evidence preserved." }
