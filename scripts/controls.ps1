param(
  [Parameter(Mandatory)][long]$WindowHandle,
  [Parameter(Mandatory)][int]$ProcessId,
  [Parameter(Mandatory)][string]$NamePart,
  [ValidateRange(1,300)][int]$Limit=75
)
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
$w=[System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]$WindowHandle)
if ($null -eq $w -or $w.Current.ProcessId -ne $ProcessId -or !$w.Current.Name.Contains($NamePart)) {throw 'Window does not match'}
$walk=[System.Windows.Automation.TreeWalker]::ControlViewWalker
$q=[Collections.Generic.Queue[object]]::new()
$q.Enqueue($w)
$remaining=$Limit
$found=@(while ($q.Count -and $remaining -gt 0) {
  $node=$q.Dequeue()
  $remaining--
  $v=$node.Current
  if ($v.IsPassword) {continue}
  $type=$v.ControlType.ProgrammaticName.Split('.')[-1]
  if ($type -notin @('Edit','Document','Text','ListItem','DataItem')) {$label=$v.Name} else {$label=''}
  $r=$v.BoundingRectangle
  if (!$v.IsOffscreen -and !$r.IsEmpty) {
    [pscustomobject]@{kind=$type;class=$v.ClassName;handle=$v.NativeWindowHandle;name=$label;id=$v.AutomationId;enabled=$v.IsEnabled;focused=$v.HasKeyboardFocus;screen=@($r.X,$r.Y,$r.Width,$r.Height)}
  }
  if ($type -in @('Edit','Document')) {continue}
  $child=$walk.GetFirstChild($node)
  while ($null -ne $child -and $q.Count -lt $remaining) {
    $q.Enqueue($child)
    $child=$walk.GetNextSibling($child)
  }
})
ConvertTo-Json -InputObject $found -Depth 4 -Compress
