$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$windows = @(Get-Process -Name Claude -ErrorAction SilentlyContinue |
    Where-Object { $_.MainWindowHandle -ne [IntPtr]::Zero -and $_.MainWindowTitle -match '(?:^| — )Claude$' })
if ($windows.Count -ne 1) { return }

Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
$root = [System.Windows.Automation.AutomationElement]::FromHandle($windows[0].MainWindowHandle)
$tree = [System.Windows.Automation.TreeScope]::Descendants
$element = [System.Windows.Automation.AutomationElement]
$type = $element::ControlTypeProperty
$control = [System.Windows.Automation.ControlType]
$anything = [System.Windows.Automation.OrCondition]::new(
    [System.Windows.Automation.PropertyCondition]::new($type, $control::Button),
    [System.Windows.Automation.PropertyCondition]::new($type, $control::Text),
    [System.Windows.Automation.PropertyCondition]::new($type, $control::ProgressBar)
)
$cache = [System.Windows.Automation.CacheRequest]::new()
$cache.Add($element::NameProperty)
$cache.Add($type)
$cache.Add([System.Windows.Automation.RangeValuePattern]::ValueProperty)
$cached = $cache.Activate()
try {
    $found = @{ '5h' = @(); 'week' = @() }
    $meters = @{}
    $resetLabels = @{}
    $windowKey = $null
    $usagePage = $false
    $age = $null
    foreach ($node in $root.FindAll($tree, $anything)) {
        $label = ([string]$node.Cached.Name).Trim()
        switch ($node.Cached.ControlType.ProgrammaticName) {
            'ControlType.Button' {
                if ($usagePage -and $label -eq 'This week') { $windowKey = 'week' }
                if ($label -match '^Usage: (\d{1,3})% of 5-hour limit(?:,|$)') {
                    $found['5h'] += [int]$Matches[1]
                } elseif ($label -match '^Usage: Weekly\s*·\s*all models: (\d{1,3})%(?:,|$)') {
                    $found['week'] += [int]$Matches[1]
                }
            }
            'ControlType.Text' {
                if ($label -eq 'Your usage') { $usagePage = $true }
                if ($usagePage -and $label -eq 'Current session') { $windowKey = '5h' }
                if ($usagePage -and $label -eq 'This week') { $windowKey = 'week' }
                if ($windowKey -and $label -match '^Resets (.+)$') { $resetLabels[$windowKey] = $Matches[1] }
                if ($usagePage -and $label -in @('Last updated: just now', 'Last updated: less than a minute ago')) { $age = 0 }
                if ($usagePage -and $label -match '^Last updated: (\d+) (minute|hour|day)s? ago$') {
                    $unitSeconds = @{ minute = 60; hour = 3600; day = 86400 }
                    $age = [double]$Matches[1] * $unitSeconds[$Matches[2]]
                }
            }
            'ControlType.ProgressBar' {
                if ($usagePage -and $label -in @('Current session', 'This week')) {
                    $value = $node.GetCachedPropertyValue([System.Windows.Automation.RangeValuePattern]::ValueProperty, $true)
                    if ($value -is [double] -and $value -ge 0 -and $value -le 100) {
                        $key = if ($label -eq 'Current session') { '5h' } else { 'week' }
                        $meters[$key] = $value
                    }
                    $windowKey = $null
                }
            }
        }
    }
    $readings = @{}
    foreach ($key in @('5h', 'week')) {
        $unique = @($found[$key] | Sort-Object -Unique)
        if ($null -ne $age -and $meters.ContainsKey($key)) {
            $readings[$key] = @{ pct = $meters[$key]; age = $age; reset = $resetLabels[$key] }
        } elseif ($unique.Count -eq 1 -and $unique[0] -le 100) {
            $readings[$key] = @{ pct = $unique[0]; age = 0 }
        }
    }
    ConvertTo-Json -InputObject $readings -Compress
} finally {
    $cached.Dispose()
}
