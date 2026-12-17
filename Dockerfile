FROM python:3.12-slim
WORKDIR /app
COPY . /app
ENV PYTHONPATH=/app/src
# No third-party dependencies: requirements.txt is intentionally empty of pins.
RUN python -m unittest discover -s tests -v
CMD ["python", "-m", "retail_report_factory.cli", "run", "--output-dir", "outputs/run"]
