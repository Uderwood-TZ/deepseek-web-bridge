<div align="center">

# DeepSeek Web Bridge

### Your DeepSeek research companion, directly inside Codex.

**深度思考 · 智能搜索 · 独立后台浏览器**

[![Release](https://img.shields.io/badge/release-v1.0.0-4d69f5?style=flat-square)](CHANGELOG.md)
[![MCP](https://img.shields.io/badge/MCP-stdio-0ea5e9?style=flat-square)](https://modelcontextprotocol.io/)
[![Windows](https://img.shields.io/badge/Windows-Chrome-0078d4?style=flat-square)](#quick-start)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776ab?style=flat-square)](https://python.org/)
[![License](https://img.shields.io/badge/license-MIT-555?style=flat-square)](LICENSE)

[Quick start](#quick-start) · [What it can do](#what-it-can-do) · [Tools](#tools) · [Configuration](#configuration) · [Changelog](CHANGELOG.md)

</div>

---

DeepSeek Web Bridge connects your signed-in [DeepSeek web chat](https://chat.deepseek.com/) to the local Codex MCP plugin system. Delegate a research question, request a second opinion, or ask DeepSeek to independently check an argument through the normal web chat interface. The bridge uses a dedicated Chrome profile on an invisible Windows desktop.

Deep Thinking and Smart Search are both enabled by default. Every submission verifies both actual control states and the full prompt.

## What it can do

| Feature | Behavior |
| --- | --- |
| **@DeepSeek** | Call the local web bridge inside a fresh Codex conversation. |
| **Deep Thinking + Smart Search** | Both switches default to on; either can be disabled on request. |
| **Dedicated Chrome** | Persistent sign-in in a separate profile using a dedicated Win32 desktop. |
| **Multiple Codex windows** | Shared persistent FIFO queue and cross-process locking. |
| **Saved results** | Per-job Markdown answer and JSON metadata, including available answer links. |
| **Verified submissions** | Exact composer text, new chat, actual toggle states, send intent, and conversation ID checks. |

## Quick start

### Requirements

- Windows, Chrome and ChatGPT/Codex desktop with local plugin support.
- Python 3.10+ (the bundled Codex runtime is detected when available).
- An authorized personal DeepSeek web account.

```powershell
codex plugin marketplace add Uderwood-TZ/deepseek-web-bridge
codex plugin add deepseek-web@deepseek-web-bridge
```

From a local clone, you can also set an explicit output directory and perform the one-time dedicated-profile login:

```powershell
git clone https://github.com/Uderwood-TZ/deepseek-web-bridge.git
cd deepseek-web-bridge
codex plugin marketplace add .
codex plugin add deepseek-web@deepseek-web-bridge
python register.py --output-root D:\DeepSeekBridge
python authorize.py start --output-root D:\DeepSeekBridge
# Complete the official login manually in the temporary dedicated window.
python authorize.py finish --output-root D:\DeepSeekBridge
```

Open a fresh local Codex conversation and select **`@DeepSeek`**. The dedicated Chrome profile preserves the authorization across conversations.

## Tools

| MCP tool | Purpose |
| --- | --- |
| `status` | Check the dedicated browser, login state and actual option states. |
| `ask` | Submit a question and wait up to 45 seconds. |
| `start_task` | Queue a web question immediately. |
| `get_task` | Retrieve the progress, verified answer, available links and output directory. |
| `cancel_task` | Cancel an exact queued task or a verified running conversation when a stop control is available. |

Both task entry points accept `prompt`, `deep_think` (default true), `smart_search` (default true), and `timeout_seconds`. Keep the returned job ID for polling rather than submitting another copy of the question.

> @DeepSeek Use deep thinking and smart search to independently review this problem.

> @DeepSeek Analyze the proposed solution with smart search enabled and return the supporting sources.

## Multiple windows and output storage

The bridge coordinates multiple local Codex clients through a shared SQLite queue and an OS-released lock. It records intent before Send. Requests whose preparation was interrupted can be recovered safely; requests whose Send intent was committed are polled rather than silently replayed.

Results are bound to the exact prompt and conversation identity. Assistant thinking panels are excluded from the extracted final answer. Each job has its own output directory with an answer Markdown file and result JSON. Links found in the visible answer are returned when available; the bridge does not promise lossless capture of every rich interactive citation.

## Configuration

| Variable | Purpose |
| --- | --- |
| `DEEPSEEK_BRIDGE_ROOT` | Output and profile directory root. Defaults to the user's local application data directory. |
| `DEEPSEEK_CHROME_EXE` | Optional absolute path to Chrome. |
| `DEEPSEEK_BRIDGE_PYTHON` | Optional Python interpreter path. |

The bridge creates separate `对话` and `_bridge` folders under the output root. The latter contains private local task records and the dedicated Chrome profile. Keep that profile private. The script never copies cookies or login files from an existing browser.

## Scope

This is an independent community wrapper for individual, authorized interactions with the official DeepSeek chat website. It uses visible page controls and reads only the requested conversation response. Respect the service's [terms of use](https://cdn.deepseek.com/policies/zh-CN/deepseek-terms-of-use.html) and usage limits. Login, CAPTCHA, quota and other service restrictions require manual handling when they occur.

The website is a distinct product from the [DeepSeek API](https://api-docs.deepseek.com/). Web service availability and account limits can change. The bridge binds its DevTools endpoint to loopback and verifies its ownership by the isolated browser; local processes may still access a loopback debugger, so keep the computer and dedicated profile trusted.

## Development

```powershell
python -m unittest discover -s tests
# Live test through four independent local Codex sessions
python tests/live_multiwindow.py
```

The live test sends four distinct short questions to the signed-in web chat and checks defaults, result identity and output files. The bridge uses Python's standard library.

## License

[MIT](LICENSE). DeepSeek and Codex are the names of their respective products. This project is independent of their operators.
