FROM python:3.14.3-slim AS builder
WORKDIR /app
COPY src src
RUN find src -name "test_*.py" -delete && rm -r src/evals

FROM python:3.14.3-slim AS production
WORKDIR /app
# Reason: ADD would make the folders unreadable too
RUN mkdir -p models/privacy-filter/onnx
# The name model: openai/privacy-filter, Apache-2.0, pinned by commit and checksum
ARG MODEL=https://huggingface.co/openai/privacy-filter/resolve/7ffa9a043d54d1be65afb281eddf0ffbe629385b
ADD --chmod=444 --checksum=sha256:f30998e28c71c5374cc7e8b7de8f0f83e981592c0c2d652d2ad4928454dbb496 $MODEL/onnx/model_q4.onnx_data models/privacy-filter/onnx/
ADD --chmod=444 --checksum=sha256:8f7dee8b46d096f052b359375dfba5d983cc4d18c44a783bf548615c472f8dea $MODEL/onnx/model_q4.onnx models/privacy-filter/onnx/
ADD --chmod=444 --checksum=sha256:0614fe83cadab421296e664e1f48f4261fa8fef6e03e63bb75c20f38e37d07d3 $MODEL/tokenizer.json models/privacy-filter/
COPY pyproject.toml uv.lock ./
# Reason: a Python that uv downloads lands in /root, where our user can't read it
ENV UV_PYTHON_DOWNLOADS=never
RUN pip install --no-cache-dir uv && uv sync --frozen --no-dev --no-install-project --no-cache
COPY --from=builder /app/src ./src
COPY cfg.yml .
USER 10001
CMD [".venv/bin/python", "-m", "src.main"]
