# Installing the AdventureWorks sample databases

`scripts/install-adventureworks.ps1` restores the two sample databases that
`python -m tools.extract` reads (listed in `tools/extract/databases.yaml`):

| Database | Backup it is restored from |
|---|---|
| `AdventureWorks2019` | `AdventureWorks2019.bak` (about 200 MB) |
| `AdventureWorksDW2019` | `AdventureWorksDW2019.bak` (about 100 MB) |

The backups are Microsoft's sample files, downloaded from the `sql-server-samples`
release on GitHub. Use it to get a SQL Server ready for the extraction, the demo
or your own tests.

## Prerequisites

| Need | Details |
|---|---|
| A SQL Server instance | **2019 or later** (version 15+). The 2019 backups cannot be restored on an older server. Express, Developer or Standard all work |
| The instance is on this computer | Or, for a remote instance, a backup folder that both you and the SQL Server service can reach (see `-BackupDir`) |
| `sqlcmd` on the `PATH` | Part of the SQL Server command line tools, or the ODBC driver tools. Check with `sqlcmd -?` |
| A login with the `sysadmin` role | Tried only with `sysadmin`. The script reads the instance's backup folder from the registry (`xp_instance_regread`) and, in the fallback, the service account from `sys.dm_server_services`, which need more than `dbcreator`. Windows login by default |
| PowerShell | Windows PowerShell 5.1 or PowerShell 7 |
| Internet access to `github.com` | To download the two backups, once. A backup already in the backup folder is reused |
| Free disk space | About 300 MB for the backups, plus about the same again for the restored databases |
| Script execution allowed | If PowerShell refuses to run it, start it with `powershell -ExecutionPolicy Bypass -File scripts\install-adventureworks.ps1` |

To read the restored databases afterwards with `python -m tools.extract`, you also need
Windows, ODBC Driver 17 for SQL Server and `pip install -r requirements-extract.txt`
(`docs/releasing.md`, "Refresh the demo baseline").

## Run it

From the app folder:

    scripts\install-adventureworks.ps1

| Option | Meaning |
|---|---|
| `-Server` | Instance to restore to. Default `localhost`. A named instance is `MYPC\SQL2019` |
| `-User`, `-Password` | SQL login. Without them, your Windows login is used |
| `-Suffix _test` | Restore as `AdventureWorks2019_test` and `AdventureWorksDW2019_test`, so existing databases stay untouched. Letters, digits and underscores only |
| `-BackupDir` | Folder for the downloaded backups. It must be readable by the SQL Server service. Required when the instance is not on this computer |
| `-BakSource` | Base address of the backups, if Microsoft moves them |
| `-Force` | Replace a database that already exists. Without it, an existing database is skipped |

Examples:

    scripts\install-adventureworks.ps1 -Suffix _test
    scripts\install-adventureworks.ps1 -Server "MYPC\SQL2019"
    scripts\install-adventureworks.ps1 -Server db1 -User sa -Password '...' -BackupDir '\\db1\backups'

It prints each step and, at the end, the number of tables in each database (71 and 31).
Run it again safely: databases that exist are skipped.

## What it does

1. Connects with `sqlcmd` and checks the instance is SQL Server 2019 or later.
2. Finds the instance's data, log and backup folders.
3. Picks a backup folder. Normally the instance's own, but that is usually writable only
   by administrators. If you cannot write to it, the script uses
   `C:\ProgramData\AdventureWorks` and gives the SQL Server service account read access
   to it with `icacls`. If you passed `-BackupDir` and cannot write there, it stops.
4. Downloads each backup (if it is not there yet), reads the logical file names from it
   and restores it with `MOVE` into the instance's data and log folders. The files are
   named after the database, so a `-Suffix` copy never collides with the original.

It never drops or changes a database that was not asked for: only `-Force` replaces
one, and only the databases it would restore.

## If it goes wrong

| You see | Cause and fix |
|---|---|
| `sqlcmd was not found` | Install the SQL Server command line tools, open a new terminal |
| `Cannot connect to '<server>'` | Wrong name, service stopped, or no permission. Test with `sqlcmd -S <server> -E -C -Q "SELECT 1"` |
| `The instance is SQL Server version N` | The instance is older than 2019. Use a newer instance |
| `Cannot write to '...'` | Run PowerShell as administrator, or pass a `-BackupDir` you can write to |
| `is not this computer` | The instance is remote. Pass `-BackupDir` with a folder the server can read |
| `Could not let '<account>' read ...` | `icacls` failed. Run as administrator, or pass a folder the service can already read |
| `Operating system error 5 (Access is denied)` during the restore | The SQL Server service cannot read the backup folder. Pass `-BackupDir` with a folder it can read |
| Download fails | No access to `github.com`, or the address changed. Download both `.bak` files into the backup folder by hand and run again |

To remove copies you made with `-Suffix`:

    sqlcmd -S localhost -E -C -Q "DROP DATABASE AdventureWorks2019_test; DROP DATABASE AdventureWorksDW2019_test;"
