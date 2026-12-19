FROM public.ecr.aws/lambda/python:3.13 AS builder
COPY --from=ghcr.io/astral-sh/uv:0.7 /uv /bin/uv
WORKDIR /build
COPY pyproject.toml uv.lock ./
COPY packages/identity-client ./packages/identity-client
RUN uv export --frozen --no-dev --no-editable --no-emit-workspace --no-hashes -o requirements.txt \
    && uv pip install --python /var/lang/bin/python3 --target /opt/deps -r requirements.txt \
    && uv pip install --python /var/lang/bin/python3 --target /opt/deps --no-deps ./packages/identity-client

FROM public.ecr.aws/lambda/python:3.13
COPY --from=builder /opt/deps ${LAMBDA_TASK_ROOT}
COPY src ${LAMBDA_TASK_ROOT}/src
COPY lambda_handler.py ${LAMBDA_TASK_ROOT}/lambda_handler.py
CMD ["lambda_handler.handler"]
