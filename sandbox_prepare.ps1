# Host-side preparation only. Never launches Sandbox or executes the installer.
[CmdletBinding()]
param(
  [Parameter(Mandatory=$true)][string]$PythonInstaller,
  [Parameter(Mandatory=$true)][ValidatePattern('^[0-9a-fA-F]{64}$')][string]$InstallerSha256,
  [Parameter(Mandatory=$true)][string]$Stage,
  [string]$HostPython = 'py'
)
$ErrorActionPreference='Stop'
$root=(Resolve-Path -LiteralPath $PSScriptRoot).Path
$installer=(Resolve-Path -LiteralPath $PythonInstaller).Path
if ((Get-FileHash -LiteralPath $installer -Algorithm SHA256).Hash -ne $InstallerSha256) { throw 'Python installer SHA256 mismatch.' }
$sig=Get-AuthenticodeSignature -LiteralPath $installer
if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notmatch 'Python Software Foundation') { throw 'Valid Python Software Foundation signature required.' }
$stagePath=[IO.Path]::GetFullPath($Stage)
if (Test-Path -LiteralPath $stagePath) { throw 'Choose a new, non-existing staging directory.' }
if ($stagePath.StartsWith($root+[IO.Path]::DirectorySeparatorChar,[StringComparison]::OrdinalIgnoreCase)) { throw 'Stage must be outside application folder.' }
if ($HostPython -eq 'py') {
  & py -3.12 -c "import sys,struct; assert sys.version_info[:2]==(3,12) and struct.calcsize('P')==8"
} else {
  & $HostPython -c "import sys,struct; assert sys.version_info[:2]==(3,12) and struct.calcsize('P')==8"
}
if ($LASTEXITCODE -ne 0) { throw 'Host Python 3.12 x64 required to download matching wheels.' }
New-Item -ItemType Directory -Path $stagePath | Out-Null
$payload=Join-Path $stagePath 'payload'
New-Item -ItemType Directory -Path $payload | Out-Null
# Release manifest is mandatory. Copy only verified, explicitly listed package files.
foreach($line in Get-Content -LiteralPath (Join-Path $root 'SHA256SUMS.txt')) {
  if ($line -notmatch '^([0-9a-fA-F]{64})  ([A-Za-z0-9_./-]+)$') { throw 'Invalid release manifest.' }
  $hash=$Matches[1]; $rel=$Matches[2]
  if ($rel.Contains('..') -or $rel.StartsWith('/') -or $rel -match '(^|/)(private|__pycache__|\.venv|target|wheels)(/|$)' -or
      $rel -match '\.(xlsx|xls|json|png|jpg|log|pyc)$' -or
      ($rel -match '\.pdf$' -and $rel -notin @('src/synthetic/synthetic_ok.pdf','src/synthetic/synthetic_bad_total.pdf','src/synthetic/synthetic_fee_policy.pdf'))) { throw "Disallowed manifest entry: $rel" }
  $src=Join-Path $root $rel
  if ((Get-FileHash -LiteralPath $src -Algorithm SHA256).Hash -ne $hash) { throw "Hash mismatch: $rel" }
  $dst=Join-Path $payload $rel
  New-Item -ItemType Directory -Force -Path (Split-Path $dst) | Out-Null
  Copy-Item -LiteralPath $src -Destination $dst
}
Copy-Item -LiteralPath (Join-Path $root 'SHA256SUMS.txt') -Destination $payload
Copy-Item -LiteralPath $installer -Destination (Join-Path $payload 'python_installer.exe')
Set-Content -LiteralPath (Join-Path $payload 'python_installer.sha256') -Value $InstallerSha256.ToLowerInvariant() -Encoding ascii
$wheels=Join-Path $payload 'wheels'
New-Item -ItemType Directory -Path $wheels | Out-Null
$lock=Join-Path $payload 'src\requirements-win312.lock'
if ($HostPython -eq 'py') {
  & py -3.12 -m pip --isolated download --index-url https://pypi.org/simple --only-binary=:all: --require-hashes -r $lock -d $wheels
} else {
  & $HostPython -m pip --isolated download --index-url https://pypi.org/simple --only-binary=:all: --require-hashes -r $lock -d $wheels
}
if ($LASTEXITCODE -ne 0) { throw 'Wheel download failed. Do not launch this incomplete stage.' }
$output=Join-Path $stagePath 'output'
New-Item -ItemType Directory -Path $output | Out-Null
# XML API escapes host paths. Only payload is read-only; output is the sole writable mapping.
$doc=New-Object System.Xml.XmlDocument
$config=$doc.CreateElement('Configuration'); $doc.AppendChild($config)|Out-Null
function Add-Text($parent,$name,$value) {
  $el=$doc.CreateElement($name);$el.InnerText=$value;$parent.AppendChild($el)|Out-Null
}
Add-Text $config 'Networking' 'Disable'
Add-Text $config 'ClipboardRedirection' 'Disable'
Add-Text $config 'AudioInput' 'Disable'
Add-Text $config 'VideoInput' 'Disable'
Add-Text $config 'VGpu' 'Disable'
$maps=$doc.CreateElement('MappedFolders');$config.AppendChild($maps)|Out-Null
foreach($m in @(@($payload,'C:\CardOCRInput','true'),@($output,'C:\CardOCROutput','false'))) {
  $folder=$doc.CreateElement('MappedFolder');$maps.AppendChild($folder)|Out-Null
  Add-Text $folder 'HostFolder' $m[0];Add-Text $folder 'SandboxFolder' $m[1];Add-Text $folder 'ReadOnly' $m[2]
}
$log=$doc.CreateElement('LogonCommand');$config.AppendChild($log)|Out-Null
Add-Text $log 'Command' 'cmd.exe /c C:\CardOCRInput\sandbox_bootstrap.cmd'
$doc.Save((Join-Path $stagePath 'CardOCR_Offline.wsb'))
Write-Host 'Prepared only. Review stage and .wsb; launch manually only if Windows Sandbox is already available and approved.'
