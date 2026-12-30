# Installs AdventureWorks2019 and AdventureWorksDW2019 on a SQL Server instance by
# restoring Microsoft's sample backups. These are the two databases that
# `python -m tools.extract` reads (see tools/extract/databases.yaml).
#
# Usage (Windows PowerShell or pwsh), from the app folder:
#   scripts\install-adventureworks.ps1                      # localhost, Windows login
#   scripts\install-adventureworks.ps1 -Server "MYPC\SQL2019"
#   scripts\install-adventureworks.ps1 -Server db1 -User sa -Password '...' -BackupDir '\\db1\backups'
#   scripts\install-adventureworks.ps1 -Force               # replace databases that exist
#   scripts\install-adventureworks.ps1 -Suffix _test        # AdventureWorks2019_test, leaves yours alone
#
# Needs sqlcmd on the PATH and a login that may restore databases (dbcreator). The
# backups must be readable by the SQL Server service, so they are downloaded to the
# instance's own backup folder, which only works when the instance is on this
# computer. For a remote instance, pass -BackupDir with a folder both sides can reach.
# The backups are SQL Server 2019 format: the instance must be 2019 or later.
[CmdletBinding()]
param(
    [string]$Server = "localhost",
    [string]$User,
    [string]$Password,
    [string]$BackupDir,
    [string]$BakSource = "https://github.com/Microsoft/sql-server-samples/releases/download/adventureworks",
    [string]$Suffix = "",
    [switch]$Force
)

$ErrorActionPreference = "Stop"
$sources = @("AdventureWorks2019", "AdventureWorksDW2019")   # names of the backups
if ($Suffix -and $Suffix -notmatch '^\w+$') { throw "-Suffix may only hold letters, digits and underscores." }
$databases = $sources | ForEach-Object { "$_$Suffix" }

if (-not (Get-Command sqlcmd -ErrorAction SilentlyContinue)) {
    throw "sqlcmd was not found on the PATH. Install the SQL Server command line tools and run again."
}
if ($User -and -not $Password) { throw "Give -Password with -User." }

# Run one T-SQL batch; return its output lines. Stops on a SQL error.
function Invoke-Sql([string]$Query) {
    $sqlArgs = @("-S", $Server, "-C", "-b", "-h", "-1", "-W", "-s", "|", "-Q", "SET NOCOUNT ON; $Query")
    if ($User) { $sqlArgs += @("-U", $User, "-P", $Password) } else { $sqlArgs += "-E" }
    $out = & sqlcmd @sqlArgs 2>&1
    if ($LASTEXITCODE -ne 0) { throw "sqlcmd failed:`n$($out -join "`n")" }
    return ,@($out | ForEach-Object { "$_".Trim() } | Where-Object { $_ })
}

function Quote([string]$Text) { return $Text.Replace("'", "''") }

# 1. Connect and find the instance's folders
try {
    $version = (Invoke-Sql "SELECT CONVERT(nvarchar(20), SERVERPROPERTY('ProductMajorVersion'));")[0]
} catch {
    throw "Cannot connect to '$Server'. Check the name, that the service is running, and your login.`n$_"
}
if ([int]$version -lt 15) { throw "The instance is SQL Server version $version. The backups need 2019 (15) or later." }

$paths = Invoke-Sql @"
SELECT CONVERT(nvarchar(260), SERVERPROPERTY('InstanceDefaultDataPath'));
SELECT CONVERT(nvarchar(260), SERVERPROPERTY('InstanceDefaultLogPath'));
CREATE TABLE #b (v nvarchar(100), d nvarchar(260));
INSERT #b EXEC master.dbo.xp_instance_regread N'HKEY_LOCAL_MACHINE', N'Software\Microsoft\MSSQLServer\MSSQLServer', N'BackupDirectory';
SELECT d FROM #b;
"@
$dataDir, $logDir, $instanceBackupDir = $paths[0], $paths[1], $paths[2]

if (-not $BackupDir) {
    $hostPart = ($Server -split '[\\,]')[0].Trim()
    $isLocal = @("localhost", ".", "(local)", "127.0.0.1", $env:COMPUTERNAME) -contains $hostPart
    if (-not $isLocal) { throw "'$Server' is not this computer. Pass -BackupDir with a folder the SQL Server service can read." }
    $BackupDir = $instanceBackupDir
}

# The instance's own backup folder is usually writable only by administrators. If it is
# not, use a folder we can write to and let the SQL Server service read it.
function Test-Writable([string]$Dir) {
    try {
        New-Item -ItemType Directory -Force $Dir -ErrorAction Stop | Out-Null
        $probe = Join-Path $Dir ".write-test"
        [IO.File]::WriteAllText($probe, "x"); Remove-Item $probe
        return $true
    } catch { return $false }
}
if (-not (Test-Writable $BackupDir)) {
    if ($PSBoundParameters.ContainsKey("BackupDir")) { throw "Cannot write to -BackupDir '$BackupDir'." }
    $BackupDir = Join-Path $env:ProgramData "AdventureWorks"
    if (-not (Test-Writable $BackupDir)) { throw "Cannot write to '$BackupDir'. Run as administrator or pass -BackupDir." }
    $account = (Invoke-Sql "SELECT service_account FROM sys.dm_server_services WHERE servicename LIKE N'SQL Server (%';")[0]
    & icacls $BackupDir /grant "${account}:(OI)(CI)R" | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "Could not let '$account' read '$BackupDir'. Run as administrator or pass -BackupDir." }
}
Write-Host "Server $Server (SQL Server $version). Data: $dataDir. Backups: $BackupDir"

# 2. Restore each database
foreach ($i in 0..($sources.Count - 1)) {
    $db = $databases[$i]; $source = $sources[$i]
    $exists = (Invoke-Sql "SELECT COUNT(*) FROM sys.databases WHERE name = N'$(Quote $db)';")[0] -eq "1"
    if ($exists -and -not $Force) {
        Write-Host "$db already exists: skipped (use -Force to replace it)."
        continue
    }

    $bak = Join-Path $BackupDir "$source.bak"
    if (-not (Test-Path $bak)) {
        Write-Host "Downloading $source.bak ..."
        $old = $ProgressPreference; $ProgressPreference = "SilentlyContinue"
        try { Invoke-WebRequest -Uri "$BakSource/$source.bak" -OutFile $bak -UseBasicParsing }
        finally { $ProgressPreference = $old }
    }

    # Logical file names come from the backup itself
    $listing = Invoke-Sql "RESTORE FILELISTONLY FROM DISK = N'$(Quote $bak)';"
    $files = $listing | Where-Object { $_ -match "\|" } |
        ForEach-Object { $f = $_ -split "\|"; [pscustomobject]@{ Logical = $f[0]; Type = $f[2] } }
    if (-not $files) { throw "Could not read the file list of $bak." }

    $moves = @(); $n = 0
    foreach ($f in $files) {
        if ($f.Type -eq "L") { $target = Join-Path $logDir "${db}_log.ldf" }
        elseif ($f.Type -eq "S") { $target = Join-Path $dataDir "${db}_$($f.Logical)" }
        else { $ext = if ($n -eq 0) { "mdf" } else { "ndf" }; $target = Join-Path $dataDir "${db}_$n.$ext"; $n++ }
        $moves += "MOVE N'$(Quote $f.Logical)' TO N'$(Quote $target)'"
    }

    Write-Host "Restoring $db ..."
    $name = "[$($db.Replace(']', ']]'))]"
    $prep = if ($exists) { "ALTER DATABASE $name SET SINGLE_USER WITH ROLLBACK IMMEDIATE;" } else { "" }
    $replace = if ($exists) { ", REPLACE" } else { "" }
    Invoke-Sql "$prep RESTORE DATABASE $name FROM DISK = N'$(Quote $bak)' WITH $($moves -join ', ')$replace, STATS = 25;" | Out-Null
    if ($exists) { Invoke-Sql "ALTER DATABASE $name SET MULTI_USER;" | Out-Null }
}

# 3. Check
foreach ($db in $databases) {
    $name = "[$($db.Replace(']', ']]'))]"
    $tables = (Invoke-Sql "SELECT COUNT(*) FROM $name.sys.tables;")[0]
    Write-Host "$db : $tables tables"
}
if ($Suffix) { Write-Host "Done. These are copies under other names; tools.extract reads the standard names." }
else { Write-Host "Done. Extract with: python -m tools.extract $Server --check" }
