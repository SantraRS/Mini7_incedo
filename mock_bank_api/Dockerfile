FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /service
RUN pip install --no-cache-dir "fastapi>=0.110" "pydantic>=2.6" "uvicorn[standard]>=0.27"
COPY mock_bank_api /service/mock_bank_api
COPY data/seed /service/data/seed
EXPOSE 8001
CMD ["uvicorn", "mock_bank_api.main:app", "--host", "0.0.0.0", "--port", "8001"]
