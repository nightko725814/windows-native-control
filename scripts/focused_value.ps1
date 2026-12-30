param([Parameter(Mandatory)][long]$WindowHandle,
      [Parameter(Mandatory)][int]$ProcessId,
      [Parameter(Mandatory)][string]$NamePart,
      [Parameter(Mandatory)][string]$AutomationId)
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
$w=[System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]$WindowHandle)
if ($null -eq $w -or $w.Current.ProcessId -ne $ProcessId -or !$w.Current.Name.Contains($NamePart)) {throw 'Target identity changed'}
$condition=[System.Windows.Automation.PropertyCondition]::new([System.Windows.Automation.AutomationElement]::AutomationIdProperty,$AutomationId)
$hits=$w.FindAll([System.Windows.Automation.TreeScope]::Descendants,$condition)
if($hits.Count -ne 1){throw 'Field absent or ambiguous'}
$e=$hits.Item(0)
$v=$e.Current
if($v.IsPassword -or $v.IsOffscreen -or !$v.IsEnabled -or !$v.HasKeyboardFocus -or $v.ControlType.ProgrammaticName -ne 'ControlType.Edit') {throw ('Unsafe Edit state: password={0} offscreen={1} enabled={2} focus={3} kind={4}' -f $v.IsPassword,$v.IsOffscreen,$v.IsEnabled,$v.HasKeyboardFocus,$v.ControlType.ProgrammaticName)}
$p=$e.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern)
if($p.Current.IsReadOnly){throw 'Field is read-only'}
ConvertTo-Json -InputObject @{value=$p.Current.Value} -Compress
