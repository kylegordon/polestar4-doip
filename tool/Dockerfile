FROM python:3.12-slim
# git: the tests of the prepublish check, the rules check and the site's file list are skipped without it.
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/w/tool P4_ROOT=/w
WORKDIR /w
ENTRYPOINT ["python", "-m", "p4doip"]
