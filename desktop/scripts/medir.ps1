# Mede memória e processador da Makima no Windows (spec 093, T035).
#
# Uso, no PowerShell, com o programa aberto e parado:
#   powershell -ExecutionPolicy Bypass -File medir.ps1
# Para comparar com a Makima instalada pelo navegador, feche o resto do navegador e use:
#   powershell -ExecutionPolicy Bypass -File medir.ps1 -Programa msedge.exe
param([string]$Programa = 'makima-desktop.exe', [int]$Segundos = 60)

# Junta o programa e todos os processos que ele abriu (a página roda em processos separados)
function Get-Familia {
    $todos = Get-CimInstance Win32_Process
    $ids = @($todos | Where-Object Name -eq $Programa | ForEach-Object ProcessId)
    do {
        $antes = $ids.Count
        $ids += @($todos | Where-Object { $ids -contains $_.ParentProcessId -and $ids -notcontains $_.ProcessId } | ForEach-Object ProcessId)
    } while ($ids.Count -gt $antes)
    Get-Process -Id $ids -ErrorAction SilentlyContinue
}

$inicio = @(Get-Familia)
if ($inicio.Count -eq 0) { Write-Host "O programa $Programa não está aberto."; exit 1 }
$cpu = @{}
$inicio | ForEach-Object { $cpu[$_.Id] = $_.TotalProcessorTime.TotalSeconds }
Write-Host "Medindo por $Segundos segundos. Não mexa no programa..."
Start-Sleep -Seconds $Segundos

$fim = @(Get-Familia)
# Só conta o processador de quem já existia no começo
$gasto = ($fim | Where-Object { $cpu.ContainsKey($_.Id) } | ForEach-Object { $_.TotalProcessorTime.TotalSeconds - $cpu[$_.Id] } | Measure-Object -Sum).Sum
$memoria = ($fim | Measure-Object PrivateMemorySize64 -Sum).Sum / 1MB
$nucleos = [Environment]::ProcessorCount
Write-Host ("Processos: {0}" -f $fim.Count)
Write-Host ("Memória: {0:N0} MB" -f $memoria)
Write-Host ("Processador: {0:N2}% do computador" -f (100 * $gasto / $Segundos / $nucleos))
