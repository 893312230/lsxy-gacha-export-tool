param([long]$Hwnd)
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$root = [System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]$Hwnd)
if (-not $root) { Write-Output "no root"; exit 1 }
$cond = New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::ControlTypeProperty, [System.Windows.Automation.ControlType]::Button)
$buttons = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants, $cond)
Write-Output ("buttons=" + $buttons.Count)
foreach ($b in $buttons) {
  $name = $b.Current.Name
  $auto = $b.Current.AutomationId
  $rect = $b.Current.BoundingRectangle
  Write-Output ("{0} | id={1} | {2},{3},{4},{5}" -f $name, $auto, [int]$rect.X, [int]$rect.Y, [int]$rect.Width, [int]$rect.Height)
}
