# Postman Collection Guide

1. Start all local services natively:
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\run-local.ps1
   ```
2. Import both files into Postman:
   - `Oracle-HCM-MCP.postman_collection.json`
   - `dev.postman_environment.json`
3. Select the **Oracle HCM AI Hub - Local Dev** environment.
4. Run the collection in order (`01` through `10`) using Postman Collection Runner, or via CLI:
   ```powershell
   npx newman run postman\Oracle-HCM-MCP.postman_collection.json -e postman\dev.postman_environment.json
   ```

> **Note:** No secrets or hardcoded tokens are stored in the environment file; folder `01 - Authentication` dynamically acquires local demo tokens and stores them in Postman environment variables.
