# Live recalculation check with Microsoft Excel (if installed). Opens a COPY read-only, recalculates,
# and prints key cells as JSON. Usage: powershell -File scripts/excel_recalc_check.ps1 <path-to-xlsx-copy>
param([string]$Path)
$x = New-Object -ComObject Excel.Application
$x.Visible = $false; $x.DisplayAlerts = $false
try {
  $wb = $x.Workbooks.Open($Path, 0, $true)
  $x.CalculateFull()
  $sku = $wb.Worksheets.Item("SKU Profit"); $ch = $wb.Worksheets.Item("Channel Profit"); $pl = $wb.Worksheets.Item("Pricing Lab")
  $errors = 0
  foreach ($ws in $wb.Worksheets) { $ur = $ws.UsedRange; foreach ($c in $ur.Cells) { if ($c.Text -like "#*") { $errors++ } } }
  $o = [ordered]@{
    sku_total_label = $sku.Range("A26").Value2; sku_total_revenue = $sku.Range("I26").Value2; sku_total_contribution = $sku.Range("P26").Value2
    channel_total_contribution = $ch.Range("N7").Value2
    c0 = $pl.Range("B15").Value2; c1 = $pl.Range("B16").Value2; base = $pl.Range("B17").Value2; units = $pl.Range("B18").Value2
    scenario = $pl.Range("B19").Value2; needed = $pl.Range("B21").Value2; error_cells = $errors
  }
  $o | ConvertTo-Json -Compress
  $wb.Close($false)
} finally { $x.Quit(); [System.Runtime.InteropServices.Marshal]::ReleaseComObject($x) | Out-Null }
