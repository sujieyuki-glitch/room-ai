FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt requirements-extras.txt ./
RUN pip install --no-cache-dir -r requirements-extras.txt
COPY room_ai ./room_ai
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "room_ai.api:app_factory", "--factory", "--host", "0.0.0.0", "--port", "8000"]
