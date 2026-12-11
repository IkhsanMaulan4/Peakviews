# Open a test workbook read-only in Microsoft Excel, export each chart as PNG, close it again.
# Only quits Excel if this script is the one that started it.
param([Parameter(Mandatory)][string]$Workbook, [Parameter(Mandatory)][string]$Out)
$ErrorActionPreference = 'Stop'
$alreadyRunning = @(Get-Process -Name EXCEL -ErrorAction SilentlyContinue).Count -gt 0
if ($alreadyRunning) { throw 'Excel is already open. Close it first so the user''s work is not touched.' }
$excel = New-Object -ComObject Excel.Application
$book = $null
try {
    $excel.Visible = $true
    $excel.DisplayAlerts = $false
    $book = $excel.Workbooks.Open($Workbook, 0, $true)
    "Excel $($excel.Version) opened: $(($book.Worksheets | ForEach-Object Name) -join ', ')"
    $n = 0
    foreach ($sheet in $book.Worksheets) {
        $sheet.Activate()
        foreach ($chart in $sheet.ChartObjects()) {
            $n++
            $chart.Activate()
            if (-not $chart.Chart.Export((Join-Path $Out "chart-$n-$($sheet.Name).png"), 'PNG')) {
                throw "export failed for chart $n"
            }
        }
    }
    "charts exported: $n"
}
finally {
    if ($book) { $book.Close($false) }
    $excel.Quit()
    [void][Runtime.InteropServices.Marshal]::ReleaseComObject($excel)
}
