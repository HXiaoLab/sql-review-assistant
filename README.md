# A Read-Only SQL Assistant with Budgeted Review

Ask a question in English and inspect the generated SQLite query, its result and the cost of a second opinion. This course project compares generating once, reviewing after an execution error and reviewing every query with Llama 3.1 8B Instruct.

[Final report](deliverables/Final_Report.pdf) · [Editable presentation](deliverables/sql-review-assistant.pptx) · [Presentation with synthetic English narration](deliverables/presentation.mp4) · [PowerPoint starter template](deliverables/research-talk-template.potx)

## Run the assistant

Install Docker with Compose v2. Allow space for the 4.7 GB model and container images, and give Docker at least 8 GB of memory for CPU inference. From a fresh checkout, run:

```sh
git clone https://github.com/HXiaoLab/sql-review-assistant.git
cd sql-review-assistant
docker compose up --build -d
```

The first launch downloads the model and initializes a synthetic library database. Open [the query interface](http://localhost:8000) or [the interactive API docs](http://localhost:8000/docs). A named volume caches the model for subsequent launches. The default stack runs locally and needs no commercial API key.

Try **“How many loans are still open at each branch, including branches with zero open loans?”** In the recorded run, both the draft and the revised SQL returned Riverside 2, Harbor 1 and Park 0. The reviewer used a different SQL formulation and preserved all three branch counts. [Recorded API response](demo/example_response.json)

<details><summary>See the running browser interface</summary>

![Query interface showing the submitted library question, generated SQL, model cost and result table](demo/interface.png)

</details>

```sh
curl -s http://localhost:8000/ask -H 'Content-Type: application/json' \
  -d '{"database":"library","question":"How many branches are there?","policy":"always"}'
python3 scripts/smoke_demo.py
docker compose down
```

The smoke test checks results from both model calls, the reported token usage and the expected count of three branches. The project was also built and exercised from a cold model volume on a fresh GitHub-hosted Ubuntu runner. [Docker and real-inference verification](https://github.com/HXiaoLab/sql-review-assistant/actions/runs/47914620597)

## How review works

| Request field | Meaning |
| --- | --- |
| `database` | A registered database name, e.g. `library`. List names with `GET /databases`. |
| `question` | An English question of up to 2,000 characters. |
| `evidence` | Optional domain definitions or other hints, up to 1,500 characters. |
| `policy` | `single` generates once. `on_error` (default) reviews a failed draft. `always` reviews every draft. |

`POST /ask` returns the original and final SQL, execution outcomes, a preview of up to 25 rows and metered calls and tokens. The service supplies a second call with the schema, question, draft, execution status and a maximum of three preview rows. The reviewed query becomes the final answer. A query that fails SQLite execution has `execution.ok = false` and an error message.

SQLite files open in read-only mode. The service restricts database operations and limits execution time, SQL length and output size. The demo listens on loopback. To try a different operator-controlled SQLite file, mount it read-only in the API container and set `SQL_DATABASES_JSON` to a JSON mapping, e.g. `{"sales":"/data/sales.sqlite"}`. Restart the API when replacing a database or changing its schema.

## BIRD study

The study uses a frozen sample manifest with 4 pilot questions and 100 final questions from separate databases. Each final question starts from one shared draft. Two policies requesting review use the same review output and each pays its own call and token cost. References are used offline after generation. Per-question outcomes retain unsuccessful executions and unscorable references. Input hashes and evaluator settings are included. [Data, sampling and scoring](experiments/DATA.md) · [Frozen manifest](experiments/manifest.json)

### Recorded results

| Policy | Matched / scorable | Executed / sampled | Charged model calls | Prompt + output tokens |
| --- | ---: | ---: | ---: | ---: |
| Generate once | 25 / 98 | 59 / 100 | 100 | 107,922 |
| Review after an error | 30 / 98 | 74 / 100 | 141 | 169,456 |
| Review every query | 32 / 98 | 70 / 100 | 200 | 233,688 |

Compared with generating once, error-triggered review fixed 5 answers and lost 0 matches. Reviewing all queries fixed 9 and lost 2. All 100 questions count toward cost. 2 reference results exceeded the scorer’s time or row limits. The match rate describes agreement on this database snapshot. [Question-level results](experiments/final.json)

To reproduce the study using the model from the Docker stack, enable the local model port and follow the data guide:

```sh
docker compose -f compose.yaml -f compose.benchmark.yaml up --build -d
```

The measured run used llama.cpp b13051 on Apple Metal. The portable Compose app uses Ollama with the same Llama 3.1 8B Instruct Q4_0 model weights. Inference engines and database timeouts can affect repeated results. The repository distributes identifiers, hashes, generated metrics and the original demo. Obtain the full BIRD databases and annotations from the authors through the data guide.

## Project files

| Path | Purpose |
| --- | --- |
| [sql_assistant/](sql_assistant/) | FastAPI service, browser interface, SQL generation, review policies, database execution and scoring |
| [scripts/](scripts/) | Data validation, benchmark runner and live smoke test |
| [experiments/](experiments/) | Protocol, sample manifest and measured pilot/final outcomes |
| [demo/](demo/) | Synthetic library fixture, recorded browser and API output |
| [report/](report/) | Editable report HTML, template and a builder tied to the frozen outcomes |
| [deliverables/](deliverables/) | Final report, editable project presentation, reusable template and narrated walkthrough |

To run the standard-library tests, use `python3 -m unittest discover -s tests -v` with Python 3.11 or newer. For local FastAPI development, create a virtual environment and install `requirements.txt`. Point `SQL_MODEL_BASE_URL` at a running OpenAI-compatible inference endpoint with usage reporting and set `SQL_MODEL_NAME` to the served model. Run `uvicorn sql_assistant.api:app` from the repository root.

## Sources

The evaluation uses BIRD (Li et al., 2023) and builds on research into model self-correction for SQL (Pourreza & Rafiei, 2023). Comparing results on one database gives a practical proxy for correctness. Alternative database instances can reveal differences between apparently matching queries (Zhong et al., 2020). [BIRD paper](https://arxiv.org/abs/2305.03111) · [DIN-SQL](https://arxiv.org/abs/2304.11015) · [Semantic evaluation](https://aclanthology.org/2020.emnlp-main.29/)
