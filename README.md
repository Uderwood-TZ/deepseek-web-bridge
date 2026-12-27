<div align="center">

<img src="assets/hero.svg" alt="DeepSeek Web Bridge" width="100%" />

[![Release v1.0.0](https://img.shields.io/badge/release-v1.0.0-3468ce?style=flat-square)](https://github.com/Uderwood-TZ/deepseek-web-bridge/releases/tag/v1.0.0) [![Windows](https://img.shields.io/badge/Windows-local-1672AE?style=flat-square)](#quick-start) [![MCP](https://img.shields.io/badge/MCP-stdio-46556C?style=flat-square)](https://modelcontextprotocol.io/) [![MIT license](https://img.shields.io/badge/license-MIT-4C596A?style=flat-square)](LICENSE)

[Quick start](#quick-start) &nbsp;·&nbsp; [Tools](#tools) &nbsp;·&nbsp; [Saved answers](#multiple-windows-and-output-storage) &nbsp;·&nbsp; [Changelog](CHANGELOG.md) &nbsp;·&nbsp; [中文](#中文简介)

</div>

Ask **`@DeepSeek`** to research a question in [DeepSeek Chat](https://chat.deepseek.com/). The bridge verifies **Deep Thinking** and **Smart Search** before sending, then saves the answer and available source links for that job.

> `@DeepSeek` Compare two published estimates of the Hubble constant. Give the value, uncertainty and original source for each.

The default enables both switches. For a longer search, keep the job ID and use `get_task` to collect the result.

**Related projects** &nbsp;·&nbsp; [Example and setup](https://uderwood-tz.github.io/codex-bridges/projects/deepseek-web/) &nbsp;·&nbsp; [All 11 plugins](https://uderwood-tz.github.io/codex-bridges/#marketplace)

Try [Kimi](https://github.com/Uderwood-TZ/kimi-web-bridge) for a critique of the argument. The experimental [Capy](https://github.com/Uderwood-TZ/capy-desktop-bridge) bridge checks a separate DeepSeek route before sending.

## What it can do

| Feature | Behavior |
| --- | --- |
| **`@DeepSeek`** | Call the local web bridge inside a fresh Codex conversation. |
| **Deep Thinking + Smart Search** | Both switches start on. You can turn off either one per request. |
| **Dedicated Chrome** | Persistent sign-in in a separate profile using a dedicated Win32 desktop. |
| **Multiple Codex windows** | Shared persistent FIFO queue and cross-process locking. |
| **Saved results** | Per-job Markdown answer and JSON metadata, including available answer links. |
| **Verified submissions** | Exact composer text, new chat, actual toggle states, send intent, and conversation ID checks. |

## Quick start

### Requirements

- Windows, Chrome and ChatGPT/Codex desktop with local plugin support.
- Python 3.10+ (the bundled Codex runtime is detected when available).
- An authorized personal DeepSeek web account.

For a first installation, clone the repository so you can run the sign-in helper.

```powershell
git clone https://github.com/Uderwood-TZ/deepseek-web-bridge.git
cd deepseek-web-bridge
codex plugin marketplace add .
codex plugin add deepseek-web@deepseek-web-bridge
python authorize.py start
# Sign in to DeepSeek in the dedicated window before continuing.
python authorize.py finish
```

<details>
<summary>Existing profile or custom output directory</summary>

If you already authorized the default profile, you can install the plugin directly from GitHub.

```powershell
codex plugin marketplace add Uderwood-TZ/deepseek-web-bridge
codex plugin add deepseek-web@deepseek-web-bridge
```

For direct MCP registration from a local clone, choose one root for the browser profile and the output files. Use the same path for both sign-in commands and the registered server.

```powershell
$bridgeRoot = Join-Path $env:LOCALAPPDATA "DeepSeekBridge"
python register.py --output-root $bridgeRoot
python authorize.py start --output-root $bridgeRoot
# Complete sign-in before finishing.
python authorize.py finish --output-root $bridgeRoot
```

</details>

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

> `@DeepSeek` Use deep thinking and smart search to independently review this problem.

> `@DeepSeek` Analyze the proposed solution with smart search enabled and return the supporting sources.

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

## 中文简介

用 [Kimi](https://github.com/Uderwood-TZ/kimi-web-bridge) 复核论证。实验性的 [Capy](https://github.com/Uderwood-TZ/capy-desktop-bridge) 可在发送前检查另一条 DeepSeek 线路。 [查看示例](https://uderwood-tz.github.io/codex-bridges/projects/deepseek-web/#zh) · [中文插件目录](https://uderwood-tz.github.io/codex-bridges/zh/#marketplace)

在专用 Chrome 窗口完成一次登录后，用 `@DeepSeek` 提问。深度思考和智能搜索默认开启。多窗口共享队列，每个问题有独立的任务号和结果目录。

---

[Back to quick start](#quick-start) &nbsp;·&nbsp; [Release notes](https://github.com/Uderwood-TZ/deepseek-web-bridge/releases) &nbsp;·&nbsp; [Report an issue](https://github.com/Uderwood-TZ/deepseek-web-bridge/issues/new)
