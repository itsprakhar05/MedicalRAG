# LangGraph answer workflow

LangGraph now orchestrates answer generation. FastAPI still handles authentication,
policy selection, retrieval, reranking, final ownership checks, and audit logging.
Groq is called through the existing SDK helper rather than a LangChain model wrapper.

```mermaid
flowchart TD
    S([Start]) --> P[Prepare sources]
    P --> R[Route question]
    P -->|No evidence| A[Abstain]
    R --> D[Specialist draft]
    R -->|Unsupported or invalid route| A
    D --> V[Validate citations]
    V -->|Valid| W[Independent review]
    V -->|Invalid| A
    W -->|Approved| E([Return answer])
    W -->|Rejected or invalid| A
    A --> E
```

## Files and concepts

- `src/generation/graph.py`: `AnswerState` describes data passed between nodes.
  Each node returns only the fields it updates. Conditional edges decide whether
  to continue or abstain. `build_generation_graph()` compiles the workflow.
- `src/generation/pipeline.py`: `generate(question, clauses)` remains the API-facing
  entry point. It owns the Groq client, invokes the graph, returns only `result`,
  and translates provider failures into `GenerationUnavailable` (HTTP 503 at the API).
- `src/generation/generator.py`: sends model requests.
- `src/generation/verifier.py`: performs local citation checks.
- `src/generation/prompts.py`: defines routing, specialist, and reviewer instructions.

The graph is built per request with a request-scoped model caller. There is no
checkpointer, conversation memory, or cross-request graph state. Client objects
and credentials are not placed in graph state. No extra model calls or graph retry
loops are added: successful answers require the same three logical Groq calls,
with the existing SDK retry setting. Empty retrieval returns before opening a client.

The coverage and comparison specialists share the draft node, which selects the
appropriate prompt using the route. Citation validation and review are separate
nodes so their failure paths are explicit.

## Running and learning

Install dependencies and restart the server:

```powershell
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m uvicorn src.api.main:app
```

The `/query` request and response formats are unchanged. Read `AnswerState`, then
the node functions, then the edges at the bottom of `build_generation_graph()`.
Tests in `tests/test_langgraph.py` demonstrate streaming node updates with a fake
model caller so the graph can be explored without API calls or a database.

LangGraph is an orchestration change; it does not itself improve retrieval accuracy
or remove provider rate limits. LangChain Core is installed as a transitive dependency.

Reference: [LangGraph StateGraph API](https://reference.langchain.com/python/langgraph/graph/state/StateGraph).
