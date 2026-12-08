FROM apache/airflow:2.8.4

USER root
# ODBC driver for SQL Server
RUN apt-get update && apt-get install -y --no-install-recommends curl unixodbc unixodbc-dev \
    && rm -rf /var/lib/apt/lists/*
RUN . /etc/os-release \
    && curl -sSL -O https://packages.microsoft.com/config/debian/${VERSION_ID%%.*}/packages-microsoft-prod.deb \
    && dpkg -i packages-microsoft-prod.deb \
    && rm packages-microsoft-prod.deb \
    && apt-get update \
    && ACCEPT_EULA=Y apt-get install -y msodbcsql18 \
    && rm -rf /var/lib/apt/lists/*

USER airflow
COPY requirements.txt /requirements.txt
RUN pip install --no-cache-dir -r /requirements.txt
