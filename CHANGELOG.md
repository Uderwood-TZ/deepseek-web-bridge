# Changelog

### Documentation · 2026-12-28

- Added an English and Chinese guide with a worked example and setup requirements. Linked Kimi and Capy for related workflows. Existing commands, defaults and plugin versions are unchanged.

### Documentation · 2026-12-25

- Added a project banner, direct links to setup and tools, and a worked Codex prompt. The Chinese overview covers the default workflow.
- Made the default-profile login the primary installation path. Kept custom storage and direct MCP registration together so authorization uses the same profile as the bridge.

## 1.0.0

- Initial local Codex marketplace plugin for the official DeepSeek web chat.
- Added a dedicated Chrome profile and invisible Win32 desktop using verified loopback DevTools connections. Existing ordinary Chrome windows and profiles remain independent.
- Added a one-time manual login workflow with explicit start/finish commands to move only the dedicated browser back into isolation.
- Enabled Deep Thinking and Smart Search by default. Both switches are independently configurable and verified before each send.
- Added persistent per-user SQLite FIFO, cross-process synchronization, durable send intent, safe interrupted-preparation recovery, exact prompt/conversation checks and bounded result polling.
- Added final-answer extraction separated from the thinking panel, optional visible source links, provider-error handling and saved per-job Markdown/JSON outputs.
- Added direct Codex MCP registration, local plugin metadata, six regression tests, and an opt-in live test through four independent local Codex sessions.
- Verified all six offline tests and four separate Codex app-server processes on Windows. Each submitted a distinct live web chat question with both option switches enabled, received its own expected answer, and saved both result files. The last of the four completed in about 19 seconds during the observed run.
