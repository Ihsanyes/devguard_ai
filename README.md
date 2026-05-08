# DevGuard AI

DevGuard AI is a local AI-powered coding assistant for Django and React projects. It watches a project folder, runs static analyzers on changed files, applies framework-aware checks, and optionally asks an OpenAI model for senior-engineer style diagnosis and fixes.

## Current MVP

This scaffold implements the Phase 1 foundation plus lightweight Django, React, traceback, and memory plumbing:

- Recursive file watching with `watchdog`
- Debounced analysis on create, modify, and delete events
- Static analyzer adapters for `pylint`, `flake8`, `mypy`, `bandit`, and `semgrep`
- Django heuristics for raw SQL, serializer exposure, CSRF/auth, permissions, and queryset patterns
- React heuristics for hooks, render-state mistakes, and API/security patterns
- OpenAI analysis wrapper with JSON response parsing
- Terminal issue output with severity, file, line, reason, recommendation, and code suggestion
- Traceback analyzer entrypoint
- Optional ChromaDB-ready vector store adapter for future RAG

## Install

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

The static tools are intentionally external. DevGuard skips missing tools instead of crashing, but you get better results when they are installed.

## Configure AI

Create `.env` or set environment variables:

```bash
set DEVGUARD_OPENAI_API_KEY=your_api_key
set DEVGUARD_OPENAI_MODEL=gpt-4.1-mini
```

You can also run without AI:

```bash
python -m agent.main path\to\project --no-ai
```

## Run

Watch a project continuously:

```bash
python -m agent.main path\to\project
```

Analyze all source files once:

```bash
python -m agent.main path\to\project --once
```

Analyze a pasted traceback saved to a file:

```bash
python -m agent.main path\to\project --traceback traceback.txt
```

## Output Example

```text
[HIGH] Possible SQL injection
Source: django.queryset
File: app/views.py:44

Reason:
Raw SQL execution with string interpolation can allow attacker-controlled SQL.

Suggested Fix:
Use Django ORM filters or parameterized queries.
```

## Project Layout

```text
agent/                 CLI, runtime orchestration, config
watcher/               watchdog observer and debounced event handler
analyzers/             static analyzer adapters and AI/traceback analyzers
ai_engine/             OpenAI client, prompt builder, context manager, parser
memory/                vector-store and RAG foundation
django_intelligence/   Django-specific checks
react_intelligence/    React-specific checks
outputs/               terminal and future websocket output
tests/                 focused parser and heuristic tests
```

## Notes

DevGuard is designed to minimize noisy reports. The built-in framework checks focus on high-signal patterns, while broader quality, type, and security checks are delegated to mature tools.

