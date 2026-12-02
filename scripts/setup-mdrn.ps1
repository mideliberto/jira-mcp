# setup-mdrn.ps1 - store MDRN Jira credentials and register the jira-mdrn MCP server for the mdrn vault.
# Run in your own PowerShell window (it prompts for the API token; nothing is echoed or written to the vault).
$ErrorActionPreference = "Stop"
$py  = "C:\data\projects\jira-mcp\.venv\Scripts\python.exe"
$exe = "C:\data\projects\jira-mcp\.venv\Scripts\jira-mcp.exe"
$cfg = "$env:USERPROFILE\.config\mcp\jira\mdrn-credentials.json"

# 1. Encryption key: reuse the User env var if present, else generate and save it there.
$key = [Environment]::GetEnvironmentVariable("JIRA_ENCRYPTION_KEY", "User")
if (-not $key) {
    $key = (& $py -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())").Trim()
    [Environment]::SetEnvironmentVariable("JIRA_ENCRYPTION_KEY", $key, "User")
    Write-Host "JIRA_ENCRYPTION_KEY saved to your User environment."
}
$env:JIRA_ENCRYPTION_KEY = $key
$env:JIRA_CONFIG_PATH = $cfg

# 2. Credentials (prompts: email, API token hidden, base URL).
& $py "C:\data\projects\jira-mcp\scripts\setup_credentials.py"
if ($LASTEXITCODE -ne 0) { throw "setup_credentials.py failed" }

# 3. Register the MCP server for the mdrn vault on the MDRN Claude config.
$env:CLAUDE_CONFIG_DIR = "C:\Users\mike\.claude-mdrn"
Set-Location "C:\data\vaults\mdrn"
claude mcp add jira-mdrn -s local `
  -e "JIRA_CONFIG_PATH=$cfg" `
  -e "JIRA_ENCRYPTION_KEY=$key" `
  -- $exe
Write-Host "Done. Restart claude-mdrn to load jira-mdrn."
