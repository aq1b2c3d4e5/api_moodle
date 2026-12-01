# OCR local de Windows (Windows.Media.Ocr): devuelve en JSON las líneas de texto de una imagen
# con su altura y posición. Uso: powershell -File ocr_windows.ps1 -Ruta imagen.png
param([Parameter(Mandatory = $true)][string]$Ruta, [string]$Idioma = "es")
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Globalization.Language, Windows.Foundation, ContentType = WindowsRuntime]
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
        $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
        $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Esperar($op, [Type]$tipo) {
    $t = $asTask.MakeGenericMethod($tipo).Invoke($null, @($op)); $t.Wait(-1) | Out-Null; $t.Result
}
$archivo = Esperar ([Windows.Storage.StorageFile]::GetFileFromPathAsync((Resolve-Path $Ruta).Path)) ([Windows.Storage.StorageFile])
$flujo = Esperar ($archivo.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$dec = Esperar ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($flujo)) ([Windows.Graphics.Imaging.BitmapDecoder])
# El OCR de Windows acepta como máximo OcrEngine.MaxImageDimension: se reduce si hace falta
$max = [Windows.Media.Ocr.OcrEngine]::MaxImageDimension
$escala = [Math]::Min(1.0, $max / [Math]::Max($dec.PixelWidth, $dec.PixelHeight))
$tr = New-Object Windows.Graphics.Imaging.BitmapTransform
$tr.ScaledWidth = [uint32]([Math]::Floor($dec.PixelWidth * $escala))
$tr.ScaledHeight = [uint32]([Math]::Floor($dec.PixelHeight * $escala))
$bmp = Esperar ($dec.GetSoftwareBitmapAsync([Windows.Graphics.Imaging.BitmapPixelFormat]::Bgra8,
        [Windows.Graphics.Imaging.BitmapAlphaMode]::Premultiplied, $tr,
        [Windows.Graphics.Imaging.ExifOrientationMode]::RespectExifOrientation,
        [Windows.Graphics.Imaging.ColorManagementMode]::DoNotColorManage)) ([Windows.Graphics.Imaging.SoftwareBitmap])
$motor = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage((New-Object Windows.Globalization.Language $Idioma))
if ($null -eq $motor) { $motor = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages() }
if ($null -eq $motor) { throw "No hay idioma de OCR instalado en Windows" }
$res = Esperar ($motor.RecognizeAsync($bmp)) ([Windows.Media.Ocr.OcrResult])
$lineas = foreach ($l in $res.Lines) {
    $ws = @($l.Words)
    $y = ($ws | ForEach-Object { $_.BoundingRect.Y } | Measure-Object -Minimum).Minimum
    $alto = ($ws | ForEach-Object { $_.BoundingRect.Height } | Measure-Object -Average).Average
    $x = ($ws | ForEach-Object { $_.BoundingRect.X } | Measure-Object -Minimum).Minimum
    [pscustomobject]@{ texto = $l.Text; y = [double]$y / $tr.ScaledHeight; x = [double]$x / $tr.ScaledWidth;
        alto = [double]$alto / $tr.ScaledHeight }
}
@{ lineas = @($lineas) } | ConvertTo-Json -Depth 4 -Compress
