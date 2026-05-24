$env:OLLAMA_MODELS = "E:\Clg Classwork\NOVA\models\ollama"
$models = @(
    "qwen2.5:7b",
    "qwen2.5:14b",
    "qwen2.5-vl:7b",
    "deepseek-coder:6.7b",
    "nomic-embed-text"
)

foreach ($model in $models) {
    Write-Host "Pulling $model..."
    ollama pull $model
}
