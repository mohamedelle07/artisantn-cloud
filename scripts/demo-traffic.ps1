# Genere des commandes de demonstration (version Windows PowerShell)
# Usage : powershell -ExecutionPolicy Bypass -File scripts\demo-traffic.ps1 -N 25
param([int]$N = 25, [string]$Base = "http://localhost:8080")
$names = "Amira Ben Salah", "Youssef Trabelsi", "Salma Gharbi", "Mehdi Jaziri", "Ines Hammami", "Karim Bouaziz"
$cities = "Tunis", "Sfax", "Sousse", "Nabeul", "Ariana", "Bizerte", "Monastir"
$ok = 0; $ko = 0
for ($i = 1; $i -le $N; $i++) {
  $name = Get-Random $names
  $body = @{ customer = @{ name = $name; email = ($name.ToLower().Replace(" ", ".") + "@exemple.tn"); city = (Get-Random $cities) };
             items = @(@{ product_id = (Get-Random -Minimum 1 -Maximum 11); quantity = (Get-Random -Minimum 1 -Maximum 4) }) } | ConvertTo-Json -Depth 5
  try { Invoke-RestMethod -Method Post -Uri "$Base/api/orders/orders" -ContentType "application/json" -Body $body | Out-Null; $ok++ }
  catch { $ko++ }
  Write-Host -NoNewline "`rCommandes : $ok creees, $ko refusees"
  Start-Sleep -Milliseconds 300
}
Write-Host ""
