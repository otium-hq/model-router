# Model Router 🧭

![](https://img.shields.io/gitlab/pipeline-status/otium-hq/model-router?branch=main&logo=gitlab)
![](https://gitlab.com/otium-hq/model-router/badges/main/coverage.svg)
![](https://img.shields.io/badge/3.14.3-gray?logo=python)
![](https://img.shields.io/badge/ty_checked-gray?logo=astral)
![](https://img.shields.io/badge/0.10.9-gray?logo=uv)

> Every model call from the agents and the editor's autocomplete goes through here: a local decision model routes it, the redactor strips personal details before anything leaves the home, and every attempt is logged so evals can keep tuning the routes.

## Diagrams

### Request

```plantuml
participant agent
participant model_router
participant decision_model
participant ollama
participant redactor
participant model_provider
database attempts

agent -> model_router: prompt + task
model_router -> decision_model: classify (local)
alt local is enough
    model_router -> ollama: prompt
else needs a smarter model
    model_router -> redactor: swap names, numbers, addresses for placeholders (local)
    model_router -> model_provider: redacted prompt
    model_provider --> model_router: reply
    model_router -> redactor: put the real details back
end
model_router -> attempts: route, model, latency (the router's own and the model's), cost, outcome
model_router --> agent: reply
```

### Edit prediction

```plantuml
participant zed
participant model_router
participant ollama
database attempts

zed -> model_router: /v1/completions: the code around the cursor
model_router -> ollama: the local coder slot (code never leaves the home)
ollama --> model_router: the missing middle
model_router -> attempts: model, latency
model_router --> zed: completion
```

### Feedback loop

```plantuml
participant ci
participant evals
database attempts
participant routes

ci -> evals: on every change, and nightly
evals -> evals: redaction: planted personal data must never reach a provider
evals -> evals: candidate families from any maker: task success, latency, price per token
evals -> attempts: compare with logged attempts
evals -> routes: fill the two family slots (each a local + hosted sibling) under the price cap
evals -> evals: the router's own latency stays a small share of each call
evals -> ci: any regression fails the build
```

> two model families, each a small local model with its big hosted sibling; a new maker's family takes a slot by beating it (system ADR §18) <br>
> attempts stay in the home · unredacted calls only when the owner opts in (system ADR §6)
