$ErrorActionPreference = 'Stop'
$root = Join-Path $PWD '.secrets'
$names = @('olu','olu_web','olu_worker')
function Protect-Directory($path) {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent().User
    $acl = New-Object Security.AccessControl.DirectorySecurity
    $acl.SetAccessRuleProtection($true, $false)
    foreach ($sid in @($id, [Security.Principal.SecurityIdentifier]::new('S-1-5-18'))) {
        $acl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new($sid,'FullControl','ContainerInherit,ObjectInherit','None','Allow'))
    }
    Set-Acl -Path $path -AclObject $acl
}
if (!(Test-Path $root)) {
    $old = $null
    if ($env:OLU_BACKUP_CONFIRMED -eq '1') {
        $old = @(Get-Content .env | Where-Object { $_ -match '^POSTGRES_PASSWORD=[a-f0-9]{64}$' })
        if ($old.Count -ne 1) { throw 'Restore the matching RC2 .env first' }
        $old = $old[0].Split('=')[1]
    }
    $tmp = Join-Path $PWD ('.secrets.' + [IO.Path]::GetRandomFileName())
    New-Item -ItemType Directory -Path $tmp | Out-Null
    Protect-Directory $tmp
    $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
    foreach ($name in $names) {
        $buf = New-Object byte[] 32
        $rng.GetBytes($buf)
        $key = [BitConverter]::ToString($buf).Replace('-','').ToLowerInvariant()
        if ($name -eq 'olu' -and $old) { $key = $old }
        [IO.File]::WriteAllText((Join-Path $tmp $name),$key,[Text.Encoding]::ASCII)
    }
    $rng.Dispose()
    [IO.Directory]::Move($tmp,$root)
}
Protect-Directory $root
foreach ($name in $names) {
    if ([IO.File]::ReadAllText((Join-Path $root $name)).Trim() -cnotmatch '^[a-f0-9]{64}$') {
        throw 'Restore the matching RC3 secrets'
    }
}
