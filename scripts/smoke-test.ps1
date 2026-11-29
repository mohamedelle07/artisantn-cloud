# Test de bout en bout (version Windows PowerShell)
# Usage : powershell -ExecutionPolicy Bypass -File scripts\smoke-test.ps1
param([string]$Base = "http://localhost:8080")
$ErrorActionPreference = "Stop"
function Pass($m) { Write-Host "  [OK] $m" -ForegroundColor Green }

Write-Host "==> Services"
foreach ($svc in "catalogue", "orders", "notifications", "analytics") {
  $h = Invoke-RestMethod "$Base/api/$svc/health"
  Pass "$svc : $($h.status) (instance $($h.instance))"
}

$products = Invoke-RestMethod "$Base/api/catalogue/products"
Pass "GET /products : $($products.Count) produits"

$deps = Invoke-RestMethod "$Base/api/orders/health/dependencies"
if (-not $deps.all_up) { throw "Communication inter-services en echec" }
Pass "orders joint catalogue et notifications"

$body = @{ customer = @{ name = "Test Windows"; email = "test@artisantn.tn"; city = "Sfax" };
           items = @(@{ product_id = 1; quantity = 1 }) } | ConvertTo-Json -Depth 5
$order = Invoke-RestMethod -Method Post -Uri "$Base/api/orders/orders" -ContentType "application/json" -Body $body
Pass "Commande $($order.reference) : $($order.status), notification $($order.notification_status)"

$n = Invoke-RestMethod "$Base/api/notifications/notifications?recipient=test@artisantn.tn"
Pass "$($n.Count) notification(s) stockee(s) dans MongoDB"

$s = Invoke-RestMethod "$Base/api/analytics/analytics/summary"
Pass "Analytics : $($s.orders_count) commandes, CA $($s.revenue_tnd) TND"
Write-Host "`nTous les tests sont passes." -ForegroundColor Green
