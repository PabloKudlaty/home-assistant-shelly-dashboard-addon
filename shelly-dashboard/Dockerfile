FROM python:3.12-slim-bookworm

WORKDIR /app

COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY app app
COPY --chmod=755 run.sh /run.sh
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

CMD [ "/run.sh" ]
