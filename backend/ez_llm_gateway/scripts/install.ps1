# EZ LLM Gateway installer (Windows PowerShell).
# Prompts for database settings (default: SQLite in .\db), writes env\.env,
# creates a virtual environment, installs dependencies and creates the database.
$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

$EnvDir  = Join-Path $ProjectRoot "env"
$EnvFile = Join-Path $EnvDir ".env"
$VenvDir = Join-Path $ProjectRoot ".venv"

function Read-Answer([string]$Prompt, [string]$Default = "") {
    if ($Default) { $reply = Read-Host "$Prompt [$Default]" } else { $reply = Read-Host $Prompt }
    if ([string]::IsNullOrWhiteSpace($reply)) { return $Default }
    return $reply.Trim()
}

function Read-Secret([string]$Prompt) {
    $secure = Read-Host $Prompt -AsSecureString
    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    try { return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr) }
}

function Invoke-Checked([string]$Exe, [string[]]$Arguments) {
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Command failed: $Exe $($Arguments -join ' ')" }
}

Write-Host "=== EZ LLM Gateway installer ==="

# --- Python / virtualenv ------------------------------------------------------
$python = Get-Command python -ErrorAction SilentlyContinue
if (-not $python) { $python = Get-Command py -ErrorAction SilentlyContinue }
if (-not $python) { throw "Python 3.10+ is required but was not found on PATH." }

if (-not (Test-Path $VenvDir)) {
    Write-Host "Creating virtual environment in .venv ..."
    Invoke-Checked $python.Source @("-m", "venv", $VenvDir)
}
$VenvPy = Join-Path $VenvDir "Scripts\python.exe"

Write-Host "Installing dependencies ..."
Invoke-Checked $VenvPy @("-m", "pip", "install", "--upgrade", "pip", "--quiet")
Invoke-Checked $VenvPy @("-m", "pip", "install", "-e", ".[dev]")

# --- Administrator ------------------------------------------------------------
Write-Host ""
Write-Host "--- Administrator ---"
while ($true) {
    $AdminEmail = Read-Answer "Administrator email"
    if ($AdminEmail -match '^[^@\s]+@[^@\s]+\.[^@\s]+$') { break }
    Write-Host "Please enter a valid email address."
}

# --- Backend server -----------------------------------------------------------
Write-Host ""
Write-Host "--- Backend server ---"
$AppHost = Read-Answer "Backend host" "127.0.0.1"
while ($true) {
    $AppPort = Read-Answer "Backend port" "8080"
    $portNumber = 0
    if ([int]::TryParse($AppPort, [ref]$portNumber) -and $portNumber -ge 1 -and $portNumber -le 65535) { break }
    Write-Host "Please enter a port number between 1 and 65535."
}

# --- Database questions -------------------------------------------------------
Write-Host ""
Write-Host "--- Database configuration ---"
$DbType = (Read-Answer "Database type (sqlite/postgresql/mysql)" "sqlite").ToLower()

function ConvertTo-UrlPart([string]$Value) { return [Uri]::EscapeDataString($Value) }

switch -Regex ($DbType) {
    "^sqlite$" {
        $DbPath = Read-Answer "SQLite database file" "db/ez_llm_gateway.db"
        if (-not [IO.Path]::IsPathRooted($DbPath)) { $DbPath = Join-Path $ProjectRoot $DbPath }
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $DbPath) | Out-Null
        $DatabaseUrl = "sqlite:///" + ($DbPath -replace "\\", "/")
    }
    "^(postgresql|postgres)$" {
        $DbHost = Read-Answer "Host" "localhost"
        $DbPort = Read-Answer "Port" "5432"
        $DbName = Read-Answer "Database name" "ez_llm_gateway"
        $DbUser = Read-Answer "User" "postgres"
        $DbPass = Read-Secret "Password"
        Invoke-Checked $VenvPy @("-m", "pip", "install", "-e", ".[dev,postgresql]")
        $DatabaseUrl = "postgresql+psycopg://$(ConvertTo-UrlPart $DbUser):$(ConvertTo-UrlPart $DbPass)@${DbHost}:${DbPort}/${DbName}"
    }
    "^(mysql|mariadb)$" {
        $DbHost = Read-Answer "Host" "localhost"
        $DbPort = Read-Answer "Port" "3306"
        $DbName = Read-Answer "Database name" "ez_llm_gateway"
        $DbUser = Read-Answer "User" "root"
        $DbPass = Read-Secret "Password"
        Invoke-Checked $VenvPy @("-m", "pip", "install", "-e", ".[dev,mysql]")
        $DatabaseUrl = "mysql+pymysql://$(ConvertTo-UrlPart $DbUser):$(ConvertTo-UrlPart $DbPass)@${DbHost}:${DbPort}/${DbName}"
    }
    default { throw "Unsupported database type: $DbType" }
}

# --- LLM for classifying queries ----------------------------------------------
Write-Host ""
Write-Host "--- LLM used to classify chat queries ---"
Write-Host "Any model on an OpenAI-compatible endpoint works; the default is the free tier of Gemini."
Write-Host "Get a free Gemini API key at https://aistudio.google.com/apikey"
$LlmModel  = Read-Answer "LLM model" "gemini-3-flash-preview"
$LlmApiKey = Read-Secret "LLM API key"
if ([string]::IsNullOrWhiteSpace($LlmApiKey)) {
    Write-Host "No API key entered. Every chat query is treated as text until LLM_API_KEY is set in env\.env."
}

# --- Outgoing email -----------------------------------------------------------
Write-Host ""
Write-Host "--- Outgoing email ---"
Write-Host "The default is Gmail. Its key is an app password, not your normal password; create one at"
Write-Host "https://myaccount.google.com/apppasswords (the account needs 2-Step Verification)."
while ($true) {
    $MailUrl = Read-Answer "Mail server URL" "smtp://smtp.gmail.com:587"
    if ($MailUrl -match '^smtps?://\S+$') { break }
    Write-Host "Please enter a URL such as smtp://host:587 or smtps://host:465."
}
$MailApiKey = Read-Secret "Mail API key (press Enter to skip email)"
$MailFrom = ""
if ([string]::IsNullOrWhiteSpace($MailApiKey)) {
    Write-Host "No mail API key entered. Email is off until MAIL_API_KEY and MAIL_FROM are set in env\.env."
} else {
    while ($true) {
        $MailFrom = Read-Answer "Send emails from (for Gmail, the account's address)"
        if ($MailFrom -match '^[^@\s]+@[^@\s]+\.[^@\s]+$') { break }
        Write-Host "Please enter a valid email address."
    }
}

# --- Write env\.env -----------------------------------------------------------
New-Item -ItemType Directory -Force -Path $EnvDir | Out-Null
$writeEnv = $true
if (Test-Path $EnvFile) {
    $overwrite = Read-Answer "env\.env already exists. Overwrite? (y/n)" "n"
    if ($overwrite -notmatch "^[Yy]") { Write-Host "Keeping existing env\.env"; $writeEnv = $false }
}
if ($writeEnv) {
    $content = @"
# EZ LLM Gateway configuration - contains secrets, do not commit.
HOST=$AppHost
PORT=$AppPort

DATABASE_URL=$DatabaseUrl
DATABASE_ECHO=false

LLM_MODEL=$LlmModel
LLM_API_KEY=$LlmApiKey

MAIL_URL=$MailUrl
MAIL_API_KEY=$MailApiKey
MAIL_FROM=$MailFrom

# Email the admin when a gateway model fails more often than this in an hour
MAX_MODEL_INVOCATION_FAILURE=4
# Hourly cost limit in USD of models added without one; the admin gets an email when a model costs more
DEFAULT_HOURLY_COST_LIMIT=1.00
"@
    # UTF-8 without BOM so python-dotenv reads the first key correctly
    [IO.File]::WriteAllText($EnvFile, $content, (New-Object System.Text.UTF8Encoding $false))
    Write-Host "Wrote $EnvFile"
}

# --- Create database and admin user -------------------------------------------
Write-Host ""
Write-Host "Creating database and admin user ..."
Invoke-Checked $VenvPy @("-m", "ez_llm_gateway.install", "--admin-email", $AdminEmail)

# --- Verify -------------------------------------------------------------------
Write-Host ""
$runTest = Read-Answer "Run the database connectivity test now? (y/n)" "y"
if ($runTest -match "^[Yy]") { & $VenvPy -m pytest }

Write-Host ""
Write-Host "Done. Start the gateway with:"
Write-Host "  .\.venv\Scripts\python.exe src\main.py"
