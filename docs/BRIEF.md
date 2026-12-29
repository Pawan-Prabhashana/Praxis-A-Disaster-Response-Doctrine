# The operational brief

A brief is built in three steps, and only the middle one can involve a language model.

1. **Facts.** The scorecard, stress test and plan become one typed object. Nothing else may be stated
   as fact.
2. **Text.** A template writes every section from the facts. If a language model is configured, it
   writes the sections instead, from the same facts.
3. **Check.** Every number and every district name in the generated text must appear in the facts. A
   section that fails is replaced by the template's version.

The brief then renders as HTML or PDF. Without a language model everything still works.

## What the check does and does not catch

It catches invented figures and districts that are not part of the plan. It does not understand
meaning: a real figure used in the wrong sentence would pass. So the brief says how it was written, and
a person should read it before it is used.

## Turning on a language model

Set these in `.env`. Any OpenAI-compatible server works, including Ollama, which is free and runs
locally.

```bash
# Anthropic
PRAXIS_LLM_ENABLED=true
PRAXIS_LLM_API_KEY=...

# Ollama
PRAXIS_LLM_ENABLED=true
PRAXIS_LLM_PROVIDER=openai
PRAXIS_LLM_MODEL=llama3.1
PRAXIS_LLM_BASE_URL=http://localhost:11434/v1
```
