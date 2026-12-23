---
name: deepseek-web
description: Ask the user's signed-in DeepSeek web chat in an invisible dedicated local Chrome profile, with Deep Thinking and Smart Search enabled by default.
---

Use the DeepSeek MCP tools for user-authorized questions, analysis, and independent research. Set both `deep_think` and `smart_search` to true unless the user specifies otherwise. The bridge checks the actual UI controls before each send. Report the returned `selected_deep_think` and `selected_smart_search` if their state matters to the request.

Use `ask` for short requests and `start_task` followed by `get_task` for longer ones. Retain the job ID, poll until a terminal state, and never repeat an uncertain submission. Concurrent windows use a shared persistent queue so the conversation responses remain isolated. Results and available source links are saved under the configured output directory.

The bridge uses the dedicated signed-in Chrome profile on a separate invisible desktop. Never operate or copy the user's ordinary browser profile. If the service requests sign-in, a CAPTCHA, or another verification, report that condition and allow the user to complete it manually in the dedicated profile. Do not bypass rate limits or access restrictions. Only send content the user authorizes.
