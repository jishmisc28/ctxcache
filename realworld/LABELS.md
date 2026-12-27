# Prompt cache labels

| session | can reuse | label | more labels | first bad call | source |
|---|---|---|---|---|---|
| adk | yes | healthy | - | - | - |
| agno | no | caching_not_requested | - | 1 | agno/models/anthropic/claude.py:143 |
| agno-cache | yes | healthy | caching_not_requested | - | agno/models/anthropic/claude.py:616 (tools), :706; agno/utils/models/claude.py:557 (system) |
| aider | no | caching_not_requested | history_rewritten | 1 | aider/coders/base_coder.py:426; aider/coders/base_coder.py:1322-1330 (reminder); aider/coders/chat_chunks.py:21-28 (files placed after history) |
| aider-cache | no | caching_not_requested | history_rewritten | 1 | aider/coders/base_coder.py:426 ('if cache_prompts and self.main_model.cache_control'); per-model flag in aider/resources/model-settings.yml, fallback aider/models.py:421 |
| autogen | yes | healthy | - | - | - |
| browser_use | partly | system_prompt_changes | same_conversation_other_prompt | 6 | browser_use/agent/judge.py:253 (calls pydantic_ai.direct.model_request); pydantic_ai/direct.py:99-107 (skips prepare_messages); pydantic_ai/models/__init__.py:1903-1910 (adds the sentence for agent runs only) |
| camel | no | caching_not_requested | history_rewritten | 1 | camel/models/anthropic_model.py:198; camel/models/base_model.py:539-578 (reorder) |
| camel-cache | partly | history_rewritten | - | 4 | camel/models/base_model.py:539-578 |
| claude_code | yes | healthy | - | - | - |
| codex | yes | healthy | - | - | - |
| crewai | yes | healthy | - | - | crewai/agents/agent_executor.py:734-740; crewai/llms/providers/anthropic/completion.py:1108-1136 |
| deepagents | yes | healthy | - | - | deepagents/middleware/_prompt_caching.py:140; langchain_anthropic/middleware/prompt_caching.py:146 |
| gemini_cli | partly | history_rewritten | - | 6 | @google/gemini-cli/bundle/chunk-PG6NRKGF.js:357081-357103 (getInitialChatHistory calls getEnvironmentContext), called from startChat:369575 via resumeChat:369529 |
| langchain | no | caching_not_requested | - | 1 | langchain/agents/factory.py (create_agent adds no caching middleware); opt-in at langchain_anthropic/middleware/prompt_caching.py:72 |
| langchain-cache | yes | healthy | - | - | langchain_anthropic/middleware/prompt_caching.py:146-161 |
| llamaindex | no | caching_not_requested | history_rewritten | 1 | llama_index/llms/anthropic/base.py:179 (cache_idx default None); lost history: llama_index/core/storage/chat_store/simple_chat_store.py:19, swallowed at workflows/context/state_store.py:226-237 |
| long_session | partly | idle_expiry | parallel_start, history_rewritten, same_conversation_other_prompt | 13 | langchain_anthropic/middleware/prompt_caching.py:75 (ttl 5m); deepagents/middleware/subagents.py:551 and langgraph/prebuilt/tool_node.py:865 (parallel); deepagents/middleware/summarization.py:1098 (compaction), :886 (standalone summary fallback) |
| mini_swe_agent | yes | healthy | - | - | minisweagent/models/__init__.py:55-60; minisweagent/models/utils/cache_control.py:62-65 |
| open_interpreter | no | caching_not_requested | too_short | 1 | interpreter/core/llm/llm.py:282 (params built without cache_control), :443 |
| openai_agents | yes | healthy | - | - | - |
| opencode | yes | healthy | - | - | - |
| openhands | partly | other | - | 2 | litellm/llms/anthropic/chat/transformation.py:2599-2610 (drops thinking), switched on by openhands/sdk/llm/llm.py:206 (litellm.modify_params = True) |
| openhands_pypi | no | caching_not_requested | - | 1 | openhands/sdk/llm/utils/model_features.py:135-158 and :255; openhands/sdk/llm/llm.py:2510-2524 |
| pydantic_ai | no | caching_not_requested | - | 1 | pydantic_ai/models/anthropic/__init__.py:663-698 |
| pydantic_ai-cache | yes | healthy | - | - | pydantic_ai/models/anthropic/__init__.py:3335, :3495 |
| smolagents | yes | healthy | - | - | - |
| strands | no | caching_not_requested | - | 1 | strands/models/anthropic.py:357-358 ('Caching is off when unset'), :740 |
| strands-cache | yes | healthy | - | - | strands/models/anthropic.py:626-692 |

Full evidence and doubts are in labels.json.

## Surprising
1. browser_use: the judge turn built to reuse the run's cache drops the first system block, so it reads nothing (judge.py:253, pydantic_ai/direct.py:99-107).
2. llamaindex: conversation memory is silently lost between runs, reproduced offline with scripts/llama_mem.py (simple_chat_store.py:19, state_store.py:226-237).
3. camel: a turn with two or more sequential tool calls is reordered in the next request (base_model.py:539-578).
4. aider and the older OpenHands SDK gate caching on model lists that lack claude-sonnet-5-6, so asking for caching has no effect.
5. gemini_cli rebuilds its first message from the current directory tree and date on each resume.

## Not settled
- openhands: whether dropping the thinking field changes the prompt for this model (label "other", low confidence).
- adk: the Gemini minimum size was not in the supplied docs.
- opencode: compiled binary, no source line. claude_code: no source.
- Several breaks may be provoked by the simulated replies: browser_use call 7, long_session calls 33 and 64, openhands call 2.
