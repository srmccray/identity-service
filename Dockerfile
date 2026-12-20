FROM public.ecr.aws/lambda/python:3.13@sha256:52dd585ea7dcaf2f13d7fc3c8413472c9afac1747dd56177e37bdaa94852c23a AS builder
COPY --from=ghcr.io/astral-sh/uv:0.9.26@sha256:9a23023be68b2ed09750ae636228e903a54a05ea56ed03a934d00fe9fbeded4b /uv /bin/uv
WORKDIR /build
COPY pyproject.toml uv.lock ./
COPY packages/identity-client ./packages/identity-client
RUN uv export --frozen --no-dev --no-editable --no-emit-workspace -o requirements.txt \
    && uv pip install --python /var/lang/bin/python3 --target /opt/deps --require-hashes -r requirements.txt \
    && uv pip install --python /var/lang/bin/python3 --target /opt/deps --no-deps ./packages/identity-client

FROM public.ecr.aws/lambda/python:3.13@sha256:52dd585ea7dcaf2f13d7fc3c8413472c9afac1747dd56177e37bdaa94852c23a
COPY --from=builder /opt/deps ${LAMBDA_TASK_ROOT}
COPY src ${LAMBDA_TASK_ROOT}/src
COPY lambda_handler.py ${LAMBDA_TASK_ROOT}/lambda_handler.py
ENV APP_ENV=production
CMD ["lambda_handler.handler"]
