# Medical insurance RAG

FastAPI application for per-user policy ingestion and question answering.

### Multi-agent queries

Answer generation is orchestrated by LangGraph. The graph in
`src/generation/graph.py` runs preparation, routing, specialist drafting,
citation validation, and independent review. Conditional edges end unsupported
or unverified requests with an abstention. See [the graph walkthrough](docs/langgraph.md).

Send an authenticated POST to `/query` with `question`. Omit
`policy_number` to search all your active policies. Include it to scope the
search to the number printed in a particular PDF.
After scoped retrieval and reranking, a Groq router selects a coverage or
comparison specialist. A local check validates each quote and ID before a separate Groq
reviewer evaluates the answer. The reviewer can veto but cannot rewrite it.
Each role uses a fresh message history on the same model, with up to three
Groq requests per query. Empty evidence, unsupported routes, invalid citations,
and failed reviews produce an abstention. Groq API errors return HTTP 503.
The API checks
ownership and active status again before recording the final result.

The default model is `llama-3.3-70b-versatile`. If unavailable, select a
Groq model supporting JSON mode with `GROQ_MODEL=openai/gpt-oss-120b` in
`.env` and restart the server. There is no automatic model switch.

`configs/models.yaml` sets the model defaults, rerank cutoff, and Groq
timeout. The embedding model is fixed to match the stored 1024-dimensional
vectors and the query prefix.

## Clause metadata filters

New ingestions store heuristic tags on parent clauses using the configured
phrases in `configs/policy_schemas.yaml`. Send an optional `clause_tags` array
with `question` in `POST /query`. Both retrieval branches
require every supplied tag, and the API returns 422 for unknown tags. Leave
the array empty for normal retrieval. Reingest older PDFs to enable tag
filters on their clauses.

## Evaluation

Start the API and set `RAG_EVAL_TOKEN` in your shell to a bearer token for
the account that owns the test policy. Use a dedicated test policy and
adapt `eval/example_cases.json` to its wording. The example expects the ICU
definition to mention ICU bed expenses.

```powershell
.venv\Scripts\python -m eval.run_eval --dataset eval/example_cases.json --policy-number POL-001 --output eval-report.json
.venv\Scripts\python -m eval.regression_gate eval-report.json
```

The report records per-case outcomes and latency. The gate requires every
case to pass by default. Pass `--baseline previous-report.json` to catch
previously passing cases that now fail, or `--max-p95-ms` to enforce a
latency budget. A failed gate exits with code 1.

## Ingestion performance

Apply the schema again on existing installations to add the two policy columns.
New versions store the full parser output once in `policies.pdf_metadata`.
Earlier versions retain their clause metadata. Previously unlabelled embeddings
are assumed to use the project's original BGE large English v1.5 model.
Reusing the same policy key lets the application reuse exact matching chunks
from that user's active version. Each upload still creates a new version.

Uvicorn logs stage durations and the number of new unique chunks. The encoder
uses half precision on CUDA when available and otherwise runs on CPU.
The reranker uses CUDA half precision when available and scores up to 25
clauses in batches of two. On GPU memory exhaustion it retries one at a
time, then falls back to CPU. Uvicorn logs query embedding, SQL, reranking
and Groq stage durations without recording question text in those timings.
For local use, run one Uvicorn worker without reload to keep models in memory.
Set `PRELOAD_MODELS=1` in the environment to load both models in the background
on startup. Requests that need the models will wait until loading completes.

## Setup

Use Python 3.12 and PostgreSQL 17 with pgvector 0.8 or newer installed on the server. Java is required for opendataloader-pdf. The database account must be permitted to create the vector extension and tables.

1. Install dependencies: `.venv\Scripts\python -m pip install -r requirements.txt`.
2. Set `DATABASE_URL`, `GROQ_API_KEY`, and a random `JWT_SECRET_KEY` (at least 32 characters) in `.env`.
3. Apply `sql/01_init_schema.sql` to the configured database (for example, `psql "$env:DATABASE_URL" -f sql/01_init_schema.sql`).
4. Start: `.venv\Scripts\python -m uvicorn src.api.main:app --reload` and visit `/docs`.
5. Register, authorize with the bearer token, upload a PDF to `/ingest`, and ask a question at `/query`.

Uploads return `policy_number` when the PDF contains one unambiguous
labelled number. A missing or ambiguous number returns `null`, and the
policy remains searchable without a number. New uploads default to versioning
by extracted number, or by identical PDF content when no number is found.
Supply the optional `policy_key` to keep a version history under a specific key.
Reapply the database schema and reingest older PDFs with their original keys
to populate numbers while retaining version history.

The first ingestion and query download the BGE embedding and reranking models. Run tests with `.venv\Scripts\python -m pytest`.

Tables remain atomic in parent clauses; child chunks split large tables only between rows and repeat the header. Chunk sizes use an approximate token count, and very long rows or individual tables can exceed the target. PDF extraction retains structured JSON metadata including the bounding boxes produced by opendataloader. Model answers can be incorrect; quote checking confirms that citations exist and match text, but does not prove that an answer follows from the quotes.
