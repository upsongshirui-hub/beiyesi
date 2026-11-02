param([string]$SourcePath, [string]$PdfPath)
$ErrorActionPreference = 'Stop'
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding = $OutputEncoding
$wordRenderApp = $null
$wordRenderDoc = $null
try {
  $wordRenderApp = New-Object -ComObject Word.Application
  $wordRenderApp.Visible = $false
  $wordRenderApp.DisplayAlerts = 0
  $wordRenderApp.AutomationSecurity = 3
  $wordRenderDoc = $wordRenderApp.Documents.Open($SourcePath, $false, $true)
  $wordRenderDoc.ExportAsFixedFormat($PdfPath, 17)
  [pscustomobject]@{exported=$true;pdf=$PdfPath;pages=$wordRenderDoc.ComputeStatistics(2);renderer='Microsoft Word';version=$wordRenderApp.Version} | ConvertTo-Json -Compress
} catch {
  [pscustomobject]@{exported=$false;error=$_.Exception.Message;renderer='Microsoft Word'} | ConvertTo-Json -Compress
  exit 2
} finally {
  if ($null -ne $wordRenderDoc) { $wordRenderDoc.Close($false) }
  if ($null -ne $wordRenderApp) { $wordRenderApp.Quit() }
  if ($null -ne $wordRenderDoc) { [void][Runtime.InteropServices.Marshal]::ReleaseComObject($wordRenderDoc) }
  if ($null -ne $wordRenderApp) { [void][Runtime.InteropServices.Marshal]::ReleaseComObject($wordRenderApp) }
}
