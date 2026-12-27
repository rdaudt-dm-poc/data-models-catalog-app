# Duplicate table detection: design (POC)

Date: 2026-12-27. Status: draft, awaiting approval.
Source of the retrieval idea: `docs/duplicate-detection-in-memory-brief.md`.

## Intent

The solution should help an organization keep its data models integrated. Today
a proposal can add `Client` beside `Customer` and pass, because the AI review
sees only the changed files. The review should find such tables and say so.

## Scope

In: new tables, compared with the other tables of the same model. Views are not
compared.

Out: new columns on existing tables, missing links, comparison across models,
open pull requests, layers (a separate piece of work), and scale. This is a POC;
a production design would use a vector database or GraphRAG.

## Approaches

| Approach | Trade-off |
|---|---|
| Name and column matching in code | No new dependency, misses synonyms |
| OpenMetadata semantic search | Needs a server, and may not hold the proposed or undeployed tables |
| **Local embeddings in memory, judged by the existing reviewer (chosen)** | No server or stored index; adds heavy Python dependencies |
| The brief's separate workflow and LLM call | Second comment and key, and weaker security than the existing review |

## Design

**Retrieval** (`tools/similar.py`), behind one function so a store can replace it:

- Embeds with `all-MiniLM-L6-v2` at a pinned revision, on CPU, in memory.
- Three signals per table, as in the brief: name, name with description, and
  column matches. Names are split into words; columns found in most tables are
  ignored. Ranks are merged by reciprocal rank fusion.
- No score cut-off. The top 10 candidates go to the reviewer.
- Compares each new table with the model's tables at the base commit and with
  the other new tables of the same change.
- A new table is one whose id is not in the base, so a rename is not new.

**Review.** `tools.review prepare` adds each new table's candidates, with
descriptions and columns, to the prompt as numbered, untrusted text. The same
single model call returns, for each candidate:

- relationship: same concept, subtype or role, same concept in another layer,
  related, unrelated
- recommendation: reuse, extend, create new
- evidence: the definitions and matching columns

The comment lists every candidate not judged unrelated. A new table without a
description is still checked, and the comment asks for one.

**Rule.** A new entry in `standards/rules.yaml`, enforced by AI: a new table does
not repeat a concept that another table of the model already holds, unless the
pull request has a `Justification:` line explaining why. Severity: blocking. It
covers "same concept" only. The data architect still decides.

**While drafting.** `python -m tools.similar` gives the assistant the same
candidates. `model-change` runs it before designing a new table and tells the
member what it found.

**Failure.** If a change adds a table and retrieval cannot run, the review gives
no verdict and says the duplicate check did not run. It never reports "no
duplicates".

## Dependencies and release

- `sentence-transformers` and CPU-only PyTorch go in a separate, pinned
  `requirements-similar.txt`.
- The models repository needs a change: `review.yml` runs `prepare` in its own
  job, which installs them, caches the model download and has no secrets. The
  files it writes pass to the job that holds the API key. `scripts/bootstrap`
  installs them for the assistant. (Changed after the branch review.)
- Then the usual `app.pin` move. The pull request says `standards/` changed.

## Tests

- Retrieval, without the LLM: each expected table is in the top 10. Cases from
  the brief, split by model (`Client` expects `Sales.Customer` in
  AdventureWorks2019 and `DimCustomer` in the warehouse model).
- A few cases written after the signals are fixed, to check they were not tuned
  to the first set.
- Review code: a fake embedder, so most tests need no model download.

## Known limits

- Warehouse tables in the sample model have no descriptions, so matches are weaker.
- Without layers, an intended copy in another layer may be flagged; a
  justification line releases it.
- English only. Recall is measured only on the sample models.
- The same language model drafts and judges.

## Left to the builder

Rule id and wording, prompt section names, comment formatting.
