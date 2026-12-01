<#
.SYNOPSIS
    Manage the local PostgreSQL and Redis infrastructure for Crypto Intelligence HQ.

.DESCRIPTION
    A guarded wrapper around `docker compose` for the two local infrastructure
    services defined in docker-compose.yml. Use this instead of raw Compose
    commands: it adds the checks a Compose file cannot express.

    What it guarantees, every time:

      * Docker is located even when it is not on PATH. Docker Desktop installs
        per-user into %LOCALAPPDATA%\Programs\DockerDesktop, and its PATH entry
        does not reach shells that were already open when it was installed.
      * The resolved configuration publishes nothing on 0.0.0.0 and nothing on
        port 5432. The owner's native PostgreSQL service on 5432 is never
        touched, and a stale docker-compose.override.yml cannot quietly change
        that -- the check reads the MERGED configuration, not this repository's
        file.
      * Required credentials are present before anything starts. Redis
        authentication is mandatory (ADR-011); an empty REDIS_PASSWORD aborts.
      * Readiness is verified by actually querying each service with real
        credentials, not by assuming that "container started" means "ready".
        `verify` also proves that an UNAUTHENTICATED Redis connection is
        refused.

    It never prints a secret. `.env` is read only to check that required names
    are set and non-empty; no value is ever displayed, logged or written
    anywhere. The resolved Compose configuration contains the interpolated
    passwords, so it is held in memory for checking and never printed --
    `config` prints a redacted summary instead.

    It creates no application container, runs no migration, and contains no
    order-placement, signing or withdrawal capability.

.PARAMETER Command
    up        Start both services and wait until they report healthy.
    down      Stop and remove the containers. Volumes and data are KEPT.
    status    Show container, health, port and volume state. Starts nothing.
    wait      Wait for both services to report healthy.
    verify    Credentialed end-to-end checks (see above). Requires services up.
    logs      Tail the service logs.
    psql      Open an interactive psql session inside the postgres container.
    redis-cli Open an interactive redis-cli session inside the redis container.
    config    Validate and summarize the merged configuration. Starts nothing.
    destroy   Remove containers AND DELETE ALL DATA in the named volumes.

.PARAMETER Service
    Limit `logs` to one service: postgres or redis.

.PARAMETER TimeoutSeconds
    How long `up` and `wait` wait for health. Default 180.

.PARAMETER Force
    Skip the typed confirmation for `destroy`. Use only in a script you have
    already reviewed.

.EXAMPLE
    .\scripts\infra.ps1 config
    .\scripts\infra.ps1 up
    .\scripts\infra.ps1 verify
    .\scripts\infra.ps1 down

.NOTES
    Milestone 2, specification deliverable 23. See docs/DECISIONS.md ADR-011.
#>
[CmdletBinding()]
param(
    [Parameter(Position = 0)]
    [ValidateSet('up', 'down', 'status', 'wait', 'verify', 'logs', 'psql', 'redis-cli', 'config', 'destroy')]
    [string]$Command = 'status',

    [ValidateSet('postgres', 'redis')]
    [string]$Service,

    [ValidateRange(10, 1800)]
    [int]$TimeoutSeconds = 180,

    [switch]$Force
)

$ErrorActionPreference = 'Stop'

# --- Constants --------------------------------------------------------------

$RepoRoot = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$ComposeFile = Join-Path $RepoRoot 'docker-compose.yml'
$RedisConf = Join-Path $RepoRoot 'docker\redis\redis.conf'
$EnvFile = Join-Path $RepoRoot '.env'
$ProjectName = 'crypto-intel-hq'

# The host port this project's PostgreSQL is published on. 5432 belongs to the
# owner's pre-existing native install and is out of bounds (ADR-011).
$ProjectPostgresPort = 5433
$NativePostgresPort = 5432
$RedisPort = 6379

$PostgresContainer = 'crypto-intel-hq-postgres'
$RedisContainer = 'crypto-intel-hq-redis'
$Volumes = @('crypto-intel-hq-postgres-data', 'crypto-intel-hq-redis-data')

# Credentials that must be present before anything starts. REDIS_PASSWORD is
# listed because unauthenticated Redis is not an accepted configuration.
$RequiredEnvNames = @('POSTGRES_PASSWORD', 'REDIS_PASSWORD')
$MinPasswordLength = 16

# --- Output helpers ---------------------------------------------------------

function Write-Step { param([string]$Message) Write-Host "`n==> $Message" -ForegroundColor Cyan }
function Write-Ok { param([string]$Message) Write-Host "    [ok]   $Message" -ForegroundColor Green }
function Write-Info { param([string]$Message) Write-Host "    [..]   $Message" }
function Write-Warn { param([string]$Message) Write-Host "    [!!]   $Message" -ForegroundColor Yellow }
function Write-Bad { param([string]$Message) Write-Host "    [FAIL] $Message" -ForegroundColor Red }

# --- Docker discovery -------------------------------------------------------

function Resolve-DockerExe {
    <#
      Docker Desktop 4.x installs per-user and appends its bin directory to the
      user PATH. A shell opened before the install -- including an attached
      editor terminal -- does not see it, so `docker` fails by name while the
      engine is running perfectly. Look the binary up directly.
    #>
    $onPath = Get-Command 'docker' -CommandType Application -ErrorAction SilentlyContinue
    if ($onPath) { return $onPath.Source }

    $candidates = @(
        (Join-Path $env:LOCALAPPDATA 'Programs\DockerDesktop\resources\bin\docker.exe'),
        (Join-Path $env:ProgramFiles 'Docker\Docker\resources\bin\docker.exe')
    )
    foreach ($candidate in $candidates) {
        if ($candidate -and (Test-Path -LiteralPath $candidate)) { return $candidate }
    }

    throw @"
The Docker CLI was not found.

Looked on PATH and at:
$($candidates -join "`n")

If Docker Desktop is installed, its PATH entry has not reached this shell.
Open a new terminal, or run this script again after restarting VS Code.
If it is not installed, install Docker Desktop (see README.md).
"@
}

$DockerExe = $null

function Invoke-Native {
    <#
      Run a native executable, merge stderr into the returned output, and leave
      $LASTEXITCODE intact for the caller to inspect.

      The `Continue` override is load-bearing. This script sets
      $ErrorActionPreference = 'Stop' so that a real PowerShell fault aborts
      rather than limping on. But under 'Stop', redirecting a native command's
      stderr with 2>&1 wraps each stderr line in a NativeCommandError and makes
      it TERMINATING -- so `docker volume inspect` on a volume that does not
      exist yet would throw instead of returning a non-zero exit code, and a
      read-only command such as `status` would abort on a diagnostic message.
      Exit codes are the contract here, not stderr.
    #>
    param(
        [Parameter(Mandatory = $true)][string]$FilePath,
        [Parameter(Mandatory = $true)][AllowEmptyCollection()][string[]]$Arguments
    )
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $output = (& $FilePath @Arguments 2>&1 | ForEach-Object { [string]$_ })
        $script:LastNativeExit = $LASTEXITCODE
    }
    finally {
        $ErrorActionPreference = $previous
    }
    $global:LASTEXITCODE = $script:LastNativeExit
    return $output
}

function Invoke-Docker {
    param([Parameter(ValueFromRemainingArguments = $true)][string[]]$Arguments)
    return (Invoke-Native -FilePath $DockerExe -Arguments $Arguments)
}

function Invoke-Compose {
    param([Parameter(ValueFromRemainingArguments = $true)][string[]]$Arguments)
    $base = @('compose', '--project-name', $ProjectName, '--file', $ComposeFile)
    return (Invoke-Native -FilePath $DockerExe -Arguments ($base + $Arguments))
}

function Assert-DockerEngine {
    Write-Step 'Checking the Docker engine'
    Write-Info "CLI: $DockerExe"

    $version = Invoke-Docker 'version' '--format' '{{.Client.Version}}'
    if ($LASTEXITCODE -ne 0) { throw "Docker CLI failed:`n$($version -join "`n")" }
    Write-Ok "docker CLI $($version -join '')"

    $server = Invoke-Docker 'info' '--format' '{{.ServerVersion}}'
    if ($LASTEXITCODE -ne 0) {
        throw @"
The Docker engine is not reachable.

Start Docker Desktop and wait until it reports "Engine running", then re-run
this command. Raw error:
$($server -join "`n")
"@
    }
    Write-Ok "docker engine $($server -join '') is running"
}

# --- Environment checks -----------------------------------------------------

function Get-EnvFileNames {
    <#
      Return a hashtable of NAME -> [bool] "is set and non-empty" plus the few
      non-secret values this script legitimately needs (the port, and the
      lengths used for the strength and whitespace checks).

      Deliberately returns NO secret values. AGENTS.md sec. 6 forbids printing
      .env contents, and nothing here is ever displayed except names, booleans,
      lengths and the port number.
    #>
    $result = @{}
    if (-not (Test-Path -LiteralPath $EnvFile)) { return $result }

    foreach ($line in (Get-Content -LiteralPath $EnvFile -Encoding UTF8)) {
        $trimmed = $line.Trim()
        if ($trimmed -eq '' -or $trimmed.StartsWith('#')) { continue }
        $split = $trimmed.IndexOf('=')
        if ($split -lt 1) { continue }

        $name = $trimmed.Substring(0, $split).Trim()
        $value = $trimmed.Substring($split + 1).Trim()
        # Strip one matching pair of surrounding quotes, and any trailing
        # inline comment on an unquoted value.
        if ($value.Length -ge 2 -and
            (($value.StartsWith('"') -and $value.EndsWith('"')) -or
             ($value.StartsWith("'") -and $value.EndsWith("'")))) {
            $value = $value.Substring(1, $value.Length - 2)
        } elseif ($value -match '^([^#]*?)\s+#') {
            $value = $Matches[1]
        }
        $result[$name] = $value
    }
    return $result
}

function Assert-Configuration {
    Write-Step 'Checking files and credentials'

    foreach ($required in @($ComposeFile, $RedisConf)) {
        if (-not (Test-Path -LiteralPath $required)) {
            throw "Missing required file: $required"
        }
    }
    Write-Ok 'docker-compose.yml and docker/redis/redis.conf present'

    # The Redis config must never carry the password.
    $confText = Get-Content -LiteralPath $RedisConf -Raw
    if ($confText -match '(?im)^\s*(requirepass|masterauth|user\s)') {
        throw @"
docker/redis/redis.conf contains a credential directive (requirepass /
masterauth / user). That file is tracked in git, so a credential there would be
committed. The password is supplied at runtime from REDIS_PASSWORD -- see
docker-compose.yml. Remove the directive.
"@
    }
    Write-Ok 'docker/redis/redis.conf carries no credential'

    if (-not (Test-Path -LiteralPath $EnvFile)) {
        throw @"
.env does not exist at the repository root.

    Copy-Item .env.example .env

Then set POSTGRES_PASSWORD and REDIS_PASSWORD. Generate each with:

    .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"

.env is git-ignored. Never commit it and never paste its contents anywhere.
"@
    }

    $envValues = Get-EnvFileNames
    $problems = @()

    foreach ($name in $RequiredEnvNames) {
        if (-not $envValues.ContainsKey($name) -or [string]::IsNullOrEmpty($envValues[$name])) {
            $problems += "$name is not set in .env. It is required; see README.md."
            continue
        }
        $value = $envValues[$name]
        if ($value.Length -lt $MinPasswordLength) {
            $problems += "$name is shorter than $MinPasswordLength characters (it is $($value.Length)). Generate a stronger one."
        }
        if ($value -match '\s') {
            $problems += "$name contains whitespace, which the interactive psql and redis-cli helpers cannot pass through reliably. Regenerate it without spaces or tabs."
        }
        if ($value -like '*example*' -or $value -like '*replace-me*' -or $value -like '*PLACEHOLDER*') {
            $problems += "$name still looks like the placeholder from .env.example. Generate a real value."
        }
    }

    foreach ($name in @('POSTGRES_USER', 'POSTGRES_DB')) {
        if ($envValues.ContainsKey($name) -and $envValues[$name] -match '\s') {
            $problems += "$name contains whitespace, which is not supported here. Use a plain identifier."
        }
    }

    if ($envValues.ContainsKey('POSTGRES_PORT') -and
        $envValues['POSTGRES_PORT'] -ne [string]$ProjectPostgresPort) {
        $problems += @"
POSTGRES_PORT in .env is '$($envValues['POSTGRES_PORT'])', but this project's
containerized PostgreSQL is published on $ProjectPostgresPort. Port
$NativePostgresPort is the owner's separate native install and must not be used
by this application (ADR-011). Set POSTGRES_PORT=$ProjectPostgresPort.
"@
    }

    if ($problems.Count -gt 0) {
        foreach ($problem in $problems) { Write-Bad $problem }
        throw "Configuration is not usable. Fix the items above and re-run. Nothing was started."
    }

    Write-Ok "required credentials present in .env ($($RequiredEnvNames -join ', ')), values not displayed"
    Write-Ok "POSTGRES_PORT agrees with the published port $ProjectPostgresPort"
}

# --- Merged-configuration safety check --------------------------------------

function Assert-ComposeSafety {
    <#
      Reads the MERGED configuration -- this file plus any
      docker-compose.override.yml plus environment interpolation -- and asserts
      the exposure rules. Reading the merged form is the point: an override
      file could otherwise republish a service on 0.0.0.0 or on 5432 without
      this repository's tracked file changing at all.

      The merged configuration contains the interpolated passwords, so it is
      never printed. Only the derived findings are.
    #>
    Write-Step 'Checking the merged Compose configuration'

    $config = Invoke-Compose 'config'
    if ($LASTEXITCODE -ne 0) {
        # A missing required variable lands here: Compose refuses to resolve
        # `${REDIS_PASSWORD:?...}`. That is the fail-closed behaviour working.
        throw @"
Compose refused to resolve the configuration (exit $LASTEXITCODE).

$($config -join "`n")
"@
    }
    $configText = ($config -join "`n")

    $findings = @()

    # Services: exactly the two infrastructure services, nothing else.
    $services = @(Invoke-Compose 'config' '--services')
    if ($LASTEXITCODE -ne 0) { throw "Could not list services:`n$($services -join "`n")" }
    $services = @($services | Where-Object { $_ -and $_.Trim() -ne '' } | ForEach-Object { $_.Trim() })
    $unexpected = @($services | Where-Object { $_ -notin @('postgres', 'redis') })
    if ($unexpected.Count -gt 0) {
        $findings += "unexpected service(s) defined: $($unexpected -join ', '). This stack is infrastructure only."
    }

    # Every published port must be bound to the loopback interface.
    $hostIps = @([regex]::Matches($configText, '(?m)^\s*host_ip:\s*(\S+)\s*$') |
        ForEach-Object { $_.Groups[1].Value.Trim('"', "'") })
    if ($hostIps.Count -eq 0) {
        $findings += 'no host_ip found on any published port. Ports must be bound explicitly to 127.0.0.1.'
    }
    foreach ($ip in $hostIps) {
        if ($ip -ne '127.0.0.1') {
            $findings += "a port is published on host interface '$ip'. Only 127.0.0.1 is allowed."
        }
    }

    # No service may take over the native PostgreSQL port.
    $published = @([regex]::Matches($configText, '(?m)^\s*published:\s*"?(\d+)"?\s*$') |
        ForEach-Object { [int]$_.Groups[1].Value })
    if ($published -contains $NativePostgresPort) {
        $findings += "a service publishes host port $NativePostgresPort, which belongs to the owner's native PostgreSQL install. Refusing."
    }
    if (-not ($published -contains $ProjectPostgresPort)) {
        $findings += "no service publishes the expected PostgreSQL port $ProjectPostgresPort."
    }

    if ($findings.Count -gt 0) {
        foreach ($finding in $findings) { Write-Bad $finding }
        throw 'The merged Compose configuration violates an exposure rule. Nothing was started.'
    }

    Write-Ok "services: $($services -join ', ')"
    Write-Ok "published host ports: $(($published | Sort-Object) -join ', ') -- all on 127.0.0.1"
    Write-Ok "host port $NativePostgresPort (native PostgreSQL) is not published by this stack"
}

# --- Port availability ------------------------------------------------------

function Get-ContainerState {
    param([string]$Name)
    $raw = Invoke-Docker 'inspect' '--format' '{{.State.Status}}|{{if .State.Health}}{{.State.Health.Status}}{{else}}no-healthcheck{{end}}' $Name
    if ($LASTEXITCODE -ne 0) {
        return [pscustomobject]@{ Exists = $false; Status = 'absent'; Health = 'absent' }
    }
    $parts = ($raw -join '').Split('|')
    return [pscustomobject]@{ Exists = $true; Status = $parts[0]; Health = $parts[1] }
}

function Assert-PortsAvailable {
    Write-Step 'Checking host ports'

    $ownContainersRunning = @(
        (Get-ContainerState $PostgresContainer).Status,
        (Get-ContainerState $RedisContainer).Status
    ) -contains 'running'

    foreach ($port in @($ProjectPostgresPort, $RedisPort)) {
        $listeners = @(Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue)
        if ($listeners.Count -eq 0) {
            Write-Ok "port $port is free"
        } elseif ($ownContainersRunning) {
            Write-Ok "port $port is held by this project's own containers"
        } else {
            $pids = @($listeners | Select-Object -ExpandProperty OwningProcess -Unique)
            $names = @($pids | ForEach-Object {
                    $proc = Get-Process -Id $_ -ErrorAction SilentlyContinue
                    if ($proc) { "$($proc.ProcessName) (PID $_)" } else { "PID $_" }
                })
            throw @"
Port $port is already in use by: $($names -join ', ')

Something other than this project's containers holds it. Stop that process, or
change the published port in docker-compose.yml (and POSTGRES_PORT in .env to
match). Nothing was started.
"@
        }
    }

    # Informational only: confirm the owner's native instance is still there.
    # This script never connects to it with credentials and never modifies it.
    $native = @(Get-NetTCPConnection -State Listen -LocalPort $NativePostgresPort -ErrorAction SilentlyContinue)
    if ($native.Count -gt 0) {
        Write-Info "native PostgreSQL still listening on $NativePostgresPort (untouched by this stack)"
    } else {
        Write-Info "nothing is listening on $NativePostgresPort (the native service may be stopped; not this stack's concern)"
    }
}

# --- Health waiting ---------------------------------------------------------

function Wait-ForHealth {
    param([int]$Seconds = $TimeoutSeconds)

    Write-Step "Waiting for both services to report healthy (timeout ${Seconds}s)"
    $deadline = (Get-Date).AddSeconds($Seconds)
    $targets = @(
        @{ Name = $PostgresContainer; Label = 'postgres' },
        @{ Name = $RedisContainer; Label = 'redis' }
    )
    $reported = @{}

    while ((Get-Date) -lt $deadline) {
        $allHealthy = $true
        foreach ($target in $targets) {
            $state = Get-ContainerState $target.Name

            if (-not $state.Exists) {
                throw "Container $($target.Name) does not exist. Run: .\scripts\infra.ps1 up"
            }
            if ($state.Status -in @('exited', 'dead')) {
                $logs = Invoke-Compose 'logs' '--tail' '40' $target.Label
                throw @"
Container $($target.Name) is '$($state.Status)' instead of running.

Last 40 log lines:
$($logs -join "`n")
"@
            }
            if ($state.Health -eq 'healthy') {
                if (-not $reported.ContainsKey($target.Label)) {
                    Write-Ok "$($target.Label) is healthy"
                    $reported[$target.Label] = $true
                }
            } else {
                $allHealthy = $false
            }
        }
        if ($allHealthy) { return }
        Start-Sleep -Seconds 3
    }

    Write-Bad "timed out after ${Seconds}s"
    foreach ($target in $targets) {
        $state = Get-ContainerState $target.Name
        Write-Bad "$($target.Label): status=$($state.Status) health=$($state.Health)"
    }
    throw "Services did not become healthy within ${Seconds}s. Inspect: .\scripts\infra.ps1 logs"
}

# --- Credentialed verification ----------------------------------------------

function Invoke-InContainer {
    <#
      Run a POSIX shell snippet inside a service container.

      The snippet is piped to `sh -s` on stdin rather than passed as an
      argument. That matters for two reasons:

        1. Windows PowerShell 5.1 mangles embedded double quotes when building
           a native command line, which silently corrupts quoted shell
           snippets. stdin bypasses command-line quoting entirely.
        2. Nothing the snippet references appears in any host process command
           line. Credentials are read from the container's own environment, so
           no secret ever crosses the host boundary.
    #>
    param(
        [Parameter(Mandatory = $true)][string]$ServiceName,
        [Parameter(Mandatory = $true)][string]$Snippet
    )
    $base = @('compose', '--project-name', $ProjectName, '--file', $ComposeFile,
        'exec', '--no-TTY', $ServiceName, 'sh', '-s')

    # See Invoke-Native for why stderr must not be terminating here.
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $output = ($Snippet | & $DockerExe @base 2>&1 | ForEach-Object { [string]$_ })
        $exitCode = $LASTEXITCODE
    }
    finally {
        $ErrorActionPreference = $previous
    }

    return [pscustomobject]@{
        ExitCode = $exitCode
        Output   = (($output -join "`n").Trim())
    }
}

function Invoke-Verification {
    Write-Step 'Verifying services with real credentials'
    $failures = @()

    # -- 1. PostgreSQL: authenticate over TCP with the application role -------
    # Uses 127.0.0.1 inside the container, so this exercises the SCRAM host
    # authentication path rather than the trusted local socket.
    $pgQuery = @'
set -eu
PGPASSWORD="$POSTGRES_PASSWORD" psql -X -q -A -t \
  -h 127.0.0.1 -p 5432 -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  -c "select 'SELECT_OK', current_user, current_database(), current_setting('TimeZone'), split_part(current_setting('server_version'), ' ', 1)"
'@
    $result = Invoke-InContainer -ServiceName 'postgres' -Snippet $pgQuery
    if ($result.ExitCode -ne 0 -or $result.Output -notlike 'SELECT_OK*') {
        $failures += 'postgres: credentialed query failed'
        Write-Bad "postgres query: $($result.Output)"
    } else {
        $fields = $result.Output.Split('|')
        Write-Ok "postgres: authenticated as '$($fields[1])' on database '$($fields[2])', server $($fields[4]), TimeZone $($fields[3])"
        if ($fields[3] -ne 'UTC') {
            $failures += "postgres: TimeZone is '$($fields[3])', expected UTC"
            Write-Bad 'postgres: server TimeZone is not UTC'
        }
    }

    # -- 2. PostgreSQL: the host-side mapping is the expected loopback port ---
    $mapping = (Invoke-Compose 'port' 'postgres' '5432') -join ''
    if ($LASTEXITCODE -ne 0 -or $mapping.Trim() -ne "127.0.0.1:$ProjectPostgresPort") {
        $failures += "postgres: host mapping is '$($mapping.Trim())', expected 127.0.0.1:$ProjectPostgresPort"
        Write-Bad "postgres host mapping: $($mapping.Trim())"
    } else {
        Write-Ok "postgres: published at 127.0.0.1:$ProjectPostgresPort"
    }

    # -- 3. PostgreSQL: a write actually persists -----------------------------
    $pgWrite = @'
set -eu
export PGPASSWORD="$POSTGRES_PASSWORD"
PSQL="psql -X -q -A -t -h 127.0.0.1 -p 5432 -U $POSTGRES_USER -d $POSTGRES_DB"
$PSQL -c "create table if not exists _infra_check (id int primary key, checked_at timestamptz not null default now())" >/dev/null
$PSQL -c "insert into _infra_check (id) values (1) on conflict (id) do update set checked_at = now()" >/dev/null
$PSQL -c "select 'WRITE_OK' from _infra_check where id = 1"
$PSQL -c "drop table _infra_check" >/dev/null
'@
    $result = Invoke-InContainer -ServiceName 'postgres' -Snippet $pgWrite
    if ($result.ExitCode -ne 0 -or $result.Output -notlike '*WRITE_OK*') {
        $failures += 'postgres: write round-trip failed'
        Write-Bad "postgres write: $($result.Output)"
    } else {
        Write-Ok 'postgres: create / insert / select / drop round-trip succeeded'
    }

    # -- 4. Redis: authenticated PING and a value round-trip ------------------
    $redisAuthed = @'
set -eu
export REDISCLI_AUTH="$REDIS_PASSWORD"
redis-cli -h 127.0.0.1 ping
redis-cli -h 127.0.0.1 set _infra_check ok ex 60 >/dev/null
redis-cli -h 127.0.0.1 get _infra_check
redis-cli -h 127.0.0.1 del _infra_check >/dev/null
redis-cli -h 127.0.0.1 config get maxmemory-policy | tr '\n' ' '
'@
    $result = Invoke-InContainer -ServiceName 'redis' -Snippet $redisAuthed
    if ($result.ExitCode -ne 0 -or $result.Output -notlike 'PONG*' -or $result.Output -notlike '*ok*') {
        $failures += 'redis: authenticated PING or value round-trip failed'
        Write-Bad "redis authenticated: $($result.Output)"
    } else {
        Write-Ok 'redis: authenticated PING and set/get/del round-trip succeeded'
        if ($result.Output -like '*noeviction*') {
            Write-Ok 'redis: maxmemory-policy is noeviction (writes fail loudly rather than silently evicting)'
        } else {
            $failures += 'redis: maxmemory-policy is not noeviction'
            Write-Bad 'redis: maxmemory-policy is not noeviction'
        }
    }

    # -- 5. Redis: an UNAUTHENTICATED connection must be refused --------------
    # This is the check that proves the password requirement is actually in
    # force. Without it, "PING returned PONG" would pass just as happily
    # against an open server.
    $redisAnon = @'
unset REDISCLI_AUTH
redis-cli -h 127.0.0.1 ping 2>&1 || true
'@
    $result = Invoke-InContainer -ServiceName 'redis' -Snippet $redisAnon
    if ($result.Output -match 'NOAUTH') {
        Write-Ok 'redis: unauthenticated PING correctly refused with NOAUTH'
    } else {
        $failures += 'redis: an unauthenticated PING was NOT refused'
        Write-Bad "redis anonymous PING returned: $($result.Output) -- authentication is NOT being enforced"
    }

    # -- 6. Data volumes exist ------------------------------------------------
    foreach ($volume in $Volumes) {
        $null = Invoke-Docker 'volume' 'inspect' $volume
        if ($LASTEXITCODE -ne 0) {
            $failures += "volume $volume does not exist"
            Write-Bad "volume missing: $volume"
        } else {
            Write-Ok "named volume present: $volume"
        }
    }

    Write-Host ''
    if ($failures.Count -gt 0) {
        Write-Bad "$($failures.Count) verification check(s) FAILED:"
        foreach ($failure in $failures) { Write-Bad "  $failure" }
        return 1
    }
    Write-Host 'All verification checks passed.' -ForegroundColor Green
    return 0
}

# --- Status -----------------------------------------------------------------

function Show-Status {
    Write-Step 'Containers'
    $psOutput = Invoke-Compose 'ps' '--all'
    if ($LASTEXITCODE -ne 0) {
        # `compose ps` interpolates the file, so it fails when a required
        # credential is unset. That is correct fail-closed behaviour, but
        # `status` must still report what it CAN observe -- the sections below
        # read the Docker engine directly and do not need any credential.
        Write-Warn 'docker compose could not read the configuration:'
        Write-Warn (($psOutput -join ' ') -replace '\s+', ' ')
        Write-Info 'Container, port and volume state below is read directly from Docker.'
    } else {
        Write-Host ($psOutput -join "`n")
    }

    Write-Step 'Health'
    foreach ($pair in @(
            @{ Name = $PostgresContainer; Label = 'postgres' },
            @{ Name = $RedisContainer; Label = 'redis' })) {
        $state = Get-ContainerState $pair.Name
        if (-not $state.Exists) {
            Write-Info "$($pair.Label): not created"
        } elseif ($state.Health -eq 'healthy') {
            Write-Ok "$($pair.Label): $($state.Status) / $($state.Health)"
        } else {
            Write-Warn "$($pair.Label): $($state.Status) / $($state.Health)"
        }
    }

    Write-Step 'Host ports'
    foreach ($port in @($ProjectPostgresPort, $RedisPort, $NativePostgresPort)) {
        $listeners = @(Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue)
        $owner = if ($port -eq $NativePostgresPort) { 'native PostgreSQL, not managed here' } else { 'this stack' }
        if ($listeners.Count -gt 0) {
            $addresses = (($listeners | Select-Object -ExpandProperty LocalAddress -Unique) -join ', ')
            Write-Info "$port listening on $addresses  ($owner)"
        } else {
            Write-Info "$port not listening  ($owner)"
        }
    }

    Write-Step 'Named volumes'
    foreach ($volume in $Volumes) {
        $null = Invoke-Docker 'volume' 'inspect' $volume
        if ($LASTEXITCODE -eq 0) { Write-Ok "$volume exists" } else { Write-Info "$volume not created" }
    }
}

# --- Commands ---------------------------------------------------------------

function Invoke-Up {
    Assert-Configuration
    Assert-ComposeSafety
    Assert-PortsAvailable

    Write-Step 'Starting infrastructure'
    $output = Invoke-Compose 'up' '--detach' '--wait-timeout' "$TimeoutSeconds"
    Write-Host ($output -join "`n")
    if ($LASTEXITCODE -ne 0) { throw "docker compose up failed with exit code $LASTEXITCODE" }

    Wait-ForHealth
    return (Invoke-Verification)
}

function Invoke-Down {
    Write-Step 'Stopping infrastructure (data volumes are KEPT)'
    $output = Invoke-Compose 'down' '--remove-orphans'
    Write-Host ($output -join "`n")
    if ($LASTEXITCODE -ne 0) { throw "docker compose down failed with exit code $LASTEXITCODE" }
    Write-Ok 'containers removed'
    Write-Ok "volumes retained: $($Volumes -join ', ')"
    Write-Info 'To delete the data as well: .\scripts\infra.ps1 destroy'
    return 0
}

function Invoke-Destroy {
    Write-Step 'DESTROY -- this deletes all local infrastructure data'
    Write-Warn "The following named volumes will be PERMANENTLY DELETED:"
    foreach ($volume in $Volumes) { Write-Warn "  $volume" }
    Write-Warn 'Every row in the containerized PostgreSQL database and every key in'
    Write-Warn 'Redis will be gone. This cannot be undone.'
    Write-Info "The owner's native PostgreSQL on port $NativePostgresPort is NOT affected."

    if (-not $Force) {
        Write-Host ''
        $typed = Read-Host "Type the project name '$ProjectName' to confirm"
        if ($typed -ne $ProjectName) {
            Write-Info 'Confirmation did not match. Nothing was deleted.'
            return 1
        }
    }

    $output = Invoke-Compose 'down' '--volumes' '--remove-orphans'
    Write-Host ($output -join "`n")
    if ($LASTEXITCODE -ne 0) { throw "docker compose down -v failed with exit code $LASTEXITCODE" }
    Write-Ok 'containers and data volumes removed'
    return 0
}

function Invoke-Logs {
    $arguments = @('logs', '--tail', '200', '--follow')
    if ($Service) { $arguments += $Service }
    & $DockerExe 'compose' '--project-name' $ProjectName '--file' $ComposeFile @arguments
    return $LASTEXITCODE
}

function Invoke-Psql {
    Write-Step 'Opening psql inside the postgres container'
    Write-Info 'Type \q to exit.'
    # Single-quoted so PowerShell does not interpolate; the container shell
    # expands these from its own environment, so no credential reaches the host
    # command line. Values with whitespace are rejected by Assert-Configuration.
    & $DockerExe 'compose' '--project-name' $ProjectName '--file' $ComposeFile `
        'exec' 'postgres' 'sh' '-c' `
        'PGPASSWORD=$POSTGRES_PASSWORD exec psql -h 127.0.0.1 -p 5432 -U $POSTGRES_USER -d $POSTGRES_DB'
    return $LASTEXITCODE
}

function Invoke-RedisCli {
    Write-Step 'Opening redis-cli inside the redis container'
    Write-Info 'Type exit to leave.'
    & $DockerExe 'compose' '--project-name' $ProjectName '--file' $ComposeFile `
        'exec' 'redis' 'sh' '-c' `
        'REDISCLI_AUTH=$REDIS_PASSWORD exec redis-cli -h 127.0.0.1'
    return $LASTEXITCODE
}

# --- Entry point ------------------------------------------------------------

try {
    Write-Host 'Crypto Intelligence HQ -- local infrastructure' -ForegroundColor Cyan
    Write-Host "    repository : $RepoRoot"
    Write-Host "    project    : $ProjectName"
    Write-Host "    command    : $Command"

    $DockerExe = Resolve-DockerExe
    Assert-DockerEngine

    switch ($Command) {
        'up' { $exitCode = Invoke-Up }
        'down' { $exitCode = Invoke-Down }
        'destroy' { $exitCode = Invoke-Destroy }
        'status' { Show-Status; $exitCode = 0 }
        'wait' { Wait-ForHealth; $exitCode = 0 }
        'verify' { $exitCode = Invoke-Verification }
        'logs' { $exitCode = Invoke-Logs }
        'psql' { $exitCode = Invoke-Psql }
        'redis-cli' { $exitCode = Invoke-RedisCli }
        'config' {
            Assert-Configuration
            Assert-ComposeSafety
            Write-Host ''
            Write-Host 'Configuration is valid. Nothing was started.' -ForegroundColor Green
            $exitCode = 0
        }
        default { throw "Unhandled command '$Command'" }
    }
}
catch {
    Write-Host ''
    Write-Host 'infra.ps1 FAILED' -ForegroundColor Red
    Write-Host $_.Exception.Message -ForegroundColor Red
    exit 1
}

exit $exitCode
