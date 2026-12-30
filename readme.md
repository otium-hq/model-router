# Model Router 🧭

![](https://img.shields.io/gitlab/pipeline-status/otium-hq/model-router?branch=main&logo=gitlab)
![](https://gitlab.com/otium-hq/model-router/badges/main/coverage.svg)
![](https://img.shields.io/badge/3.14.3-gray?logo=python)
![](https://img.shields.io/badge/ty_checked-gray?logo=astral)
![](https://img.shields.io/badge/0.10.9-gray?logo=uv)

> Every model call from the agents and the editor's autocomplete goes through here: a local decision model routes it, the redactor strips personal details before anything leaves the home, and every attempt is logged so evals can keep tuning the routes.

## Diagrams

### Request

```mermaid
sequenceDiagram
    participant agent
    participant model_router
    participant decision_model
    participant llama_cpp
    participant redactor
    participant model_provider
    participant attempts

    agent ->> model_router: prompt + task
    model_router ->> decision_model: classify (local)
    alt local is enough
        model_router ->> llama_cpp: prompt
    else needs a smarter model
        model_router ->> redactor: swap names, numbers, addresses for made-up ones (local)
        model_router ->> model_provider: redacted prompt
        model_provider -->> model_router: reply
        model_router ->> redactor: put the real details back
    end
    model_router ->> attempts: route, model, latency (the router's own and the model's), cost, outcome
    model_router -->> agent: reply
```

### Edit prediction

```mermaid
sequenceDiagram
    participant zed
    participant model_router
    participant llama_cpp
    participant attempts

    zed ->> model_router: /v1/completions: the code around the cursor
    model_router ->> llama_cpp: the local coder slot (code never leaves the home)
    llama_cpp -->> model_router: the missing middle
    model_router ->> attempts: model, latency
    model_router -->> zed: completion
```

### Feedback loop

```mermaid
sequenceDiagram
    participant ci
    participant evals
    participant attempts
    participant routes

    ci ->> evals: on every change, and nightly
    evals ->> evals: redaction: planted personal data must never reach a provider
    evals ->> evals: candidate families from any maker: task success, latency, price per token
    evals ->> attempts: compare with logged attempts
    evals ->> routes: fill the two family slots (each a local + hosted sibling) under the price cap
    evals ->> evals: the router's own latency stays a small share of each call
    evals ->> ci: any regression fails the build
```

> two model families, each a small local model with its big hosted sibling; a new maker's family takes a slot by beating it (system ADR §18) <br>
> attempts stay in the home · unredacted calls to an online model only when the owner opts in (system ADR §6) <br>
> `in_home: true` in cfg.yml says that the model runs in the home: it gets every request as it is, whole and with the real values. Without it everything is redacted, whatever the address

## What the redactor promises

For every request to a model that isn't in the home, also in the middle of a chat that began there.

| What | Promise |
|---|---|
| Values with a recognizable format: emails, phone numbers, SSNs, cards, tokens, keys and the rest of [the list](src/redaction/formats.yml), which says which ones need their label nearby | zero leaks, one miss blocks a release |
| Labelled values in forms and tables, except what's not covered below | zero leaks, one miss blocks a release |
| The family's own surnames, from [their file](#not-covered-first-names) | always hidden, except in the spellings listed there |
| Other surnames and casual talk | no promise of zero, the measured miss rates are below |
| First names | not hidden: "Niamh Zubiri" goes out as "Niamh Brandvold" |
| Passwords that are plain words | not covered |
| One-time codes: sign-in, delivery, pickup | not covered, they expire |
| Birth dates | not covered, without them the model makes up an age or a date |

## What the redactor misses

Measured on made-up messages the redactor's author never saw. A miss is a value that would reach the online model.

The first look is the honest number. The rerun is batches 7 to 10 again on `7cafcfe`, after the causes of the misses in 7 to 9 were known and fixed. It ran with a limit of 10,000 tokens per message, not today's 5,000. Birth dates and, in the rerun, one-time codes are left out: they aren't covered.

| Kind | First look | Batch, commit | Rerun |
|---|---|---|---|
| Values with a shape of their own: cards, bank accounts, SSNs, keys | 0 of 46 | 8, `1fa04de` | 0 of 111 |
| Labelled values in forms, tables and files, plain-word passwords left out of the rerun | 0 of 54 | 8, `1fa04de` | 0 of 83 |
| Policy, member, claim, licence and account numbers, card codes in free talk | 0 of 14 | 9, `38c31ff` | 0 of 43 |
| Passwords and codes in free talk, all together, plain-word passwords left out | 1 of 33 | 9, `38c31ff` | 0 of 85 |
| ⤷ passwords with digits or symbols | 0 of 22 | 9, `38c31ff` | 0 of 58 |
| ⤷ codes | 1 of 11 | 9, `38c31ff` | 0 of 27 |
| Names in short messages | 1 of 22 | 8, `1fa04de` | 2 of 51 |
| **Names inside long pages** | **8 of 56** | 10, `54b3bc3` | 8 of 56 |
| Addresses inside long pages | 0 of 8 | 10, `54b3bc3` | 0 of 8 |
| Addresses | 0 of 8 | 8, `1fa04de` | 1 of 23 |
| Phone numbers and emails | 0 of 16 | 7, `d4e99e5` | 0 of 24 |

Free talk as a whole, plain-word passwords left out: 2 of 43, 5 of 53 and 1 of 52 in batches 7, 8 and 9, limit 5%. With them: 5 of 47, 8 of 61 and 6 of 60. Birth dates still count in these. Rerun of all three, without plain-word passwords, birth dates and one-time codes: 0 of 128.

### Not covered: passwords that are plain words

A password of only letters, spaces and hyphens, like "marigold", is out of scope. **Expect it to reach the online model.** The label rule catches most in forms and tables, not all. In free talk more than half get through:

| Measured | Missed | Batch, commit |
|---|---|---|
| Free talk, first look | 5 of 8 | 9, `38c31ff` |
| Free talk, rerun | 12 of 20 | 7 to 9, `1259020` |
| Forms and tables, rerun | 1 of 14 | 7 and 8, `1259020` |
| In messages with recognizable formats, rerun | 0 of 3 | 7 and 8, `1259020` |
| The author's own sentences, also used for tuning | 28 of 110 | `1259020` |

> a plain word used as a password looks like any other word, so no rule can promise to find it <br>
> passwords with a digit or symbol, tokens, keys and codes are in scope, see the table above

### Not covered: one-time codes

"Your verification code is 640275" goes out as it is, because the text says it's a one-time code. Door, alarm and card codes, PINs and backup codes stay hidden. So does any code when the text doesn't clearly say it's one-time, or when its line also mentions a card, a door, a PIN or the like.

### Not covered: first names

"Call Niamh" goes out as it is, the owner decided so. Surnames stay home: "Ana García López" keeps only "Ana".

- In a full name the position says which word is the first name. Next to a comma ("Zubiri, Niamh") only [the list](src/redaction/first_names.txt) counts.
- A lone word needs the list: first names given to at least 1,000 children in the US since 1950, without the most common surnames. A lone "Taylor" is on it, so it goes out even if it was meant as the surname.
- Anything unclear is hidden, like "Begoña" alone, which isn't on the list.

**The family's own surnames are always hidden**, also when the name model misses them. `family_names` in cfg.yml is the path of a text file, one surname per line. The file is personal: it stays in the home, in no repo and no log.

- "García López" on one line hides each of the two on its own, with or without accents, in any capitals, and in "García's" or `scan_garcia_2027.pdf`. "de la" and the like stay.
- A surname that's also a normal word needs a capital: "Dear Mr. Cook" is hidden, "I'll cook" isn't. At the start of a sentence, "Cook the rice" loses its "Cook" as well, and the answer gets it back.
- Not found: a plural like "the Garcías", or two names run together like "GarcíaLópez", unless the name model sees them.
- A missing or empty file stops the router at the start, with the reason in one line. With `in_home: true` it isn't needed.

Over all made-up messages so far, `dc9b069`: 13 of 209 full names lost their surname to the online model. With first names hidden as well it was 11 of 209. Some the name model misses. Others it finds without the first name, and a lone "Kelly" is on the list.

### Not covered: birth dates

"Ida, born 14 March 1959" goes out as it is. Hidden, the date made Glimmer, a 30B model, invent things: an age of 25 in 2 of 3 tries. With the right age next to the label it filled in a wrong birth date in 3 of 3 forms. The numbers around a birth date stay hidden. A date with no birth word next to it was never hidden.

### What the model still gets done

The same made-up tasks with real values and through the redactor, three tries each, on Glimmer 1.5 (30B), `7cafcfe`:

| Tasks | Real values | Redacted |
|---|---|---|
| Everyday: mails, names, links, phone numbers | 69 of 69 | 69 of 69 |
| Numbers to repeat or work with | 20 of 21 | 19 of 21 |
| Cards, bank transfers, an SSN in a form | 19 of 21 | 17 of 21 |
| Shell commands | 11 of 12 | 7 of 12 |
| Door, card and PIN codes | 15 of 15 | 8 of 15 |
| Questions about a long pasted text | 18 of 18 | 18 of 18 |

No wrong value was used in any of them. In the redacted misses the model stopped, asked or wanted to check first. A code like `SECRET_1` never fits a field that only takes a number: 0 of 6.

> pasted text: when the answer was in the part left out, saying so counts as right, 9 of 9 <br>
> a page too long for one message: read on and found in 6 of 6 when the tool can start at a character, 4 of 6 by line. When it can't, the model said that it saw only the beginning in 1 of 6, and otherwise that the page doesn't have it

### How long a message waits

Only new text costs time: the next turn after a long one takes 0.5 s. The limit is 10 s for one message, so it's cut at 5,000 tokens. Seconds on a Ryzen 3950X with 4 threads, middle of 3 tries, `3572507`:

| New text, English | Alone | While a film converts |
|---|---|---|
| 1,000 tokens | 0.9 | 1.0 |
| 5,000 tokens | 5.2 | 6.0 |
| 7,500 tokens | 7.9 | 11.7 |
| 10,000 tokens | 10.6 | 13.1 |
| 5,000 tokens from each of four agents at once, the last one | 21.6 | 24.2 |

> peak memory 2.2 GB

### Before homecloud pins a new version

```sh
uv run poe openclaw
```

Sends three complete requests, as OpenClaw 2026.12.10 writes them (made-up data), through the real name model. It fails if anything is swapped besides personal data and a few harmless examples. CI has no name model, so **run it by hand before every pin**. A new OpenClaw version needs new requests in [requests.jsonl](src/evals/openclaw/requests.jsonl).

### Good to know

> an account or order number with no label is only recognised by its length, so a short one can get through <br>
> long pages: made-up lines put into eight 8,000-character pages (man pages, readmes, code, a lock file, a licence); the same lines alone missed 1 of 28 names and 0 of 4 addresses. The lines have nothing to do with the text around them, so real mail may do better or worse <br>
> 5,000 tokens of a tool result or user message are checked and sent, a note says what was left out. A tool's text keeps its beginning, a person's keeps its beginning and its last 500 tokens <br>
> OpenClaw sends a whole chat branch as one user message to be summed up, so a long branch's summary misses the middle <br>
> a number, date or address found only in the model's own thinking or tool calls becomes a code there, like `ACCOUNT_1`. A made-up number could be calculated or paid with, a code can't. A name found there is hidden from that message on <br>
> harmless things hidden: 1 of 37 in batch 9, and 2 of 41, 3 of 44 and 1 of 37 in the rerun of 7, 8 and 9; the model sees a made-up value there <br>
> harmless talk about passwords, written by the redactor's author: a plain word hidden in 6 of 45 made-up sentences, like "yesterday" in "my password expired yesterday", and in 2 of 26 lines from real docs
