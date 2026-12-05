FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
COPY configs ./configs
RUN pip install --no-cache-dir ".[api]"
# los datos se montan en /app/data:  docker run -v $PWD/data:/app/data -p 8000:8000 reto3
CMD ["sh", "-c", "reto3 todo && reto3 servir --host 0.0.0.0"]
