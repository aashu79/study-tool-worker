# RAG Worker Architecture And Workflow

## 1. Purpose

This service is the document-ingestion and retrieval worker for the study tool RAG pipeline. It has two responsibilities:

1. Ingest source files, extract text, chunk the text, create embeddings, and store both chunks and vectors.
2. Accept retrieval requests, embed the query, run vector similarity search, and return the matching chunks.

The service runs as a FastAPI application inside Docker and also starts an internal background worker thread for queue-driven ingestion.

## 2. Runtime Components

### Python packages from `requirements.txt`

- `fastapi`: HTTP API surface for `/health`, `/ingest`, and `/retrieve`.
- `uvicorn[standard]`: ASGI server that runs the FastAPI app.
- `SQLAlchemy`: ORM and SQL layer for both PostgreSQL databases.
- `psycopg2-binary`: PostgreSQL driver used by SQLAlchemy.
- `pgvector`: SQLAlchemy vector type and vector operators for similarity search.
- `redis`: Queue transport and processing-state tracking.
- `boto3`: Downloads source files from Cloudflare R2 using its S3-compatible API.
- `pydantic` and `pydantic-settings`: request validation and environment-driven settings.
- `python-multipart`: FastAPI form/multipart support if needed later.
- `pdf2image`: rasterizes PDF pages into images.
- `pytesseract`: Python wrapper around the Tesseract OCR engine.
- `Pillow`: image handling and image-to-PDF conversion.
- `sentence-transformers`: embedding model wrapper and encoding API.
- `transformers`: Hugging Face transformer backbone used by sentence-transformers.
- `torch`: tensor runtime used by the embedding model.
- `accelerate`: Hugging Face runtime helper used by the transformer stack.
- `numpy`: embedding array handling and float32 normalization.

### System packages from `Dockerfile`

- `poppler-utils`: required by `pdf2image` for `pdfinfo` and `pdftoppm`.
- `tesseract-ocr`: OCR engine used by `pytesseract`.
- `libreoffice`: converts Office documents to PDF before OCR.
- `ghostscript`: PDF and document rendering helper.
- `fontconfig`, `fonts-dejavu`, `fonts-liberation`: improve rendering and OCR quality.

## 3. External Services

The worker depends on the following infrastructure:

- Main PostgreSQL database: stores file rows, processing jobs, and document chunks.
- Vector PostgreSQL database: stores pgvector embeddings only.
- Redis: queue for ingestion jobs plus lightweight processing/dead-letter tracking.
- Cloudflare R2: source document storage via the S3-compatible API.

`docker-compose.yml` connects the container to the external `study-tool-net` network so it can reach those services.

## 4. Data Model

Two SQLAlchemy bases are used because the system writes to two different databases.

### Main database tables

- `files`
  - Tracks one logical uploaded file.
  - Important fields: `id`, `processingStatus`, `errorMessage`, `updatedAt`.

- `file_processing_jobs`
  - Tracks a single ingestion attempt for a file.
  - Important fields: `id`, `fileId`, `status`, `attempts`, `errorMessage`, `startedAt`, `completedAt`.

- `document_chunks`
  - Stores extracted text chunks and chunk metadata.
  - Important fields: `id`, `fileId`, `chunkIndex`, `pageStart`, `pageEnd`, `content`, `metadata`, `createdAt`.

### Vector database table

- `vector_embeddings`
  - Stores embeddings in pgvector format.
  - Important fields: `id`, `chunkId`, `fileId`, `embedding`, `embeddingDim`, `modelName`, `createdAt`.

### Why the storage is split

- Main DB keeps transactional application data and readable chunk content.
- Vector DB keeps only embedding rows and similarity-search concerns.
- Retrieval searches the vector DB first, then hydrates the full chunk text from the main DB.

## 5. Configuration

Settings are defined in [app/config.py](/e:/year-3/fyp-project/rag-worker/app/config.py).

Important values:

- `DATABASE_URL`: main database connection string.
- `VECTOR_DATABASE_URL`: vector database connection string.
- `REDIS_URL`: Redis connection string.
- `R2_*`: Cloudflare R2 connection settings.
- `EMBED_MODEL_NAME`: `sentence-transformers/all-mpnet-base-v2`.
- `EMBED_DIM`: `768`.
- `EMBED_DEVICE`: defaults to `cpu`.
- `EMBED_LOAD_ON_STARTUP`: preloads the model during app startup.
- `OCR_LANG`: default OCR language.
- `PDF_DPI`: rasterization resolution for OCR.

## 6. Model Used For Vectorization

The embedding model is:

- `sentence-transformers/all-mpnet-base-v2`

Important characteristics in this codebase:

- Embedding size is expected to be `768`.
- Both document chunks and queries are encoded with the same model.
- Embeddings are normalized with `normalize_embeddings=True`.
- Because vectors are normalized, cosine distance is a suitable similarity metric.

Model loading happens in [app/pipeline/embed.py](/e:/year-3/fyp-project/rag-worker/app/pipeline/embed.py).

### Current loading behavior

- The model is a process-wide singleton.
- Initialization is guarded by a lock so concurrent requests do not race and load the model multiple times.
- Startup warms the model once so the service fails fast if the ML stack is broken.
- The loader sets `low_cpu_mem_usage=False` to avoid meta-tensor initialization failures seen with drifting transformer dependencies.

## 7. API Surface

Defined in [app/main.py](/e:/year-3/fyp-project/rag-worker/app/main.py).

- `GET /health`
  - Reports Redis, Cloudflare R2, and worker-thread health.

- `POST /ingest`
  - Performs synchronous ingestion for a provided payload.
  - Payload fields: `jobId`, `fileId`, `bucketName`, `minioKey`.
  - Additional aliases are also accepted for the object key: `objectKey`, `r2Key`.

- `POST /retrieve`
  - Runs vector search for a single file.
  - Payload fields: `query`, `fileId`, `top_k`.

## 8. Background Worker Flow

The background worker loop lives in [app/worker.py](/e:/year-3/fyp-project/rag-worker/app/worker.py).

Startup behavior:

1. FastAPI starts.
2. DB tables and required extensions/constraints are ensured.
3. The embedding model is warmed up.
4. A daemon thread starts `worker_loop()`.

Queue behavior:

1. Worker blocks on Redis using `BRPOP`.
2. Payload keys are normalized so both camelCase and snake_case are accepted.
3. The job is marked as processing in Redis with a TTL.
4. The worker opens both DB sessions.
5. `ingest_document(...)` is called.
6. On completion or failure, Redis processing state is cleared.

If payload JSON is malformed or missing required fields, it is pushed to the dead-letter queue.

## 9. Ingestion Workflow

The main ingestion pipeline is implemented in [app/ingest.py](/e:/year-3/fyp-project/rag-worker/app/ingest.py).

### Step 1: Verify file and job context

- The worker confirms the `files` row exists.
- If the row is not immediately visible, it polls for a short window.
- It also checks that the `jobId` and `fileId` relationship is consistent.

### Step 2: Update status to processing

- `file_processing_jobs.status` is set to `PROCESSING`.
- `files.processingStatus` is set to `PROCESSING`.
- Previous error messages are cleared.

### Step 3: Download from Cloudflare R2

- The object is fetched from Cloudflare R2 into a temporary local file.
- Logic lives in [app/storage_client.py](/e:/year-3/fyp-project/rag-worker/app/storage_client.py).
- The R2 client uses the S3-compatible API with path-style bucket lookup.

### Step 4: Convert input to PDF

Implemented in [app/pipeline/convert.py](/e:/year-3/fyp-project/rag-worker/app/pipeline/convert.py).

Supported paths:

- If the file is already a PDF, it is used directly.
- Office documents are converted to PDF with headless LibreOffice.
- Images are wrapped into a single-page PDF using Pillow.
- Unsupported extensions raise an error.

### Step 5: OCR the PDF

Implemented in [app/pipeline/ocr.py](/e:/year-3/fyp-project/rag-worker/app/pipeline/ocr.py).

Flow:

1. `pdf2image.convert_from_path()` rasterizes each page at `PDF_DPI`.
2. `pytesseract.image_to_string()` extracts text page by page.
3. Output is a list of `(page_number, raw_text)` tuples.

Important note:

- This worker uses OCR for all supported inputs after conversion to PDF.
- It does not currently extract native text directly from PDFs.

### Step 6: Clean OCR text

Implemented in [app/pipeline/clean.py](/e:/year-3/fyp-project/rag-worker/app/pipeline/clean.py).

Cleaning rules:

- NUL bytes are removed.
- Repeated spaces/tabs are collapsed.
- Excess blank lines are reduced.
- Leading and trailing whitespace is stripped.

### Step 7: Chunk the cleaned text

Implemented in [app/pipeline/chunk.py](/e:/year-3/fyp-project/rag-worker/app/pipeline/chunk.py).

Current strategy:

- Character-based chunking, not token-based.
- `max_chars=1200`
- `overlap=150`

For every page:

1. Cleaned page text is chunked.
2. Each chunk is appended to `all_chunks`.
3. Metadata stores `(page_start, page_end, chunk_in_page)`.

### Step 8: Vectorize the chunks

Implemented in [app/pipeline/embed.py](/e:/year-3/fyp-project/rag-worker/app/pipeline/embed.py).

Flow:

1. The singleton `SentenceTransformer` model is loaded if needed.
2. `encode(..., normalize_embeddings=True)` generates embeddings.
3. `numpy` arrays are converted to `float32`.
4. The code validates:
   - output count matches chunk count
   - vector length equals `EMBED_DIM`
   - every value is finite

This is the vectorization stage of the pipeline.

### Step 9: Replace stale data for re-ingestion

Before inserting new rows, the service deletes prior:

- `vector_embeddings` for the file
- `document_chunks` for the file

That makes re-ingestion idempotent at the file level.

### Step 10: Persist chunks and vectors

For each chunk:

1. A `document_chunks` row is created in the main DB.
2. A `vector_embeddings` row is created in the vector DB.

Stored vector metadata includes:

- `chunkId`
- `fileId`
- `embedding`
- `embeddingDim`
- `modelName`

### Step 11: Commit strategy

The code commits in this order:

1. Flush both sessions.
2. Commit the main DB chunk rows.
3. Commit the vector DB rows.

If the vector DB commit fails after the main DB commit:

- The code compensates by deleting the already-written chunks.
- It also attempts to clean vector rows if any partial state exists.

### Step 12: Mark success or failure

On success:

- `files.processingStatus` becomes `COMPLETED`.
- `file_processing_jobs.status` becomes `COMPLETED`.
- `completedAt` is recorded.

On failure:

- both DB sessions roll back
- file/job rows are marked `FAILED`
- `errorMessage` is stored
- temporary files are still cleaned up in `finally`

## 10. Retrieval Workflow

Retrieval logic is implemented in [app/retrieve.py](/e:/year-3/fyp-project/rag-worker/app/retrieve.py).

### Step 1: Receive query

`POST /retrieve` accepts:

- `query`
- `fileId`
- `top_k`

### Step 2: Vectorize the query

- `embed_query()` calls the same embedding model used during ingestion.
- The query vector must also be length `768`.

### Step 3: Run vector similarity search

The query is executed against `vector_embeddings` in the vector DB using pgvector cosine distance:

- similarity score returned: `1 - cosine_distance`
- ordering: ascending by cosine distance
- filter: only rows where `file_id == payload.fileId`
- limit: `top_k`

This means retrieval is currently scoped to one file at a time.

### Step 4: Hydrate chunk text from the main DB

The vector DB returns `chunkId` values and similarity scores.
The main DB is then queried for matching `document_chunks` rows.

Returned fields:

- `chunkId`
- `fileId`
- `pageStart`
- `content`
- `similarity`

### Step 5: Preserve ranking order

The code rebuilds the response in the order produced by the vector search so the final API response preserves ranking.

## 11. End-To-End Summary

The full pipeline is:

1. A file is uploaded somewhere upstream and referenced by `fileId`.
2. A job payload is pushed into Redis.
3. The worker downloads the source file from Cloudflare R2.
4. The file is converted to PDF if needed.
5. Each PDF page is rasterized and OCRed.
6. OCR text is cleaned.
7. Cleaned text is chunked.
8. Chunks are embedded with `all-mpnet-base-v2`.
9. Chunk text goes to the main DB.
10. Embeddings go to the vector DB as pgvector rows.
11. A retrieval request embeds the query with the same model.
12. pgvector cosine search finds the nearest chunk vectors.
13. Chunk text is fetched from the main DB and returned to the caller.

## 12. Important Design Characteristics

- OCR-first pipeline: simple and uniform, but slower than native-text extraction for digital PDFs.
- Character chunking: easy to reason about, but less semantically precise than token-aware chunking.
- Single embedding model for both ingestion and retrieval: required for compatible vector space.
- Normalized embeddings plus cosine distance: standard dense-retrieval setup.
- Separate main and vector databases: clearer separation of concerns, but commits require compensation logic.
- In-memory singleton model: avoids paying the model load cost for every request.
- Startup warmup: catches model/runtime problems before the first retrieval call.

## 13. Current Limits And Likely Future Improvements

Based on the current code, the main improvement areas are:

- native PDF text extraction before OCR fallback
- token-aware or semantic chunking
- batching and throughput controls for very large files
- ANN indexing/tuning in pgvector for larger datasets
- hybrid retrieval with keyword search plus vectors
- cross-file retrieval instead of requiring a single `fileId`
- richer observability around job timing, OCR quality, and embedding latency
