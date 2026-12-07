FROM python:3.12-slim

WORKDIR /app

ENV PYTHONUNBUFFERED=1
ENV PIP_NO_CACHE_DIR=1
ENV PORT=8501

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .

EXPOSE 8501

RUN chmod 755 /app/onpod-start.sh

CMD ["/bin/sh", "/app/onpod-start.sh"]
