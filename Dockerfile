FROM python:3.12-slim
WORKDIR /app
COPY server.py index.html ./
COPY data ./data
# keys.json NO se copia a propósito: el servidor crea la llave demo al arrancar.
ENV PORT=8791
EXPOSE 8791
CMD ["python3", "server.py"]
