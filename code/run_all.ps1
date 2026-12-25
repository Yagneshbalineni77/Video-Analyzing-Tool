# Full test: features for every video in data\videos, then the hide-one-video tests. Results: results\results.txt
# Safe to restart: finished videos are skipped.
$P = Split-Path $PSScriptRoot -Parent; $c = "$P\code"; $f = "$P\features"; $m = "$P\models"; $py = "$P\.venv\Scripts\python.exe"
$sheets = "$P\data\sheets"; $log = "$P\results\run.log"
function Write-Log($t) { "$(Get-Date -Format 'dd-MMM HH:mm:ss')  $t" | Out-File $log -Append -Encoding utf8; Write-Host $t }
# keep Windows from idle-sleeping only while this runs (no settings changed; closing the lid still sleeps)
Add-Type -Namespace W -Name P -MemberDefinition '[DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint f);'
[void][W.P]::SetThreadExecutionState([uint32]2147483649)
New-Item -ItemType Directory -Force $f | Out-Null
$list = "$f\list.txt"; [IO.File]::WriteAllLines($list, [string[]](Get-ChildItem "$P\data\videos" -Recurse -Filter *.mp4 | Sort-Object Length).FullName)
Write-Log "1/4 sound";         & $py -I "$c\aud2.py" $f @(Get-Content $list -Encoding utf8)
Write-Log "2/4 pictures";      & $py -I "$c\vis2.py" $f $m $list
Write-Log "3/4 video model";   & $py -I "$c\vjx.py" $f $m $list
Write-Log "4/4 tests"
# ev.py / tcn.py read sheets from two folders; the second may be the same folder
& $py -I "$c\ev.py"  $f $sheets $sheets "sig+zoom+dino+mot+aud"                 | Out-File "$P\results\simple_model.txt" -Encoding utf8
& $py -I "$c\tcn.py" $f $sheets $sheets "sig+zoom+dino+mot+aud" 40
& $py -I "$c\tcn.py" $f $sheets $sheets "sig+zoom+dino+mot+aud+vj" 40
Write-Log "ALL DONE"
