# Agent MCP connections

The agent is an MCP client. Run the workspace MCP service separately or use your own compatible endpoints. Its default connection uses Streamable HTTP on http://127.0.0.1:8765/mcp. Provide the same MCP_TOKEN environment value to the agent and the workspace HTTP process. The client never needs access to the registry database, guest image or KVM.

## Point the agent at other servers

Published access rules select exact tools from [mcp_servers.yaml](mcp_servers.yaml). Empty access skips MCP entirely. Replace the workspace entry to run entirely against external tools, or add entries alongside it. Set MCP_SERVERS_FILE to another absolute path if preferred. Relative paths resolve beside the selected config.yaml. Start the model service with provider credentials and the agent with only its required MCP credentials. The local workspace services are optional when omitted from the agent configuration.

See [the combined example](examples/multiple-servers.yaml) for HTTP and stdio. Replace example hosts and executable paths before use.

- HTTP supports HTTPS and local loopback HTTP. Use token_env for a static bearer token if required. Interactive OAuth is not implemented.
- Stdio launches an absolute executable with a list of arguments. Only configure trusted executables. They run on the agent host outside Firecracker. The SDK passes its standard environment subset plus pass_env.
- Every entry defaults to `sandbox_capable: true`. Mark a server `sandbox_capable: false` only after verifying it cannot provide sandbox execution. With `disable_sandbox: true`, the agent skips the entire sandbox-capable endpoint before connection, including its read-only tools. Use a separate read-only endpoint to make those tools available independently. This policy relies on the deployment's classification of each server.
- Each server must declare an allowlist. Tool names default to server__tool. An empty prefix preserves original names. Avoid wildcards for third-party servers. The workspace wildcard permits the registry to grant newly registered tools by name.
- Duplicate names, unavailable configured servers and discovery exceeding 128 tools fail the job. The agent handles text and structured JSON tool results. The server list is administrator-controlled and never chosen by the model.
- External calls go directly to their respective MCP servers. The workspace read-only database policy and Firecracker isolation apply only to workspace tools. Scope each external credential and tool list independently. Do not mix sensitive data with untrusted tools.
