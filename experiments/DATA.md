# Reproducing the BIRD evaluation

## Obtain the public inputs

This experiment samples 4 pilot questions and 100 final questions from the 1,534-question November 6, 2025 BIRD-SQL development release. It uses the full development SQLite files from the June 27, 2024 package. The manifest pins the annotation checksum and the byte-level checksum of each database. Extract both layers of the full database archive. The mini-development archive contains different versions of several database files. The sample identifiers and aggregate measurements are included in this repository. Download the source data from the authors. [BIRD project](https://bird-bench.github.io/) · [Versioned dataset card and CC BY-SA 4.0 license](https://huggingface.co/datasets/birdsql/bird_sql_dev_20251106/blob/3c11fb193e5439b338e23677fa0aae11e8b85db9/README.md)

From the repository root, run these commands with curl, unzip, and Python 3.11 or newer.

```sh
mkdir -p data/raw
curl --fail --location --retry 3 \
  https://huggingface.co/datasets/birdsql/bird_sql_dev_20251106/resolve/3c11fb193e5439b338e23677fa0aae11e8b85db9/data/dev_20251106-00000-of-00001.json \
  -o data/raw/annotations.json
curl --fail --location --retry 3 \
  https://bird-bench.oss-cn-beijing.aliyuncs.com/dev.zip -o data/raw/dev.zip
unzip -p data/raw/dev.zip dev_20240627/dev_databases.zip > data/raw/dev_databases.zip
unzip -oq data/raw/dev_databases.zip 'dev_databases/*/*.sqlite' -d data/raw
python -m scripts.prepare_bird --annotations data/raw/annotations.json --databases data/raw/dev_databases
```

## Sample and model

The pilot uses two databases, California schools and Formula 1, with two questions from each. The final sample uses all nine remaining databases. A SHA-256 ranking with the fixed seed `budgeted-review-course-v1` orders the databases and the question IDs inside each database. Round-robin selection takes 12 questions from European football and 11 from each remaining database. The sample uses database-balanced weights. Its percentages describe these 100 questions.

For each ID the model receives the SQLite table definitions, the question, and its provided BIRD evidence. One generation and at most one review supply all three policies. A review sees the first SQL, execution status and bounded result preview. Calls and tokens are charged to each policy as if it ran separately. Reference SQL becomes available to the scorer after the model calls finish.

The benchmark runner executes on the host and sends requests directly to a local OpenAI-compatible model server. From this repository, start the project's Compose configuration with the benchmark override. It publishes the model endpoint to the host loopback address on port 11434. The first launch downloads the model.

```sh
docker compose -f compose.yaml -f compose.benchmark.yaml up --build -d
docker compose -f compose.yaml -f compose.benchmark.yaml logs -f pull
```

When the model pull completes, exit the log viewer and run the Python commands below. An existing local model server that reports token usage can also be used by setting the URL and model variables below.

The measured configuration used the Llama 3.1 8B Instruct Q4_0 GGUF (SHA-256 `8eeb52dfb3bb9aefdf9d1ef24b3bdbcfbe82238798c4b918278320b6fcef18fe`), llama.cpp build b13051, one 8,192-token slot, seed 42, greedy decoding and up to 384 output tokens. Record your model, quantization and runtime in the run label. Different versions of weights, prompt templates and inference engines can change the generated SQL.

```sh
export SQL_MODEL_BASE_URL=http://127.0.0.1:11434/v1
export SQL_MODEL_NAME=llama3.1:8b-instruct-q4_0
python -m scripts.evaluate_bird --annotations data/raw/annotations.json \
  --databases data/raw/dev_databases --split pilot --output .runtime/my-pilot.json \
  --run-label "local reproduction"
python -m scripts.evaluate_bird --annotations data/raw/annotations.json \
  --databases data/raw/dev_databases --split final --output .runtime/my-final.json \
  --run-label "local reproduction"
```

The runner verifies source checksums before inference, writes each completed case using an atomic file replacement, and can resume the same output with matching settings. Model SQL can be inspected under `.runtime/traces/<output-stem>/`. Each public report contains question IDs, model name, scoring outcomes and metered token counts.

## Outcome and error accounting

A successful API execution can show a 25-row preview. For scoring, rerun the candidate against the same database and fetch up to 10,001 rows. The reference and candidate must both have at most 10,000 rows for an exact comparison. Each receives a ten-second VM deadline. A failed service query counts as an unsuccessful answer. A reference error, timeout or row cap is reported separately. Candidate errors or caps on a scorable reference count as a failure to establish agreement. No comparison accepts matching truncated prefixes.

A match requires equal column count, column order, row multiplicity, and SQLite values. Compare row sequences if the reference has an outer ORDER BY and multisets otherwise. Output aliases are ignored. Numeric comparisons use Python equality without tolerance. This strict match can reject valid reordering inside an ORDER BY tie or equivalent floating-point computations. Conversely, different SQL can agree on one database instance, including by returning the same empty result. Results measure single-instance agreement under this course protocol. Official BIRD leaderboard execution scores use a different protocol.

A fix changes a non-match on a scorable question into a match. A regression changes a match into a non-match. Each count pairs the reviewed result with the same initial query. The summary also reports API execution success, charged calls and prompt/completion token counts.

## Citation

Li, J., et al. (2023). Can LLM already serve as a database interface? A big bench for large-scale database grounded text-to-SQLs. *Advances in Neural Information Processing Systems, 36*. [Paper](https://arxiv.org/abs/2305.03111) · [Data and attribution](https://bird-bench.github.io/)
