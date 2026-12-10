FROM python:3.11-slim
WORKDIR /edge
COPY src ./src
ENV PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1
EXPOSE 8080
ENTRYPOINT ["python3", "-m", "edge_lattice"]
CMD ["--state", "/lattice", "serve", "--bind", "0.0.0.0"]
