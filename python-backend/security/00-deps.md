# Dependency audits (run by the orchestrator, outside the sandbox)

## pip-audit (uv export --frozen)
```
WARNING:pip_audit._cli:--no-deps is supported, but users are encouraged to fully hash their pinned dependencies
WARNING:pip_audit._cli:Consider using a tool like `pip-compile`: https://pip-tools.readthedocs.io/en/latest/#using-hashes
No known vulnerabilities found
```

## bun audit (auth-service)
```
bun audit v1.4.4 (38afee6c8)

No vulnerabilities found (checked 143 packages) [325.00ms]
```
