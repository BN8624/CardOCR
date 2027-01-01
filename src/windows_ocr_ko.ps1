param([string]$InputDir,[string]$OutputFile)
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null=[Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime]
$null=[Windows.Storage.Streams.IRandomAccessStream,Windows.Storage.Streams,ContentType=WindowsRuntime]
$null=[Windows.Graphics.Imaging.BitmapDecoder,Windows.Foundation,ContentType=WindowsRuntime]
$null=[Windows.Graphics.Imaging.SoftwareBitmap,Windows.Foundation,ContentType=WindowsRuntime]
$null=[Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]
$null=[Windows.Media.Ocr.OcrResult,Windows.Foundation,ContentType=WindowsRuntime]
$null=[Windows.Globalization.Language,Windows.Foundation,ContentType=WindowsRuntime]
$asTaskGeneric=([System.WindowsRuntimeSystemExtensions].GetMethods()|Where-Object {$_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.IsGenericMethod -and $_.GetGenericArguments().Count -eq 1}|Select-Object -First 1)
function Await($AsyncTask,$ResultType) {
 $task=$asTaskGeneric.MakeGenericMethod($ResultType).Invoke($null,@($AsyncTask))
 $task.Wait(-1)|Out-Null
 return $task.Result
}
$engine=[Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage([Windows.Globalization.Language]::new('ko'))
if($null -eq $engine){exit 2}
$rows=@()
foreach($p in (Get-ChildItem -LiteralPath $InputDir -Filter '*.png' -File)){
 try{
 $file=Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($p.FullName)) ([Windows.Storage.StorageFile])
 $stream=Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
 $decoder=Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
 $bitmap=Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
 $result=Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
 $words=@()
 foreach($line in $result.Lines){foreach($word in $line.Words){$b=$word.BoundingRect;$words+= [pscustomobject]@{text=$word.Text;x=$b.X;y=$b.Y;w=$b.Width;h=$b.Height}}}
 $rows+= [pscustomobject]@{file=$p.Name;words=$words;ok=$true}
 $bitmap.Dispose();$stream.Dispose()
 }catch{$rows+= [pscustomobject]@{file=$p.Name;words=@();ok=$false}}
}
ConvertTo-Json -InputObject @($rows) -Depth 5 -Compress | Set-Content -LiteralPath $OutputFile -Encoding UTF8
