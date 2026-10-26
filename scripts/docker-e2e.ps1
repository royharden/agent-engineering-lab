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
$sourceCommit = git -C $projectRoot rev-parse HEAD
if ($LASTEXITCODE -ne 0) { throw 'Cannot pin product commit.' }
$sourceTree = git -C $projectRoot rev-parse 'HEAD^{tree}'
git -C $projectRoot diff --exit-code HEAD -- src scorer fixtures evals tests_evals Dockerfile.m9-eval
if ($LASTEXITCODE -ne 0) { throw 'Commit changed Docker inputs before execution.' }
$contextRoot = Join-Path $projectRoot ('.agent-work\docker-context-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $contextRoot | Out-Null
$archive = Join-Path $contextRoot 'source.zip'
git -C $projectRoot archive --format=zip "--output=$archive" $sourceCommit -- src scorer fixtures/dev/public.json fixtures/sample/public.json fixtures/sample/private.json fixtures/trajectories/sample-responses.json evals tests_evals Dockerfile.m9-eval
if ($LASTEXITCODE -ne 0) { throw 'Cannot stage exact committed Docker inputs.' }
$buildContext = Join-Path $contextRoot 'build'
Expand-Archive -LiteralPath $archive -DestinationPath $buildContext
python $PortsScript claim --project M9 --instance $Instance --kind test --role RV2 --owner 0038_Codex_gpt-61-sol_RV2 --container $name --services batch --note 'SQLite batch; reserved port never published'
if ($LASTEXITCODE -ne 0) { throw 'Agent ports claim failed.' }
python $PortsScript check "M9/$Instance"
if ($LASTEXITCODE -ne 0) { throw 'Agent ports check failed or is unknown.' }
docker build --label agentports.project=m9 --label "agentports.instance=$Instance" --label agentports.owner=0038 -f "$buildContext\Dockerfile.m9-eval" -t $image $buildContext
if ($LASTEXITCODE -ne 0) { throw 'Docker image build failed.' }
New-Item -ItemType Directory -Path $target | Out-Null
$sourceCommit | Set-Content -LiteralPath (Join-Path $target 'source-commit.txt') -Encoding utf8
$sourceTree | Set-Content -LiteralPath (Join-Path $target 'source-tree.txt') -Encoding utf8
# No --rm, no published ports, no network, no credentials or host home mounts.
docker run --name $name --network none --read-only --tmpfs /tmp:rw,size=128m --cap-drop ALL --security-opt no-new-privileges --label agentports.project=m9 --label "agentports.instance=$Instance" --label agentports.owner=0038 --mount "type=bind,source=$target,target=/evidence" $image
$runExit = $LASTEXITCODE
docker inspect $name --format '{{json .State}}' | Set-Content -LiteralPath (Join-Path $target 'container-state.json') -Encoding utf8
docker image inspect $image --format '{{json .Id}}' | Set-Content -LiteralPath (Join-Path $target 'image-id.json') -Encoding utf8
python $PortsScript observe "M9/$Instance"
if ($runExit -ne 0) { throw "Docker eval failed with exit $runExit; container and evidence preserved." }
